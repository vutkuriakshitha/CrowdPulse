"""Cheap appearance signature for keeping one ID per person (re-identification).

A deep re-ID network would be better, but it needs extra weights and a GPU to run at video
speed. Clothing colour is a strong, free cue on CCTV: the torso and legs of a person keep their
colours from frame to frame, while two people who cross usually do not share both.

Signature: HSV colour histograms of the torso (10-45 % of box height) and legs (45-90 %),
using the central 60 % of the box width to leave out background. Hue is only meaningful for
saturated pixels, so grey/black/white clothing falls into separate value-only bins.
Each part is an L1-normalised histogram; we keep its square root so that
``1 - dot(a, b)`` is a Hellinger-style distance in [0, 1].
"""

from __future__ import annotations

import cv2
import numpy as np

H_BINS, S_BINS, V_BINS = 8, 3, 3
GREY_BINS = 4  # value bins for unsaturated pixels
_PART_LEN = H_BINS * S_BINS * V_BINS + GREY_BINS


def _part_hist(hsv: np.ndarray) -> np.ndarray | None:
    if hsv.size == 0:
        return None
    h = hsv[..., 0].astype(np.int32)
    s = hsv[..., 1].astype(np.int32)
    v = hsv[..., 2].astype(np.int32)
    colour = s >= 50
    hist = np.zeros(_PART_LEN, dtype=np.float64)
    if colour.any():
        hi = np.minimum(h[colour] * H_BINS // 180, H_BINS - 1)
        si = np.minimum((s[colour] - 50) * S_BINS // 206, S_BINS - 1)
        vi = np.minimum(v[colour] * V_BINS // 256, V_BINS - 1)
        idx = (hi * S_BINS + si) * V_BINS + vi
        hist[: H_BINS * S_BINS * V_BINS] = np.bincount(idx, minlength=H_BINS * S_BINS * V_BINS)
    grey = ~colour
    if grey.any():
        gi = np.minimum(v[grey] * GREY_BINS // 256, GREY_BINS - 1)
        hist[H_BINS * S_BINS * V_BINS:] = np.bincount(gi, minlength=GREY_BINS)
    total = hist.sum()
    if total <= 0:
        return None
    return np.sqrt(hist / total)


def appearance_feature(frame: np.ndarray | None, bbox: list[float]) -> np.ndarray | None:
    """Unit-length signature of the person in ``bbox``; None if the box is too small."""
    if frame is None or frame.ndim != 3:
        return None
    fh, fw = frame.shape[:2]
    x1, y1, x2, y2 = (int(round(v)) for v in bbox)
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(fw, x2), min(fh, y2)
    w, h = x2 - x1, y2 - y1
    if w < 6 or h < 16:
        return None
    cx1 = x1 + int(0.2 * w)
    cx2 = max(cx1 + 2, x2 - int(0.2 * w))
    hsv = cv2.cvtColor(frame[y1:y2, cx1:cx2], cv2.COLOR_BGR2HSV)
    torso = _part_hist(hsv[int(0.10 * h): int(0.45 * h)])
    legs = _part_hist(hsv[int(0.45 * h): int(0.90 * h)])
    if torso is None or legs is None:
        return None
    feat = np.concatenate([torso, legs]) / np.sqrt(2.0)
    return feat


def appearance_distance(a: np.ndarray | None, b: np.ndarray | None) -> float | None:
    """0 = identical colours, 1 = nothing in common. None when either is unknown."""
    if a is None or b is None:
        return None
    return float(np.clip(1.0 - float(np.dot(a, b)), 0.0, 1.0))
