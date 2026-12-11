"""Lightweight multi-object person tracker.

Designed for *sparsely sampled* CCTV frames (stride 4+), where people move many pixels
between samples and the detector occasionally misses or hallucinates a box.

What it does (vs. a naive nearest-centroid matcher):
  * constant-velocity prediction, so a walking person is matched where they WILL be
  * optimal one-to-one assignment (Hungarian) on a combined IoU + distance cost
  * distance gate scaled by person size, so it works for near and far people alike
  * track confirmation: a new box must be seen in `min_hits` frames before it is
    reported, which removes one-frame false positives (poles, shadows, flicker)
  * lost tracks survive `max_lost` frames, so a briefly occluded person keeps their ID
  * appearance (clothing colour, see appearance.py) is part of the match, so two people who
    cross or overlap keep their own IDs, and a person who reappears after an occlusion is
    re-identified instead of getting a new number
  * IDs are handed out only when a track is confirmed, so the labels run 1, 2, 3 ... with no
    gaps and the highest label equals the number of distinct people seen. A number is never
    given to a different person: when #1 leaves, the next newcomer gets the next unused
    number. Only the same person coming back (re-identified) gets their old number again.

Public API is unchanged: ``CentroidTracker.update(detections) -> list[Track]``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment

from app.ai.perception.appearance import appearance_distance, appearance_feature
from app.ai.perception.detector import Detection

# appearance distance (0..1): same person frame-to-frame is ~0.06 (95th pct 0.18) on the
# OpenCV street clip; two different people are 0.47 (5th pct 0.25)
APP_SAME = 0.22      # at or below: looks like the same person
APP_REJECT = 0.32    # above: never the same person unless the boxes overlap heavily
APP_SAME_AFTER_EXIT = 0.12  # stricter re-ID for someone who walked out of the frame
GALLERY = 20         # recent signatures kept per person (handles turning, partial occlusion)
W_MOTION, W_IOU, W_APP = 0.35, 0.2, 0.45  # matching cost weights
# A person gets an ID only once the detector has been fairly sure of them at least once.
# Boxes that hover at the detection threshold for their whole life (a white bollard, a
# blob on the grass in the street clip, max 0.27) never become people.
CONFIRM_CONF = 0.3


@dataclass
class Track:
    track_id: int
    bbox: list[float]
    confidence: float
    centroid: tuple[float, float]
    age: int = 1
    hits: int = 1
    time_since_update: int = 0
    # velocity of the box centre in px per *processed* frame (smoothed)
    velocity: tuple[float, float] = (0.0, 0.0)
    confirmed: bool = False
    _born_frame: int = field(default=0, repr=False)
    feature: object = field(default=None, repr=False)  # np.ndarray appearance signature
    gallery: list = field(default_factory=list, repr=False)  # recent clean signatures
    last_frame: int = field(default=0, repr=False)  # sample index when last matched
    key: int = field(default=0, repr=False)  # internal key; track_id is the shown label
    max_conf: float = field(default=0.0, repr=False)  # best detector confidence so far


def _centroid(bbox: list[float]) -> tuple[float, float]:
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


def _iou(a: list[float], b: list[float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    return inter / (area_a + area_b - inter + 1e-9)


def _is_part_of(small: list[float], big: list[float]) -> bool:
    """``small`` covers only part of the same person as ``big``: it is much shorter and lies
    almost entirely inside ``big``. (Someone standing behind another person sticks out of the
    front person's box and is wider apart, so they are not caught by this.)"""
    sh, bh = small[3] - small[1], big[3] - big[1]
    sw = small[2] - small[0]
    if sh <= 0 or sw <= 0 or sh > 0.7 * bh:
        return False
    ix = max(0.0, min(small[2], big[2]) - max(small[0], big[0]))
    iy = max(0.0, min(small[3], big[3]) - max(small[1], big[1]))
    return ix * iy >= PART_INSIDE * sw * sh


PART_INSIDE = 0.6


def _foot_point(bbox: list[float]) -> tuple[float, float]:
    x1, _, x2, y2 = bbox
    return ((x1 + x2) / 2.0, y2)


def _shift(bbox: list[float], dx: float, dy: float) -> list[float]:
    return [bbox[0] + dx, bbox[1] + dy, bbox[2] + dx, bbox[3] + dy]


class CentroidTracker:
    """Name kept for backwards compatibility with existing imports."""

    def __init__(
        self,
        max_lost: int = 15,
        iou_threshold: float = 0.2,
        dist_threshold: float = 80.0,
        min_hits: int = 2,
        gate_height_ratio: float = 0.9,
        velocity_smoothing: float = 0.6,
        reid_window: int = 40,
        sample_dt: float | None = None,
    ):
        # max_lost: processed frames a track may go unseen before deletion
        self.max_lost = max_lost
        # iou_threshold / dist_threshold: kept for API compatibility. dist_threshold is the
        # *minimum* matching radius in px; the real gate also grows with person height.
        self.iou_threshold = iou_threshold
        self.dist_threshold = dist_threshold
        self.min_hits = max(1, min_hits)
        self.gate_height_ratio = gate_height_ratio
        self.velocity_smoothing = velocity_smoothing
        # samples a lost person is remembered for re-identification after their track ends
        self.reid_window = reid_window
        # seconds between samples (to bound how far a person can walk while unseen)
        self.sample_dt = sample_dt
        self._lost_people: list[Track] = []
        self._frame_size: tuple[int, int] | None = None
        self._next_id = 1      # next label handed out on confirmation (1, 2, 3 ... no gaps)
        self._next_key = 1     # internal key for tentative + confirmed tracks
        self._frame = 0
        self.tracks: dict[int, Track] = {}

    # ------------------------------------------------------------------ matching
    def _predicted_box(self, tr: Track) -> list[float]:
        steps = tr.time_since_update + 1
        return _shift(tr.bbox, tr.velocity[0] * steps, tr.velocity[1] * steps)

    def _gate(self, tr: Track) -> float:
        h = max(1.0, tr.bbox[3] - tr.bbox[1])
        base = max(self.dist_threshold * 0.5, self.gate_height_ratio * h)
        # the longer a track has been lost, the wider we search for it
        return base * (1.0 + 0.35 * tr.time_since_update)

    def update(self, detections: list[Detection], frame=None) -> list[Track]:
        """Match this sample's detections to tracks. Pass the (BGR) frame the boxes came
        from to use appearance; without it matching is motion-only, as before."""
        self._frame += 1
        if frame is not None and getattr(frame, "ndim", 0) >= 2:
            self._frame_size = (frame.shape[1], frame.shape[0])
        det_boxes = [list(map(float, d.bbox)) for d in detections]
        det_conf = [float(d.confidence) for d in detections]
        det_feat = [appearance_feature(frame, b) for b in det_boxes] if frame is not None else [None] * len(det_boxes)
        # boxes overlapping another box show two people mixed; don't learn their colours
        crowded = [
            any(j != i and _iou(det_boxes[i], det_boxes[j]) > 0.15 for j in range(len(det_boxes)))
            for i in range(len(det_boxes))
        ]
        track_ids = list(self.tracks.keys())

        matched_t: set[int] = set()
        matched_d: set[int] = set()

        if track_ids and det_boxes:
            big = 1e6
            cost = np.full((len(track_ids), len(det_boxes)), big, dtype=np.float64)
            for ti, tid in enumerate(track_ids):
                tr = self.tracks[tid]
                pred = self._predicted_box(tr)
                pc = _centroid(pred)
                gate = self._gate(tr)
                for di, db in enumerate(det_boxes):
                    dc = _centroid(db)
                    dist = float(np.hypot(pc[0] - dc[0], pc[1] - dc[1]))
                    iou = max(_iou(pred, db), _iou(tr.bbox, db))
                    if dist > gate and iou < self.iou_threshold:
                        continue  # physically implausible pairing
                    app = self._app_dist(tr, det_feat[di])
                    # only a piece of them is visible (e.g. head above a sign): colours of a
                    # part never match the whole-body signature, so don't judge by clothes
                    part = tr.confirmed and tr.time_since_update <= 2 and (
                        _is_part_of(db, pred) or _is_part_of(db, tr.bbox))
                    if app is not None and part:
                        app_cost = min(app / APP_SAME, 2.0)
                    elif app is not None:
                        if app > APP_REJECT and iou < 0.5:
                            continue  # clearly someone else (e.g. two people crossing)
                        # after a long gap motion says little: insist on matching clothes
                        if tr.time_since_update >= 3 and app > APP_SAME:
                            continue
                        # walked out of the picture: only the very same look may come back as them
                        if tr.time_since_update >= 1 and app > APP_SAME_AFTER_EXIT and self._left_frame(tr):
                            continue
                        app_cost = min(app / APP_SAME, 2.0)
                    else:
                        app_cost = 0.8  # unknown: neutral
                    # lower is better: distance (0..1 of gate), overlap and appearance
                    cost[ti, di] = W_MOTION * min(dist / gate, 1.5) + W_IOU * (1.0 - iou) + W_APP * app_cost
            rows, cols = linear_sum_assignment(cost)
            for r, c in zip(rows, cols):
                if cost[r, c] >= big:
                    continue
                tid = track_ids[r]
                if tid not in self.tracks:  # merged into an earlier person this sample
                    continue
                if not crowded[c]:
                    self._learn(self.tracks[tid], det_feat[c])
                self._apply(self.tracks[tid], det_boxes[c], det_conf[c])
                matched_t.add(tid)
                matched_d.add(c)

        # unmatched detections start tentative tracks - unless the box is just a piece of
        # someone already tracked (e.g. a head showing above a sign while the whole body is
        # also detected): a much smaller box lying mostly inside a tracked person's box
        live_boxes = [self.tracks[t].bbox for t in matched_t if self.tracks[t].confirmed]
        for di, box in enumerate(det_boxes):
            if di in matched_d:
                continue
            if any(_is_part_of(box, other) for other in live_boxes):
                continue
            tid = self._start_track(box, det_conf[di], None if crowded[di] else det_feat[di])
            matched_t.add(tid)

        # age out tracks that were not matched this frame
        for tid in list(self.tracks.keys()):
            if tid in matched_t:
                continue
            tr = self.tracks[tid]
            tr.time_since_update += 1
            tr.age += 1
            # tentative tracks that miss a frame were noise -> drop immediately
            tentative_grace = 0 if self.min_hits <= 2 else 1
            if (not tr.confirmed and tr.time_since_update > tentative_grace) \
                    or (tr.confirmed and tr.track_id < 0 and tr.time_since_update > tentative_grace) \
                    or tr.time_since_update > self.max_lost:
                del self.tracks[tid]
                if tr.confirmed and tr.track_id > 0:
                    self._lost_people.append(tr)
        self._lost_people = [
            t for t in self._lost_people if self._frame - t.last_frame <= self.reid_window
        ]

        return [t for t in self.tracks.values() if t.time_since_update == 0 and t.confirmed]

    def present_tracks(
        self, max_gap: int = 1, frame_size: tuple[int, int] | None = None
    ) -> list[Track]:
        """Confirmed people believed to be in view: matched this sample, or missed for at
        most ``max_gap`` samples (a short occlusion or a detector miss is not the person
        leaving). Counting these instead of only this-frame matches stops the count
        flickering 5-3-5 when the detector misses someone for one frame.

        A missed track is *not* counted when
          * a track matched this sample sits where it should be now (the tracker gave the
            same person a new ID; counting both is how a street of 8 became 10), or
          * its predicted position is outside the frame (the person walked out of view).
        """
        live = [t for t in self.tracks.values() if t.confirmed and t.time_since_update == 0]
        out = list(live)
        for t in self.tracks.values():
            if not t.confirmed or t.time_since_update == 0 or t.time_since_update > max_gap:
                continue
            steps = t.time_since_update
            px = t.centroid[0] + t.velocity[0] * steps
            py = t.centroid[1] + t.velocity[1] * steps
            h = max(1.0, t.bbox[3] - t.bbox[1])
            w = max(1.0, t.bbox[2] - t.bbox[0])
            if frame_size is not None:
                fw, fh = frame_size
                if px < 0 or py < 0 or px >= fw or py >= fh:
                    continue
            # a *newly started* track (1-2 sightings) sitting on the predicted spot is this
            # person under a new ID. An established neighbour is someone else, so in a
            # packed queue a missed person next to another is still counted.
            dup = any(
                abs(o.centroid[0] - px) <= max(0.6 * w, 0.25 * h) and abs(o.centroid[1] - py) <= 0.4 * h
                for o in self.tracks.values()
                if o is not t and o.time_since_update == 0 and o.hits <= 2
            )
            if not dup:
                out.append(t)
        return out

    # ------------------------------------------------------------------ internals
    def _apply(self, tr: Track, box: list[float], conf: float) -> None:
        old_c = tr.centroid
        new_c = _centroid(box)
        steps = tr.time_since_update + 1
        raw_v = ((new_c[0] - old_c[0]) / steps, (new_c[1] - old_c[1]) / steps)
        a = self.velocity_smoothing
        tr.velocity = (
            a * raw_v[0] + (1 - a) * tr.velocity[0],
            a * raw_v[1] + (1 - a) * tr.velocity[1],
        )
        tr.bbox = box
        tr.confidence = conf
        tr.max_conf = max(tr.max_conf, conf)
        tr.centroid = new_c
        tr.hits += 1
        tr.age += 1
        tr.time_since_update = 0
        tr.last_frame = self._frame
        if tr.hits >= self.min_hits and (not tr.confirmed or tr.track_id <= 0) \
                and tr.max_conf >= CONFIRM_CONF:
            self._confirm(tr)

    def _confirm(self, tr: Track) -> None:
        tr.confirmed = True
        old = self._reidentify(tr)
        if old is not None:
            # same person seen before (lost in a crossing or behind something): keep their label
            tr.track_id = old.track_id
            tr.gallery = (old.gallery + tr.gallery)[-GALLERY:]
            return
        tr.track_id = self._next_id
        self._next_id += 1

    def _reidentify(self, tr: Track) -> Track | None:
        """Find a confirmed person who disappeared before ``tr`` appeared and who looks the
        same, and could have walked from where they vanished to where ``tr`` is."""
        if not tr.gallery:
            return None
        h = max(1.0, tr.bbox[3] - tr.bbox[1])
        candidates = [t for t in self._lost_people]
        candidates += [
            t for t in self.tracks.values()
            if t is not tr and t.confirmed and t.track_id > 0 and t.time_since_update > 0 and t.last_frame < tr._born_frame
        ]
        best, best_d = None, APP_SAME
        for old in candidates:
            if not old.gallery or old.last_frame >= tr._born_frame:
                continue
            # someone who walked out of the picture is a newcomer unless they look *very* alike
            limit = APP_SAME_AFTER_EXIT if self._left_frame(old) else best_d
            gap = max(1, tr._born_frame - old.last_frame)
            # walking at up to ~1.5 body heights per second (about 2.5 m/s), plus slack
            per_sample = 1.5 * h * self.sample_dt if self.sample_dt else 0.6 * h
            reach = per_sample * gap + 1.0 * h
            dx = tr.centroid[0] - old.centroid[0]
            dy = tr.centroid[1] - old.centroid[1]
            if (dx * dx + dy * dy) ** 0.5 > reach:
                continue
            d = min(appearance_distance(a, b) for a in tr.gallery for b in old.gallery[-GALLERY:])
            if d <= min(best_d, limit):
                best, best_d = old, d
        if best is None:
            return None
        if best in self._lost_people:
            self._lost_people.remove(best)
        else:
            self.tracks.pop(best.key, None)
        return best

    def _left_frame(self, tr: Track) -> bool:
        if self._frame_size is None:
            return False
        fw, fh = self._frame_size
        x1, y1, x2, y2 = tr.bbox
        margin = 0.03 * max(fw, fh)
        steps = max(1, tr.time_since_update)
        px = (x1 + x2) / 2.0 + tr.velocity[0] * steps
        py = (y1 + y2) / 2.0 + tr.velocity[1] * steps
        if not (0 <= px < fw and 0 <= py < fh):
            return True
        # touching an edge only means "walked out" if they weren't on their way *in*:
        # someone half in view at the edge and stepping into the picture keeps their ID
        vx, vy = tr.velocity
        eps = 0.5
        for touching, inward in (
            (x1 <= margin, vx > eps), (x2 >= fw - margin, vx < -eps),
            (y1 <= margin, vy > eps), (y2 >= fh - margin, vy < -eps),
        ):
            if touching and not inward:
                return True
        return False

    def _app_dist(self, tr: Track, feat) -> float | None:
        if feat is None or not tr.gallery:
            return None
        return min(appearance_distance(g, feat) for g in tr.gallery)

    @staticmethod
    def _learn(tr: Track, feat) -> None:
        if feat is None:
            return
        tr.gallery.append(feat)
        if len(tr.gallery) > GALLERY:
            del tr.gallery[0]
        tr.feature = feat

    @property
    def total_people(self) -> int:
        """Distinct confirmed people seen so far (= the highest label shown)."""
        return self._next_id - 1

    def _start_track(self, box: list[float], conf: float, feat=None) -> int:
        key = self._next_key
        self._next_key += 1
        tr = Track(0, box, conf, _centroid(box), _born_frame=self._frame, key=key, last_frame=self._frame,
                   max_conf=conf)
        self._learn(tr, feat)
        self.tracks[key] = tr
        # During the first `min_hits` frames there is no history to confirm against, so
        # accept detections immediately (otherwise frame 1 would always report 0 people).
        if self.min_hits <= 1:
            self._confirm(tr)
        elif self._frame <= self.min_hits:
            # first samples: count the box straight away, but give it a number only once it
            # has been seen min_hits times. Negative id = counted, not labelled yet.
            tr.confirmed = True
            tr.track_id = -key
        return key

    @staticmethod
    def foot_points(tracks: list[Track]) -> list[tuple[int, tuple[float, float], float]]:
        return [(t.track_id, _foot_point(t.bbox), t.confidence) for t in tracks]