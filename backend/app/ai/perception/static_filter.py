"""Suppress *static* false-positive person detections (poles, signs, mannequins, statues).

Why: a person-shaped fixed object (e.g. a striped bollard) can be detected as "person" in many
frames at moderate confidence, sometimes above any sensible YOLO_CONF. But it has a giveaway:
it appears at the *same pixel position and size* again and again, with only mediocre
confidence. Real people either move, or - when standing still - are detected with high confidence.

Rule (all must hold for a cluster of detections to be dropped):
  * >= ``min_hits`` detections within a tiny radius and with near-identical box size
  * seen across a span of >= ``min_span`` sampled frames (not just a brief pause)
  * mean confidence < ``max_mean_conf``  (confidently-detected standing people are kept)
A shorter stretch (half of ``min_span``, at least 4 hits) is enough when the mean confidence
is below ``weak_mean_conf`` (0.45): e.g. a small signboard on a post in the OpenCV street clip.

Liveness check (when pixel patches are supplied): a pole or sign is *frozen* - the pixels inside
its box hardly change between sampled frames. A person standing still in a crowd still sways,
turns their head and moves their arms. So a pinned cluster is only dropped when the median change
of its (contrast-normalised) box patch between consecutive hits is below ``live_diff``.
A cluster is also frozen when two or more pairs change by less than ``FROZEN_PAIR`` (0.03):
a sign someone walks in front of. Measured: the blue signboard in the OpenCV street clip has
pairs at 0.012 and 0.026; no standing person in MOT17-02 went below 0.034 (median >= 0.06).
Without this check, half-hidden people standing in a dense crowd (mediocre confidence, same
position) were deleted - about 3-4 real people per frame on MOT17-02.

The filter needs the whole clip, so it runs on the full list of per-frame detections.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from app.ai.perception.detector import Detection

PATCH_SIZE = (12, 24)  # (w, h) of the grey thumbnail used by the liveness check


def box_patch(gray: np.ndarray, bbox: list[float]) -> np.ndarray | None:
    """Small contrast-normalised grey thumbnail of a box (None if the box is degenerate)."""
    h_img, w_img = gray.shape[:2]
    x1, y1, x2, y2 = (int(round(v)) for v in bbox)
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w_img, x2), min(h_img, y2)
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None
    p = cv2.resize(gray[y1:y2, x1:x2], PATCH_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)
    return (p - p.mean()) / (p.std() + 8.0)


def frame_patches(frame: np.ndarray, dets: list[Detection]) -> list[np.ndarray | None]:
    gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return [box_patch(gray, d.bbox) for d in dets]


def _frozen(members: list[tuple[int, int]], patches) -> bool:
    """True when the box contents barely change between consecutive hits (a fixed object)."""
    diffs = []
    for (f1, d1), (f2, d2) in zip(members, members[1:]):
        a, b = patches[f1][d1], patches[f2][d2]
        if a is not None and b is not None:
            diffs.append(float(np.abs(a - b).mean()))
    if not diffs:
        return True
    if float(np.median(diffs)) < LIVE_DIFF:
        return True
    # A sign that someone walks in front of is frozen only part of the time; two (almost)
    # pixel-identical pairs already give it away - a living person never repeats that exactly.
    return sum(1 for d in diffs if d < FROZEN_PAIR) >= 2


LIVE_DIFF = 0.05
FROZEN_PAIR = 0.03


@dataclass
class _Cluster:
    cx: float
    cy: float
    w: float
    h: float
    members: list[tuple[int, int]] = field(default_factory=list)  # (frame_idx, det_idx)
    confs: list[float] = field(default_factory=list)

    def add(self, frame_i: int, det_i: int, cx: float, cy: float, w: float, h: float, conf: float) -> None:
        n = len(self.members)
        self.cx = (self.cx * n + cx) / (n + 1)
        self.cy = (self.cy * n + cy) / (n + 1)
        self.w = (self.w * n + w) / (n + 1)
        self.h = (self.h * n + h) / (n + 1)
        self.members.append((frame_i, det_i))
        self.confs.append(conf)


def _geom(d: Detection) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = d.bbox
    return (x1 + x2) / 2.0, (y1 + y2) / 2.0, max(1.0, x2 - x1), max(1.0, y2 - y1)


def suppress_static_detections(
    per_frame: list[list[Detection]],
    *,
    min_hits: int = 3,
    min_span: int = 10,
    max_mean_conf: float = 0.65,
    weak_mean_conf: float = 0.45,
    pos_tol_ratio: float = 0.06,
    size_tol_ratio: float = 0.15,
    patches: list[list[np.ndarray | None]] | None = None,
) -> tuple[list[list[Detection]], int]:
    """Return (filtered detections per frame, number of detections removed).

    ``patches[f][i]`` (from :func:`frame_patches`) enables the liveness check for detection i of
    sampled frame f; without it only position, size and confidence are used.
    """
    if len(per_frame) < min_span:
        return per_frame, 0  # clip too short to tell "static" from "paused"

    clusters: list[_Cluster] = []
    grid: dict[tuple[int, int], list[int]] = {}
    CELL = 24

    for fi, dets in enumerate(per_frame):
        for di, d in enumerate(dets):
            cx, cy, w, h = _geom(d)
            tol = max(2.0, pos_tol_ratio * h)
            gx, gy = int(cx // CELL), int(cy // CELL)
            best = None
            for ox in (-1, 0, 1):
                for oy in (-1, 0, 1):
                    for ci in grid.get((gx + ox, gy + oy), ()):
                        c = clusters[ci]
                        if abs(c.cx - cx) <= tol and abs(c.cy - cy) <= tol \
                                and abs(c.w - w) <= size_tol_ratio * c.w \
                                and abs(c.h - h) <= size_tol_ratio * c.h:
                            best = ci
                            break
                    if best is not None:
                        break
                if best is not None:
                    break
            if best is None:
                clusters.append(_Cluster(cx, cy, w, h))
                best = len(clusters) - 1
                grid.setdefault((gx, gy), []).append(best)
            # a cluster may only contain one detection per frame
            if any(m[0] == fi for m in clusters[best].members[-1:]):
                continue
            clusters[best].add(fi, di, cx, cy, w, h, float(d.confidence))

    drop: set[tuple[int, int]] = set()
    for c in clusters:
        frames = [m[0] for m in c.members]
        if len(frames) < min_hits:
            continue
        span = max(frames) - min(frames)
        mean_conf = sum(c.confs) / len(c.confs)
        long_and_unsure = span >= min_span and mean_conf < max_mean_conf
        # a signboard or post: pinned to the same pixels for a shorter stretch, but only ever a
        # weak "person" (a real person standing that still is detected far more confidently)
        short_and_weak = span >= max(4, min_span // 2) and len(frames) >= 4 and mean_conf < weak_mean_conf
        if long_and_unsure or short_and_weak:
            if patches is not None and not _frozen(c.members, patches):
                continue  # pinned but alive: a person standing still, keep them
            drop.update(c.members)

    if not drop:
        return per_frame, 0
    out = [[d for di, d in enumerate(dets) if (fi, di) not in drop] for fi, dets in enumerate(per_frame)]
    return out, len(drop)