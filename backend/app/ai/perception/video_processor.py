"""Process CCTV video into person-count + per-zone tracked analytics."""

from __future__ import annotations

import dataclasses

import logging
import math
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from app.ai.perception import progress
from app.ai.perception.analytics import PERSON_HEIGHT_M, TrackSample, compute_zone_analytics, running_share
from app.ai.perception.detector import PersonDetector, get_person_detector, should_tile
from app.ai.perception.static_filter import frame_patches, suppress_static_detections
from app.ai.perception.density_counter import get_density_counter, heatmap_overlay, resize_density
from app.core.config import settings
from app.ai.perception.tracker import CentroidTracker, Track
from app.ai.perception.zone_assigner import ZoneAssigner, ZoneDef, zones_from_venue_dict
from app.ai.risk.zone_metrics import density_trend_per_min

logger = logging.getLogger(__name__)


@dataclass
class TimelinePoint:
    frame_index: int
    time_sec: float
    count: int
    avg_confidence: float
    zone_counts: dict[str, int] = field(default_factory=dict)
    active_tracks: int = 0
    mean_speed: float = 0.0
    opposing_flow: float = 0.0
    # people the tracker saw in this sample before smoothing (count is the smoothed value)
    raw_count: int = 0


@dataclass
class VideoDetectionResult:
    engine: str
    backend: str
    tracker: str
    fps: float
    frame_count: int
    frames_processed: int
    frame_stride: int
    duration_sec: float
    max_count: int
    avg_count: float
    timeline: list[TimelinePoint]
    sample_boxes: list[dict]
    zone_summary: dict[str, dict]
    unique_tracks: int
    zone_analytics: dict[str, dict]
    annotated_path: str | None = None
    preview_path: str | None = None
    sample_gap_sec: float = 0.0
    warnings: list[str] = field(default_factory=list)
    count_confidence: str = ""
    count_mode_reason: str = ""
    analysis_note: str = ""


def smooth_counts(values: list[int], window: int = 3) -> list[int]:
    """Centred rolling median. Removes one-sample spikes and dips (1,2,3,6,3 -> 1,2,3,3,3)
    without lagging real changes the way a moving average does."""
    if window <= 1 or len(values) < 3:
        return list(values)
    half = window // 2
    out: list[int] = []
    for i in range(len(values)):
        lo, hi = max(0, i - half), min(len(values), i + half + 1)
        out.append(int(round(float(np.median(values[lo:hi])))))
    return out


def _draw_detections(
    frame: np.ndarray,
    active: list[Track],
    *,
    frame_count: int,
    unique_so_far: int,
    banner: str | None = None,
) -> np.ndarray:
    """Draw numbered person boxes + live count banner for operator proof."""
    out = frame.copy()
    h, w = out.shape[:2]
    for t in active:
        x1, y1, x2, y2 = [int(v) for v in t.bbox]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w - 1, x2), min(h - 1, y2)
        color = (0, 180, 80)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        if t.track_id <= 0:  # counted, but not seen long enough to be given a number yet
            cv2.putText(out, f"{t.confidence:.2f}", (x1, min(h - 4, y2 + 16)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)
            continue
        label = f"#{t.track_id}"
        conf = f"{t.confidence:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        ty = max(0, y1 - 8)
        cv2.rectangle(out, (x1, ty - th - 6), (x1 + tw + 8, ty + 2), color, -1)
        cv2.putText(out, label, (x1 + 4, ty - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.putText(out, conf, (x1, min(h - 4, y2 + 16)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

    banner = banner or f"CrowdPulse  |  People in frame: {frame_count}  |  Unique IDs: {unique_so_far}"
    cv2.rectangle(out, (0, 0), (w, 36), (20, 40, 70), -1)
    cv2.putText(out, banner, (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
    return out


MAX_DETECT_SIDE = 1920  # keep more pixels so tiled detection can see small people


def _ffmpeg_exe() -> str | None:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


def transcode_to_h264(src: Path, dest: Path, *, fps: float | None = None, timeout: int = 600) -> bool:
    """Transcode any CCTV codec (H.265/MJPEG/etc.) to H.264 MP4 OpenCV + browsers can read."""
    ffmpeg = _ffmpeg_exe()
    if not ffmpeg:
        logger.warning("imageio-ffmpeg not installed — cannot transcode CCTV clip")
        return False
    src = Path(src)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(src),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-an",
    ]
    if fps is not None:
        cmd.extend(["-r", str(max(2.0, fps))])
    cmd.append(str(dest))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1000:
            logger.warning("H.264 transcode failed: %s", (proc.stderr or "")[-400:])
            dest.unlink(missing_ok=True)
            return False
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("H.264 transcode error: %s", exc)
        dest.unlink(missing_ok=True)
        return False


def ensure_opencv_readable(path: Path) -> Path:
    """Open a real CCTV file; if OpenCV fails (H.265, odd container), transcode then retry."""
    path = Path(path)
    cap = cv2.VideoCapture(str(path))
    opened = cap.isOpened()
    ok, frame = (False, None)
    if opened:
        ok, frame = cap.read()
    cap.release()
    if opened and ok and frame is not None:
        return path

    dest = path.with_name(f"{path.stem}_readable.mp4")
    logger.info("OpenCV could not read %s — transcoding to H.264", path.name)
    if not transcode_to_h264(path, dest):
        raise ValueError(
            f"Cannot open CCTV video (unsupported codec or corrupt): {path.name}. "
            "Try exporting the clip as H.264 MP4."
        )
    cap2 = cv2.VideoCapture(str(dest))
    ok2 = cap2.isOpened()
    grabbed, frame2 = cap2.read() if ok2 else (False, None)
    cap2.release()
    if not ok2 or not grabbed or frame2 is None:
        raise ValueError(f"Transcoded file still unreadable: {dest.name}")
    return dest


DENSITY_TRACK_MAX_FRAMES = 60  # samples tracked by the detector in density mode
DENSITY_MIN_KEYS, DENSITY_MAX_KEYS = 3, 12  # density-map keyframes per clip on a CPU
_PROBE_POS: dict[int, int] = {}  # id(probe frame) -> frame index (cleared per clip)
_PROBE_MAPS: dict[int, tuple] = {}  # frame index -> (counter, (count, map)) from the scene check
CROWD_PROBE_MIN = 25    # people: above this the density map is checked on all probe frames
PROXY_MAX_SIDE = 1280  # 4K / 1080p uploads are analysed as a 720p copy
PROXY_MAX_FPS = 15.0   # 60 fps phone clips are thinned to 15 fps before decoding


def _probe(path: Path) -> tuple[int, int, float]:
    cap = cv2.VideoCapture(str(path))
    try:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    finally:
        cap.release()
    return w, h, fps


def proxy_size(w: int, h: int, max_side: int = PROXY_MAX_SIDE) -> tuple[int, int]:
    """Even-numbered size whose long side is at most max_side (aspect kept)."""
    side = max(w, h)
    if side <= max_side:
        return w - w % 2, h - h % 2
    scale = max_side / float(side)
    nw, nh = max(2, int(round(w * scale))), max(2, int(round(h * scale)))
    return nw - nw % 2, nh - nh % 2


def needs_proxy(w: int, h: int, fps: float) -> bool:
    return max(w, h) > PROXY_MAX_SIDE or fps > PROXY_MAX_FPS * 2


def make_analysis_proxy(path: Path, *, timeout: int = 900) -> tuple[Path, str | None]:
    """Decode a 4K/60fps clip once with ffmpeg into a 720p, 15 fps H.264 copy.

    Decoding every 4K frame in Python (twice: static-filter pass + main pass) is what made
    big phone clips sit at "Processing..." for many minutes. Returns (path_to_analyse, note).
    """
    path = Path(path)
    w, h, fps = _probe(path)
    if w <= 0 or h <= 0 or not needs_proxy(w, h, fps):
        return path, None
    nw, nh = proxy_size(w, h)
    out_fps = min(fps, PROXY_MAX_FPS) if fps > 0 else PROXY_MAX_FPS
    dest = path.with_name(f"{path.stem}_proxy720.mp4")
    note = f"Analysed a {nw}x{nh}, {out_fps:g} fps copy of the {w}x{h}, {fps:g} fps upload for speed."
    if dest.exists() and dest.stat().st_size > 1000 and dest.stat().st_mtime >= path.stat().st_mtime:
        return dest, note
    ffmpeg = _ffmpeg_exe()
    if not ffmpeg:
        logger.warning("imageio-ffmpeg missing; analysing %s at full size (slow)", path.name)
        return path, None
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-threads", "0", "-i", str(path),
        "-vf", f"fps={out_fps:g},scale={nw}:{nh}:flags=area",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-an",
        str(dest),
    ]
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        logger.warning("proxy transcode failed for %s: %s", path.name, exc)
        dest.unlink(missing_ok=True)
        return path, None
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1000:
        logger.warning("proxy transcode failed for %s: %s", path.name, (proc.stderr or "")[-300:])
        dest.unlink(missing_ok=True)
        return path, None
    logger.info("pipeline.proxy %s %dx%d@%g -> %dx%d@%g in %.1fs", path.name, w, h, fps, nw, nh,
                out_fps, time.perf_counter() - t0)
    return dest, note


def _maybe_downscale(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    side = max(h, w)
    if side <= MAX_DETECT_SIDE:
        return frame
    scale = MAX_DETECT_SIDE / float(side)
    nw, nh = max(2, int(w * scale)), max(2, int(h * scale))
    nw, nh = nw - (nw % 2), nh - (nh % 2)
    return cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)


def transcode_browser_mp4(src: Path, *, fps: float = 4.0) -> Path | None:
    """Re-encode OpenCV mp4v → H.264 so Chrome/Edge can play it."""
    src = Path(src)
    if not src.exists():
        return None
    tmp = src.with_name(src.stem + "_h264.mp4")
    if not transcode_to_h264(src, tmp, fps=fps, timeout=300):
        return None
    try:
        src.unlink(missing_ok=True)
        tmp.replace(src)
        logger.info("Annotated video transcoded to H.264 path=%s", src.name)
        return src
    except Exception as exc:  # noqa: BLE001
        logger.warning("H.264 transcode error: %s", exc)
        tmp.unlink(missing_ok=True)
        return None


# --------------------------------------------------------------------------- dense-crowd mode
def _zone_label_map(assigner: ZoneAssigner, w: int, h: int) -> np.ndarray:
    """Zone index per pixel (first matching zone wins, outside -> nearest zone centroid)."""
    zones = assigner.zones
    label = np.full((h, w), -1, dtype=np.int16)
    sx = (assigner.max_x - assigner.min_x) or 1.0
    sy = (assigner.max_y - assigner.min_y) or 1.0
    for i in range(len(zones) - 1, -1, -1):  # reverse: earlier zones overwrite later ones
        pts = np.array(
            [[(vx - assigner.min_x) / sx * w, (vy - assigner.min_y) / sy * h] for vx, vy in zones[i].polygon],
            dtype=np.int32,
        )
        cv2.fillPoly(label, [pts], i)
    if (label < 0).any():
        cents = np.array(
            [[(sum(p[0] for p in z.polygon) / len(z.polygon) - assigner.min_x) / sx * w,
              (sum(p[1] for p in z.polygon) / len(z.polygon) - assigner.min_y) / sy * h] for z in zones]
        )
        yy, xx = np.nonzero(label < 0)
        d = (xx[:, None] - cents[None, :, 0]) ** 2 + (yy[:, None] - cents[None, :, 1]) ** 2
        label[yy, xx] = np.argmin(d, axis=1)
    return label


def _remove_camera_motion(flow: np.ndarray) -> np.ndarray:
    h, w = flow.shape[:2]
    ys, xs = np.mgrid[h // 24: h: max(2, h // 12), w // 24: w: max(2, w // 20)]
    pts = np.stack([xs.ravel(), ys.ravel()], axis=1).astype(np.float32)
    vec = flow[ys.ravel(), xs.ravel()].astype(np.float32)
    try:
        M, inl = cv2.estimateAffinePartial2D(pts, pts + vec, method=cv2.RANSAC, ransacReprojThreshold=0.6)
    except cv2.error:
        M = None
    if M is None:
        out = flow.copy()
        out[..., 0] -= float(np.median(flow[..., 0]))
        out[..., 1] -= float(np.median(flow[..., 1]))
        return out
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    cam_x = M[0, 0] * gx + M[0, 1] * gy + M[0, 2] - gx
    cam_y = M[1, 0] * gx + M[1, 1] * gy + M[1, 2] - gy
    out = flow.copy()
    out[..., 0] -= cam_x
    out[..., 1] -= cam_y
    return out


def _flow_stats(gray_a: np.ndarray, gray_b: np.ndarray, den_small: np.ndarray, label_small: np.ndarray,
                n_zones: int, dt: float, scale_to_work: float, pixels_per_meter: float = 25.0):
    """Crowd motion between two frames via dense optical flow, weighted by where people are.

    Returns (overall_speed_mps, overall_opposing, [per-zone (speed, opposing, weight)])."""
    flow = cv2.calcOpticalFlowFarneback(gray_a, gray_b, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    w = np.clip(den_small, 0.0, None)
    # Camera motion (pan, tilt, zoom, rotation) moves the WHOLE picture coherently, a crowd does not.
    # Fit one global similarity transform (translation + rotation + scale) to the flow field with
    # RANSAC and subtract it, so only motion that differs from the camera's remains.
    flow = _remove_camera_motion(flow)
    mag = np.hypot(flow[..., 0], flow[..., 1])
    ang = np.arctan2(flow[..., 1], flow[..., 0])
    spd = np.clip(mag * scale_to_work / max(dt, 1e-3) / pixels_per_meter, 0.0, 3.5)

    def agg(mask: np.ndarray):
        ww = w[mask]
        tot = float(ww.sum())
        if tot <= 1e-9:
            return 0.0, 0.0, 0.0
        sp = float((spd[mask] * ww).sum() / tot)
        moving = mag[mask] > 0.12
        wm = ww[moving]
        if wm.sum() <= 1e-9:
            return sp, 0.0, tot
        a = ang[mask][moving]
        R = float(np.hypot((np.cos(a) * wm).sum(), (np.sin(a) * wm).sum()) / wm.sum())
        # random jitter in a motionless crowd has random directions; only call it 'opposing flow'
        # when the crowd is actually moving (speed above ~0.3 m/s)
        return sp, float(np.clip(1.0 - R, 0.0, 1.0)) * float(np.clip(sp / 0.3, 0.0, 1.0)), tot

    overall = agg(np.ones_like(w, dtype=bool))
    per_zone = [agg(label_small == i) for i in range(n_zones)]
    return overall[0], overall[1], per_zone


def _draw_density(frame: np.ndarray, den: np.ndarray, total: float, zone_counts: dict[str, float],
                  assigner: ZoneAssigner | None) -> np.ndarray:
    out = heatmap_overlay(frame, den)
    h, w = out.shape[:2]
    if assigner is not None:
        sx = (assigner.max_x - assigner.min_x) or 1.0
        sy = (assigner.max_y - assigner.min_y) or 1.0
        for z in assigner.zones:
            pts = np.array([[(vx - assigner.min_x) / sx * w, (vy - assigner.min_y) / sy * h] for vx, vy in z.polygon],
                           dtype=np.int32)
            cv2.polylines(out, [pts], True, (255, 255, 255), 2)
            cx, cy = int(pts[:, 0].mean()), int(pts[:, 1].mean())
            label = f"{z.code}: {int(round(zone_counts.get(z.code, 0)))}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)
            cv2.rectangle(out, (cx - tw // 2 - 6, cy - th - 8), (cx + tw // 2 + 6, cy + 8), (20, 20, 20), -1)
            cv2.putText(out, label, (cx - tw // 2, cy), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
    banner = f"CrowdPulse | Estimated people: {int(round(total)):,} | Density-map counting"
    cv2.rectangle(out, (0, 0), (w, 34), (30, 60, 100), -1)
    cv2.putText(out, banner, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    return out


# why the dense-crowd counter could not be used in the last run (shown as a warning)
_DENSITY_STATUS: dict[str, str] = {}


def decide_count_mode(density_est: float, detect_est: float | None, switch_count: float) -> tuple[bool, str]:
    """Pick density-map counting or person detection for an unseen clip.

    * very dense (>= switch_count by the density map): density map
    * a crowd (>= 15) where the detector misses at least 5 people and a quarter of the estimate:
      people are too small / occluded for boxes, so use the density map
    * otherwise detection (boxes, tracking, speeds work best on sparse scenes)
    """
    if density_est >= switch_count:
        return True, f"dense crowd (~{density_est:.0f} people)"
    if detect_est is not None and density_est >= 15 and density_est - detect_est >= max(5.0, 0.25 * density_est):
        return True, f"detector sees {detect_est:.0f} of ~{density_est:.0f} people (occlusion)"
    return False, f"sparse enough for person detection (~{density_est:.0f} people)"


def count_confidence(use_density: bool, density_est: float | None, detect_est: float | None, backend: str) -> str:
    """Plain-language confidence of the people count, shown with the result."""
    if use_density:
        return "medium: density-map estimate (typically within 10-20% on dense crowds)"
    if density_est is None:
        if backend != "ultralytics-yolo":
            return "low: HOG fallback detector, no cross-check available"
        return "medium: person detection, no density cross-check (PyTorch counter not loaded)"
    if density_est < 3 or (detect_est is not None and 0.8 <= (detect_est + 0.5) / (density_est + 0.5) <= 1.25):
        return "high: person detection agrees with the density-map cross-check"
    return "medium: person detection and density cross-check differ by more than 20%"


def _make_tracker(sample_gap: float) -> CentroidTracker:
    # remember people who vanish (behind a pillar, in a huddle) for ~10 s so they get their
    # old ID back when they reappear instead of a new number
    reid_window = max(10, int(round(10.0 / sample_gap))) if sample_gap > 0 else 40
    if sample_gap > 0.6:
        return CentroidTracker(min_hits=1, max_lost=2, reid_window=reid_window, sample_dt=sample_gap)
    # a real person is seen for at least ~0.5 s; with dense sampling a 2-sample blip
    # (a duplicate box during an overlap) would otherwise become an extra person
    min_hits = max(2, min(5, int(round(0.5 / sample_gap)))) if sample_gap > 0 else 2
    return CentroidTracker(min_hits=min_hits, reid_window=reid_window, sample_dt=sample_gap or None)


def _density_keyframes(cap: cv2.VideoCapture, counter, total: int, stride: int,
                       max_frames: int) -> dict[int, tuple[float, np.ndarray]]:
    """Run the density network on a few evenly spread samples ("keyframes").

    Why: DM-Count (VGG-19) costs seconds per frame on a laptop CPU - on a slow laptop up to a
    minute - while a crowd's size changes over seconds, not from one sample to the next. So the
    map is computed on as many keyframes as fit in ``settings.density_time_budget_s`` (4 to 12
    on a CPU; every sample on a GPU), and the count between keyframes is interpolated. The
    person detector still runs on every sample, so IDs and speeds keep their full rate.
    Returns {sample index: (count, density map)}.
    """
    n = max_frames if total <= 0 else min(max_frames, -(-total // stride))
    if n <= 0:
        return {}

    def at(k: int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, k * stride)
        ok, f = cap.read()
        if not ok or f is None:
            return None
        return counter.estimate(_maybe_downscale(f))

    keys: dict[int, tuple[float, np.ndarray]] = {}
    # maps already made while checking the scene (same network) count as keyframes
    for pos, (c, r) in list(_PROBE_MAPS.items()):
        k = int(round(pos / max(1, stride)))
        if c is counter and 0 <= k < n:
            keys[k] = r
    _PROBE_MAPS.clear()
    _PROBE_POS.clear()
    mid = n // 2
    t0 = time.perf_counter()
    r = at(mid)
    per_frame = max(1e-3, time.perf_counter() - t0)
    if r is not None:
        keys[mid] = r
    if getattr(counter, "device", "cpu") != "cpu":
        want = n
    else:
        want = int(settings.density_time_budget_s // per_frame)
        want = max(DENSITY_MIN_KEYS, min(DENSITY_MAX_KEYS, want))
    want = min(want, n)
    picks = {int(round(x)) for x in np.linspace(0, n - 1, want)}
    # skip a pick that sits right next to a keyframe we already have
    have = set(keys)
    picks = sorted(k for k in picks if all(abs(k - h) > max(1, n // (2 * want)) for h in have))
    progress.stage("estimating crowd density", len(picks) + 1)
    progress.step(1)
    for i, k in enumerate(picks):
        r = at(k)
        if r is not None:
            keys[k] = r
        progress.step(i + 2)
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    logger.info("pipeline.density %d keyframes of %d samples (%.1f s per map)", len(keys), n, per_frame)
    return keys


def _density_at(keys: dict[int, tuple[float, np.ndarray]], k: int) -> tuple[float, np.ndarray]:
    """Count at sample ``k`` (linear between keyframes) and the nearest keyframe's map,
    rescaled to that count."""
    if not keys:
        return 0.0, np.zeros((2, 2), np.float32)
    ks = sorted(keys)
    total = float(np.interp(k, ks, [keys[i][0] for i in ks]))
    near = min(ks, key=lambda i: abs(i - k))
    den = keys[near][1]
    s = float(den.sum())
    return total, (den * (total / s) if s > 1e-9 else den)


def read_probe_frames(cap: cv2.VideoCapture, total: int) -> list[np.ndarray]:
    """Frames at 25 %, 50 % and 75 % of the clip (downscaled like the main pass)."""
    probes: list[np.ndarray] = []
    for frac in (0.25, 0.5, 0.75):
        pos = int(total * frac) if total > 0 else 0
        if total > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
        ok, f = cap.read()
        if ok and f is not None:
            f = _maybe_downscale(f)
            _PROBE_POS[id(f)] = pos
            probes.append(f)
        if total <= 0:
            break
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    return probes


def _choose_count_mode(cap: cv2.VideoCapture, total: int, mode: str, width: int, height: int,
                       det: PersonDetector | None = None, probes: list[np.ndarray] | None = None):
    """Return (use_density, counter). 'auto' probes a few frames and switches when the crowd is dense
    or the detector clearly misses people that the density map sees."""
    mode = (mode or "auto").lower()
    if mode == "detect":
        return False, None
    try:
        counter = get_density_counter()
    except Exception as exc:  # weights missing / no internet / torch problem
        logger.warning("pipeline.mode density counter unavailable (%s) -> using person detection", exc)
        _DENSITY_STATUS["unavailable"] = str(exc)
        return False, None
    if mode == "density":
        return True, counter
    # auto: look at 25%, 50%, 75% of the clip. Person detection is cheap (~30 ms); the
    # density network is not (several seconds per frame on a laptop CPU), so it runs once
    # as a cross-check, and on all three frames only when the scene looks like a crowd.
    probes = probes if probes is not None else read_probe_frames(cap, total)
    if not probes:
        return False, None
    det_counts: list[float] = []
    if det is not None:
        det_counts = [float(len(det.detect(p))) for p in probes]
    det_est = float(np.median(det_counts)) if det_counts else None
    mid = probes[len(probes) // 2]
    _PROBE_MAPS.clear()

    def probe(p):
        r = counter.estimate(p)
        if id(p) in _PROBE_POS:
            _PROBE_MAPS[_PROBE_POS[id(p)]] = (counter, r)  # reused as density keyframes
        return r[0]

    first = probe(mid)
    estimates = [first]
    if first >= CROWD_PROBE_MIN or (det_est is not None and det_est >= CROWD_PROBE_MIN):
        estimates += [probe(p) for i, p in enumerate(probes) if p is not mid]
    est = float(np.median(estimates))
    from app.ai.perception.density_counter import EXTREME_CROWD, get_density_counter as _gdc, resolve_weights

    if (settings.density_weights or "auto").lower() == "auto" and est >= EXTREME_CROWD:
        # hundreds of people packed together: the QNRF-trained weights count these best
        counter = _gdc("QNRF")
        est = float(np.median([counter.estimate(p)[0] for p in probes]))
    use, reason = decide_count_mode(est, det_est, settings.density_switch_count)
    _DENSITY_STATUS["density_est"] = f"{est:.1f}"
    if det_est is not None:
        _DENSITY_STATUS["detect_est"] = f"{det_est:.1f}"
    _DENSITY_STATUS["reason"] = reason
    logger.info("pipeline.mode auto probe density=%s detect=%s -> %s (%s)",
                [int(e) for e in estimates], det_counts, "DENSITY" if use else "detect", reason)
    return use, counter if use else None


def choose_tiling(det: PersonDetector, probes: list[np.ndarray]) -> bool | None:
    """Decide once per clip whether tiled detection is worth its cost (~7x slower).

    Tiles help when people are small (far camera, big crowd). On the probe frames we compare a
    single full-frame pass with the tiled pass: tiling is kept only if it finds clearly more
    people. Returns None when the detector does not tile anyway.
    """
    if not hasattr(det, "set_tiling"):
        return None
    det.set_tiling(None)  # the detector is shared: start every clip from the default rule
    if not probes:
        return None
    h, w = probes[0].shape[:2]
    if not should_tile(settings.yolo_tiling, w, h, settings.yolo_tile_size):
        return None
    if (settings.yolo_tiling or "auto").lower() != "auto":
        return None
    det.set_tiling(False)
    plain = [len(det.detect(p)) for p in probes]
    det.set_tiling(True)
    tiled = [len(det.detect(p)) for p in probes]
    gain = float(np.median(tiled)) - float(np.median(plain))
    use = gain >= max(2.0, 0.15 * float(np.median(plain)))
    det.set_tiling(use)
    logger.info("pipeline.tiling probe plain=%s tiled=%s -> %s", plain, tiled, "ON" if use else "off")
    return use


def _precompute_detections(
    path: Path, det: PersonDetector, stride: int, max_frames: int, patches: list | None = None
) -> list[list]:
    """Detect on exactly the frames the main loop will sample (needed for whole-clip filtering).

    If ``patches`` is a list, a grey thumbnail per detection is appended to it (liveness check).
    """
    cap = cv2.VideoCapture(str(path))
    out: list[list] = []
    idx = 0
    try:
        while len(out) < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % stride != 0:
                idx += 1
                continue
            if frame is None or not isinstance(frame, np.ndarray):
                idx += 1
                continue
            small = _maybe_downscale(frame)
            dets = det.detect(small)
            out.append(dets)
            if patches is not None:
                patches.append(frame_patches(small, dets))
            progress.step(len(out))
            idx += 1
    finally:
        cap.release()
    return out


def process_video_file(path, **kwargs) -> "VideoDetectionResult":
    """Analyse a clip (see ``_process_video_file``), reporting live progress for the UI."""
    progress.start(kwargs.pop("display_name", None) or Path(path).name)
    try:
        return _process_video_file(path, **kwargs)
    finally:
        progress.finish()


def _process_video_file(
    path: str | Path,
    *,
    frame_stride: int = 10,
    max_frames: int = 120,
    detector: PersonDetector | None = None,
    zones: list[ZoneDef] | None = None,
    venue_zones: list[dict] | None = None,
    annotated_out: str | Path | None = None,
    preview_out: str | Path | None = None,
    static_filter: bool | None = None,
    count_mode: str | None = None,
    visible_area_m2: float | None = None,
) -> VideoDetectionResult:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Video not found: {path}")
    if path.stat().st_size <= 0:
        raise ValueError(f"Video file is empty: {path.name}")

    progress.stage("preparing video")
    path = ensure_opencv_readable(path)
    path, proxy_note = make_analysis_proxy(path)
    det = detector or get_person_detector()
    tracker = CentroidTracker()
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open video (unsupported or corrupt): {path.name}")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    if fps <= 0 or fps > 240:
        fps = 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 360)
    if src_w <= 0 or src_h <= 0:
        cap.release()
        raise ValueError(f"Video has invalid dimensions: {path.name}")
    # Sample across the *entire* clip so a 10-minute CCTV file is not reduced to the first few seconds.
    if total > max_frames:
        stride = max(1, int(math.ceil(total / float(max_frames))))
    else:
        stride = 1 if total > 0 else max(1, frame_stride)
    # Time between analysed frames. Long clips are sampled sparsely, and a person can walk
    # several metres between samples, so the tracker cannot demand two matched sightings
    # before counting someone (that is what made counts jump 1,2,3 -> 6 and miss people).
    sample_gap = stride / fps if fps > 0 else 0.0
    tracker = _make_tracker(sample_gap)
    width, height = src_w, src_h
    if max(src_w, src_h) > MAX_DETECT_SIDE:
        scale = MAX_DETECT_SIDE / float(max(src_w, src_h))
        width = max(2, int(src_w * scale) - int(src_w * scale) % 2)
        height = max(2, int(src_h * scale) - int(src_h * scale) % 2)
    logger.info(
        "pipeline.detect start path=%s total_frames=%s fps=%.1f stride=%s max_frames=%s size=%sx%s",
        path.name,
        total,
        fps,
        stride,
        max_frames,
        width,
        height,
    )

    zone_defs = zones or zones_from_venue_dict(venue_zones or [])
    assigner = ZoneAssigner(zone_defs, width, height) if zone_defs else None
    _DENSITY_STATUS.clear()
    progress.stage("checking the scene")
    probes = read_probe_frames(cap, total)
    tiling = choose_tiling(det, probes)
    use_density, dcounter = _choose_count_mode(
        cap, total, count_mode or settings.count_mode, width, height, det, probes=probes
    )
    if use_density and max_frames > DENSITY_TRACK_MAX_FRAMES:
        # in density mode the detector only follows the clearly visible people: fewer samples
        max_frames = DENSITY_TRACK_MAX_FRAMES
        if total > max_frames:
            stride = max(1, int(math.ceil(total / float(max_frames))))
        sample_gap = stride / fps if fps > 0 else 0.0
        tracker = _make_tracker(sample_gap)
    density_keys: dict[int, tuple[float, np.ndarray]] = {}
    if use_density:
        # the count comes from the density map; the detector only follows clearly visible
        # people, for which one plain pass is enough (tiles cost ~7x and add half-hidden ones)
        if hasattr(det, "set_tiling"):
            det.set_tiling(False)
        density_keys = _density_keyframes(cap, dcounter, total, stride, max_frames)
    # dense-mode state
    flow_gap = 1 if stride <= 1 else max(1, min(stride - 1, int(round(fps * 0.25))))
    pending_flow: dict | None = None
    label_cache: dict[tuple[int, int], np.ndarray] = {}
    dz_speed: dict[str, list[float]] = {z.code: [] for z in zone_defs}
    dz_opp: dict[str, list[float]] = {z.code: [] for z in zone_defs}

    timeline: list[TimelinePoint] = []
    sample_boxes: list[dict] = []
    samples: list[TrackSample] = []
    idx = 0
    processed = 0
    counts: list[int] = []
    zone_series: dict[str, list[int]] = {z.code: [] for z in zone_defs}
    seen_tracks: set[int] = set()
    prev_centroids: dict[int, tuple[float, float, float]] = {}  # tid -> x,y,t

    writer: cv2.VideoWriter | None = None
    annotated_path: str | None = None
    preview_path: str | None = None
    best_preview: tuple[int, np.ndarray] | None = None  # (count, frame)
    best_rank: tuple[int, int] = (-1, -1)  # (shown count, boxes agree with it)
    pending_draw: tuple | None = None

    def _emit_detect_frame(j, frame_j, present_j, unique_j, has_people, all_counts, n):
        nonlocal best_preview, best_rank
        shown = int(round(float(np.median(all_counts[max(0, j - 1):min(n, j + 2)]))))
        annotated_j = _draw_detections(frame_j, present_j, frame_count=shown, unique_so_far=unique_j)
        if writer is not None:
            writer.write(annotated_j)
        if frames_dir is not None:
            cv2.imwrite(str(frames_dir / f"{j:04d}.jpg"), annotated_j)
        # evidence frame: the busiest moment, preferring a frame whose boxes match its banner
        rank = (shown, int(len(present_j) == shown))
        if has_people and rank >= best_rank:
            best_rank = rank
            best_preview = (shown, annotated_j)
    write_fps = max(2.0, min(fps / stride, 12.0))
    frames_dir: Path | None = None
    if annotated_out:
        out_p = Path(annotated_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        # Raw OpenCV writer (mp4v) — will be transcoded to H.264 for browsers
        raw_p = out_p.with_name(out_p.stem + "_raw.mp4")
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(raw_p), fourcc, write_fps, (width, height))
        if writer.isOpened():
            annotated_path = str(raw_p.resolve())
        else:
            logger.warning("Annotated VideoWriter failed to open path=%s", raw_p)
            writer = None
        frames_dir = out_p.parent / f"{out_p.stem}_frames"
        if frames_dir.exists():
            for old in frames_dir.glob("*.jpg"):
                old.unlink(missing_ok=True)
        frames_dir.mkdir(parents=True, exist_ok=True)

    use_static_filter = settings.static_filter_enabled if static_filter is None else static_filter
    pre_dets: list[list] | None = None
    if use_static_filter and not use_density:
        progress.stage("detecting people", max_frames if total <= 0 else min(max_frames, -(-total // stride)))
        pre_patches: list = []
        pre_dets = _precompute_detections(path, det, stride, max_frames, pre_patches)
        pre_dets, n_static = suppress_static_detections(
            pre_dets, max_mean_conf=settings.static_filter_max_conf, patches=pre_patches
        )
        if n_static:
            logger.info("pipeline.detect static_filter removed %d fixed-object detections", n_static)

    progress.stage(
        "tracking people" if (pre_dets is not None or use_density) else "detecting people",
        max_frames if total <= 0 else min(max_frames, -(-total // stride)),
    )
    while processed < max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        if use_density and pending_flow is not None and idx == pending_flow["idx"] + flow_gap:
            nb = _maybe_downscale(frame) if frame is not None else None
            if nb is not None:
                fw = pending_flow["gray"].shape[1]
                gray_b = cv2.cvtColor(cv2.resize(nb, (fw, pending_flow["gray"].shape[0])), cv2.COLOR_BGR2GRAY)
                dt_flow = flow_gap / fps
                sp, opp, per_zone = _flow_stats(
                    pending_flow["gray"], gray_b, pending_flow["den"], pending_flow["label"],
                    len(zone_defs), dt_flow, scale_to_work=width / float(fw),
                )
                tp = timeline[pending_flow["k"]]
                tp.mean_speed, tp.opposing_flow = round(sp, 3), round(opp, 3)
                for zi, z in enumerate(zone_defs):
                    if per_zone[zi][2] > 1e-9:
                        dz_speed[z.code].append(per_zone[zi][0])
                        dz_opp[z.code].append(per_zone[zi][1])
            pending_flow = None

        if idx % stride != 0:
            idx += 1
            continue

        if frame is None or not isinstance(frame, np.ndarray):
            idx += 1
            continue

        frame = _maybe_downscale(frame)

        if use_density:
            d_total, d_map = _density_at(density_keys, processed)
            fh, fw_ = frame.shape[:2]
            label_full = None
            zone_counts_f: dict[str, float] = {}
            if zone_defs:
                key = (fh, fw_)
                if key not in label_cache:
                    label_cache[key] = _zone_label_map(assigner, fw_, fh)
                full_den = resize_density(d_map, fw_, fh)
                lab = label_cache[key]
                zone_counts_f = {z.code: float(full_den[lab == i].sum()) for i, z in enumerate(zone_defs)}
            t_sec = idx / fps if fps > 0 else float(idx)
            count = int(round(d_total))
            zc_int = {c: int(round(v)) for c, v in zone_counts_f.items()}
            for code in zone_series:
                zone_series[code].append(int(zc_int.get(code, 0)))
            timeline.append(
                TimelinePoint(
                    frame_index=idx, time_sec=round(t_sec, 3), count=count, avg_confidence=0.0,
                    zone_counts=zc_int or {z.code: 0 for z in zone_defs}, active_tracks=0,
                    mean_speed=0.0, opposing_flow=0.0,
                )
            )
            counts.append(count)
            # set up optical flow for this sample (completed when the neighbour frame arrives)
            fw_small = 480
            fh_small = max(2, int(round(fh * fw_small / fw_)))
            small = cv2.resize(frame, (fw_small, fh_small))
            if zone_defs:
                lab_small = cv2.resize(label_cache[(fh, fw_)].astype(np.uint8), (fw_small, fh_small),
                                       interpolation=cv2.INTER_NEAREST).astype(np.int16)
            else:
                lab_small = np.zeros((fh_small, fw_small), dtype=np.int16)
            pending_flow = {
                "idx": idx, "k": len(timeline) - 1,
                "gray": cv2.cvtColor(small, cv2.COLOR_BGR2GRAY),
                "den": cv2.resize(d_map, (fw_small, fh_small), interpolation=cv2.INTER_LINEAR),
                "label": lab_small,
            }
            annotated = _draw_density(frame, d_map, d_total, zone_counts_f, assigner)
            # Also follow the people who are clearly visible, so they keep IDs (and speeds) even
            # though the total comes from the density map (it also counts half-hidden people).
            vis = tracker.update(det.detect(frame), frame=frame)
            vis_present = tracker.present_tracks(max_gap=1, frame_size=(fw_, fh))
            for t in vis:
                if t.track_id > 0:
                    seen_tracks.add(t.track_id)
            timeline[-1].active_tracks = len(vis_present)
            annotated = _draw_detections(
                annotated, vis_present, frame_count=count, unique_so_far=len(seen_tracks),
                banner=(f"CrowdPulse | Estimated people: {count} | Tracked individually: "
                        f"{len(vis_present)} | IDs: {len(seen_tracks)}"),
            )
            if writer is not None:
                writer.write(annotated)
            if frames_dir is not None:
                cv2.imwrite(str(frames_dir / f"{processed:04d}.jpg"), annotated)
            if best_preview is None or count >= best_preview[0]:
                best_preview = (count, annotated.copy())
            processed += 1
            progress.step(processed)
            idx += 1
            continue

        if pre_dets is not None and processed < len(pre_dets):
            detections = pre_dets[processed]
        else:
            detections = det.detect(frame)
        active = tracker.update(detections, frame=frame)
        for t in active:
            if t.track_id > 0:
                seen_tracks.add(t.track_id)
        # people in view = matched now + confirmed people missed for one sample (occlusion)
        present = tracker.present_tracks(max_gap=1, frame_size=(frame.shape[1], frame.shape[0]))

        t_sec = idx / fps if fps > 0 else float(idx)
        frame_speeds: list[float] = []
        frame_headings: list[float] = []

        zone_counts: dict[str, int] = {z.code: 0 for z in zone_defs}
        active_ids = {t.track_id for t in active}
        for t in present:
            foot = ((t.bbox[0] + t.bbox[2]) / 2.0, t.bbox[3])
            z = assigner.assign(foot) if assigner else None
            zc = z.code if z else None
            if zc:
                zone_counts[zc] = zone_counts.get(zc, 0) + 1
            if t.track_id not in active_ids:
                continue  # coasting (not seen this sample): counted, but no new motion sample
            samples.append(
                TrackSample(
                    track_id=t.track_id,
                    zone_code=zc,
                    x=foot[0],
                    y=foot[1],
                    time_sec=t_sec,
                    confidence=t.confidence,
                    height_px=float(t.bbox[3] - t.bbox[1]),
                )
            )
            prev = prev_centroids.get(t.track_id)
            # speed only from sightings close in time; across long gaps the ID match is a guess
            if prev and (t_sec - prev[2]) <= 1.0:
                dt = max(t_sec - prev[2], 1e-3)
                dist = float(np.hypot(foot[0] - prev[0], foot[1] - prev[1]))
                ppm = max(float(t.bbox[3] - t.bbox[1]), 8.0) / PERSON_HEIGHT_M
                speed = (dist / ppm) / dt
                frame_speeds.append(speed)
                frame_headings.append(float(np.arctan2(foot[1] - prev[1], foot[0] - prev[0])))
            prev_centroids[t.track_id] = (foot[0], foot[1], t_sec)

        for code in zone_series:
            zone_series[code].append(int(zone_counts.get(code, 0)))

        count = len(present)
        confs = [t.confidence for t in active]
        avg_conf = float(np.mean(confs)) if confs else 0.0
        mean_speed = float(np.mean(frame_speeds)) if frame_speeds else 0.0
        opposing = 0.0
        if len(frame_headings) >= 2:
            arr = np.asarray(frame_headings)
            R = float(np.hypot(np.mean(np.cos(arr)), np.mean(np.sin(arr))))
            opposing = float(np.clip(1.0 - R, 0.0, 1.0))

        timeline.append(
            TimelinePoint(
                frame_index=idx,
                time_sec=round(t_sec, 3),
                count=count,
                avg_confidence=round(avg_conf, 3),
                zone_counts=zone_counts,
                active_tracks=len(active),
                mean_speed=round(mean_speed, 3),
                opposing_flow=round(opposing, 3),
                raw_count=count,
            )
        )
        counts.append(count)
        if not sample_boxes and active:
            sample_boxes = [
                {
                    "track_id": t.track_id,
                    "bbox": t.bbox,
                    "confidence": round(t.confidence, 3),
                }
                for t in active[:12]
            ]

        # The reported count is smoothed afterwards (centred median of 3, see smooth_counts), so
        # a frame is drawn one sample late, once its neighbour is known: the banner then shows
        # the same number as the timeline and the "peak" card (not a one-sample spike of 9
        # when the peak is 8).
        if pending_draw is not None:
            _emit_detect_frame(*pending_draw, counts, len(counts))
        pending_draw = (processed, frame, list(present), len(seen_tracks), bool(active))

        processed += 1
        progress.step(processed)
        idx += 1

    if pending_draw is not None:
        _emit_detect_frame(*pending_draw, counts, len(counts))
        pending_draw = None
    cap.release()
    if writer is not None:
        writer.release()

    # Convert raw mp4v → H.264 browser-playable file at annotated_out path
    if annotated_path and annotated_out:
        raw = Path(annotated_path)
        final = Path(annotated_out)
        progress.stage("saving the annotated video")
        converted = transcode_browser_mp4(raw, fps=write_fps)
        if converted and converted.exists():
            if converted.resolve() != final.resolve():
                if final.exists():
                    final.unlink(missing_ok=True)
                converted.replace(final)
            annotated_path = str(final.resolve())
        elif raw.exists():
            # Fallback: keep raw (may not play in Chrome)
            if final.exists():
                final.unlink(missing_ok=True)
            raw.replace(final)
            annotated_path = str(final.resolve())

    if best_preview is not None and preview_out:
        prev_p = Path(preview_out)
        prev_p.parent.mkdir(parents=True, exist_ok=True)
        if cv2.imwrite(str(prev_p), best_preview[1]):
            preview_path = str(prev_p.resolve())
    elif annotated_path and preview_out is None:
        pass

    duration = (total / fps) if fps > 0 and total > 0 else (timeline[-1].time_sec if timeline else 0.0)

    warnings: list[str] = []
    if not use_density:
        # one-sample spikes/dips are detector noise, not people arriving and leaving
        counts = smooth_counts(counts)
        for code in list(zone_series):
            zone_series[code] = smooth_counts(zone_series[code])
        for i, tp in enumerate(timeline):
            tp.count = counts[i]
            tp.zone_counts = {c: zone_series[c][i] for c in zone_series}
        if det.info.backend != "ultralytics-yolo":
            warnings.append(
                "Counted with the fallback OpenCV HOG detector because YOLO is not installed. "
                "HOG misses small, seated and partly hidden people, so counts are likely too low. "
                "Install YOLO: pip install -r requirements-ml.txt"
            )
        if _DENSITY_STATUS.get("unavailable"):
            warnings.append(
                "Dense-crowd counting is unavailable (PyTorch / DM-Count weights not installed), so people "
                "were counted one box at a time. In packed crowds (temple queues, Hajj, festivals) this "
                "counts far too few. Install: pip install -r requirements-ml.txt"
            )
        if processed > 0 and not any(raw for raw in (tp.raw_count for tp in timeline)):
            warnings.append(
                "No people were detected in any analysed frame. If the video does show people, "
                "the detector could not see them (too small, too dark, or HOG fallback); "
                "the zone is reported as empty, not as safe."
            )
        if sample_gap > 1.0:
            warnings.append(
                f"Long clip: one frame analysed every {sample_gap:.1f} s, so walking speed and "
                "flow direction are not measured for people who moved between frames."
            )

    if processed == 0:
        logger.warning("pipeline.detect empty_frames path=%s — no readable frames", path.name)
    else:
        logger.info(
            "pipeline.detect done path=%s frames=%s max_count=%s tracks=%s",
            path.name,
            processed,
            max(counts) if counts else 0,
            len(seen_tracks),
        )

    if use_density:
        # density mode: the last sampled frame can be a camera pan to the stage, so report the clip
        # average (this is also what the risk score uses) to keep cards and scores consistent
        latest_counts = {
            z.code: (int(round(float(np.mean(zone_series[z.code])))) if zone_series[z.code] else 0)
            for z in zone_defs
        }
    else:
        latest_counts = {z.code: (zone_series[z.code][-1] if zone_series[z.code] else 0) for z in zone_defs}
    if use_density and visible_area_m2 and visible_area_m2 > 0 and assigner is not None and zone_defs:
        # Operator-supplied ground area actually visible to the camera. The venue seed areas describe
        # whole zones, but a close-up camera only sees a slice of them, which makes density far too
        # low. Split the visible area across zones by each zone's share of the frame.
        lab = _zone_label_map(assigner, 160, 90)
        shares = np.bincount(lab.ravel().astype(np.int64), minlength=len(zone_defs)).astype(float)
        shares = shares[: len(zone_defs)]
        shares = shares / max(shares.sum(), 1.0)
        zone_defs = [
            dataclasses.replace(z, area_m2=max(float(visible_area_m2) * float(shares[i]), 1.0))
            for i, z in enumerate(zone_defs)
        ]
    zone_areas = {z.code: z.area_m2 for z in zone_defs}
    if use_density:
        zone_analytics = {}
        for code, area in zone_areas.items():
            cnt = int(latest_counts.get(code, 0))
            dens = cnt / max(area, 1e-6)
            sp_l, op_l = dz_speed.get(code, []), dz_opp.get(code, [])
            msp = float(np.mean(sp_l)) if sp_l else 0.0
            opp = float(np.mean(op_l)) if op_l else 0.0
            zone_analytics[code] = {
                "count": cnt,
                "density": round(dens, 4),
                "mean_speed": round(msp, 3),
                "opposing_flow": round(opp, 3),
                "congestion_index": round(float(np.clip((dens / 4.0) * (1.0 - min(msp / 1.2, 1.0)), 0.0, 1.0)), 3),
                "abnormal_motion": round(running_share(sp_l), 3),
                "group_cohesion": 0.0,
                "exit_pressure": round(float(np.clip(dens / 3.0 + opp * 0.5, 0.0, 2.0)), 3),
                "avg_confidence": 0.0,
                "speed_samples": len(sp_l),
            }
    else:
        zone_analytics = compute_zone_analytics(
            samples,
            zone_areas=zone_areas,
            latest_counts=latest_counts,
        )

    sample_times = [p.time_sec for p in timeline]
    zone_summary: dict[str, dict] = {}
    busiest = int(np.argmax(counts)) if counts else 0  # the one moment with the most people
    for z in zone_defs:
        series = zone_series.get(z.code, [])
        latest = latest_counts.get(z.code, 0)
        analytics = zone_analytics.get(z.code, {})
        zone_summary[z.code] = {
            "zone_id": z.id,
            "name": z.name,
            "area_m2": z.area_m2,
            "latest_count": latest,
            "count_at_busiest": series[busiest] if busiest < len(series) else 0,
            "max_count": max(series) if series else 0,
            "avg_count": round(float(np.mean(series)), 3) if series else 0.0,
            "density": analytics.get("density", round(latest / max(z.area_m2, 1e-6), 4)),
            "mean_speed": analytics.get("mean_speed", 0.0),
            "opposing_flow": analytics.get("opposing_flow", 0.0),
            "congestion_index": analytics.get("congestion_index", 0.0),
            "abnormal_motion": analytics.get("abnormal_motion", 0.0),
            "group_cohesion": analytics.get("group_cohesion", 0.0),
            "exit_pressure": analytics.get("exit_pressure", 0.0),
            "speed_samples": int(analytics.get("speed_samples", 0) or 0),
            # measured head-count slope over the clip (people per minute); the twin divides it
            # by the same area it uses for density, so the forecaster gets p/m^2 per minute
            "count_trend_per_min": density_trend_per_min(series, sample_times, 1.0),
        }

    return VideoDetectionResult(
        engine=dcounter.label if use_density else det.info.name,
        backend="density-map" if use_density else det.info.backend,
        tracker="optical-flow" if use_density else "centroid-iou",
        fps=round(fps, 3),
        frame_count=total,
        frames_processed=processed,
        frame_stride=stride,
        duration_sec=round(float(duration), 3),
        max_count=max(counts) if counts else 0,
        avg_count=round(float(np.mean(counts)), 3) if counts else 0.0,
        timeline=timeline,
        sample_boxes=sample_boxes,
        zone_summary=zone_summary,
        unique_tracks=len(seen_tracks),
        zone_analytics=zone_analytics,
        annotated_path=annotated_path,
        preview_path=preview_path,
        sample_gap_sec=round(sample_gap, 3),
        warnings=warnings,
        analysis_note=proxy_note or "",
        count_confidence=count_confidence(
            use_density,
            float(_DENSITY_STATUS["density_est"]) if "density_est" in _DENSITY_STATUS else None,
            float(_DENSITY_STATUS["detect_est"]) if "detect_est" in _DENSITY_STATUS else None,
            det.info.backend,
        ),
        count_mode_reason=_DENSITY_STATUS.get("reason", "density counter unavailable"
                                              if "unavailable" in _DENSITY_STATUS else "fixed count mode"),
    )


def result_to_dict(result: VideoDetectionResult) -> dict:
    return {
        "engine": result.engine,
        "backend": result.backend,
        "tracker": result.tracker,
        "fps": result.fps,
        "frame_count": result.frame_count,
        "frames_processed": result.frames_processed,
        "frame_stride": result.frame_stride,
        "duration_sec": result.duration_sec,
        "max_count": result.max_count,
        "avg_count": result.avg_count,
        "unique_tracks": result.unique_tracks,
        "zone_summary": result.zone_summary,
        "zone_analytics": result.zone_analytics,
        "timeline": [asdict(p) for p in result.timeline],
        "sample_boxes": result.sample_boxes,
        "sample_gap_sec": result.sample_gap_sec,
        "warnings": result.warnings,
        "count_confidence": result.count_confidence,
        "count_mode_reason": result.count_mode_reason,
        "analysis_note": result.analysis_note,
        "annotated_path": result.annotated_path,
        "preview_path": result.preview_path,
    }
