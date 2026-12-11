"""Person detection engines for CCTV frames.

Primary: Ultralytics YOLO nano (yolov8n) — small/fast for demos
Fallback: OpenCV HOG pedestrian detector (CPU-friendly)
Both engines are cached in-process via lru_cache.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class Detection:
    bbox: list[float]  # x1,y1,x2,y2
    confidence: float
    class_name: str = "person"


@dataclass
class EngineInfo:
    name: str
    backend: str


def _nms(dets: list[Detection], iou_thr: float) -> list[Detection]:
    """Greedy class-agnostic NMS; also drops a box mostly contained in a stronger one
    (tile seams produce half-person boxes inside a full-person box)."""
    if not dets:
        return []
    order = sorted(dets, key=lambda d: d.confidence, reverse=True)
    keep: list[Detection] = []
    for d in order:
        x1, y1, x2, y2 = d.bbox
        area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
        dup = False
        for k in keep:
            kx1, ky1, kx2, ky2 = k.bbox
            iw = max(0.0, min(x2, kx2) - max(x1, kx1))
            ih = max(0.0, min(y2, ky2) - max(y1, ky1))
            inter = iw * ih
            if inter <= 0:
                continue
            karea = max(0.0, kx2 - kx1) * max(0.0, ky2 - ky1)
            iou = inter / (area + karea - inter + 1e-9)
            if iou >= iou_thr or inter / max(min(area, karea), 1e-9) >= 0.8:
                dup = True
                break
        if not dup:
            keep.append(d)
    return keep


def tile_windows(w: int, h: int, tile: int, overlap: float) -> list[tuple[int, int, int, int]]:
    """Overlapping tile windows (x1, y1, x2, y2) covering a w x h frame."""
    tile = max(64, int(tile))
    step = max(32, int(tile * (1.0 - min(max(overlap, 0.0), 0.9))))

    def starts(total: int) -> list[int]:
        if total <= tile:
            return [0]
        xs = list(range(0, total - tile + 1, step))
        if xs[-1] != total - tile:
            xs.append(total - tile)
        return xs

    return [(x, y, min(x + tile, w), min(y + tile, h)) for y in starts(h) for x in starts(w)]


def should_tile(mode: str, w: int, h: int, tile: int) -> bool:
    mode = (mode or "auto").lower()
    if mode in ("off", "false", "0", "no"):
        return False
    if mode in ("on", "true", "1", "yes"):
        return True
    # auto: the frame is clearly bigger than one model input, so distant people would be
    # shrunk below what the model can see in a single full-frame pass
    return max(w, h) >= int(tile * 1.4)


def tiled_detect(
    frame: np.ndarray,
    detect_fn,
    *,
    tile: int,
    overlap: float,
    iou_thr: float,
) -> list[Detection]:
    """Full-frame pass (for large/near people) + overlapping tiles (for small/far people),
    merged with NMS. ``detect_fn(img) -> list[Detection]`` in that image's coordinates."""
    h, w = frame.shape[:2]
    merged: list[Detection] = list(detect_fn(frame))
    for x1, y1, x2, y2 in tile_windows(w, h, tile, overlap):
        if x1 == 0 and y1 == 0 and x2 == w and y2 == h:
            continue
        for d in detect_fn(frame[y1:y2, x1:x2]):
            bx1, by1, bx2, by2 = d.bbox
            merged.append(
                Detection(bbox=[bx1 + x1, by1 + y1, bx2 + x1, by2 + y1], confidence=d.confidence)
            )
    return _nms(merged, iou_thr)


class PersonDetector:
    def detect(self, frame: np.ndarray) -> list[Detection]:
        raise NotImplementedError

    @property
    def info(self) -> EngineInfo:
        raise NotImplementedError


class YoloPersonDetector(PersonDetector):
    def __init__(
        self,
        model_name: str | None = None,
        conf: float | None = None,
        imgsz: int | None = None,
        iou: float | None = None,
    ):
        from ultralytics import YOLO  # type: ignore

        self._name = model_name or settings.yolo_model_name
        self.conf = conf if conf is not None else settings.yolo_conf
        self.imgsz = imgsz if imgsz is not None else settings.yolo_imgsz
        self.iou = iou if iou is not None else settings.yolo_iou
        self.model = YOLO(self._name)
        self._tiling: bool | None = None  # per-clip override chosen by the pipeline probe

    def set_tiling(self, on: bool | None) -> None:
        self._tiling = on

    @property
    def info(self) -> EngineInfo:
        return EngineInfo(name=self._name, backend="ultralytics-yolo")

    def detect(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        tile = self._tiling if self._tiling is not None else should_tile(
            settings.yolo_tiling, w, h, settings.yolo_tile_size
        )
        if tile:
            return tiled_detect(
                frame,
                self._detect_once,
                tile=settings.yolo_tile_size,
                overlap=settings.yolo_tile_overlap,
                iou_thr=self.iou,
            )
        return self._detect_once(frame)

    def _imgsz_for(self, frame: np.ndarray) -> int:
        """Run the model at the frame's own size (up to yolo_imgsz_max) instead of shrinking
        a 1280 px frame to 640: far-away people stay big enough to detect. On MOT17-02
        (official labels) this found 70 of the labelled people vs 42 at 640, at a similar
        speed to 640 + tiles, with fewer false boxes than tiling."""
        if not settings.yolo_imgsz_auto:
            return self.imgsz
        side = max(frame.shape[:2])
        side = int(-(-side // 32) * 32)
        return int(min(max(self.imgsz, side), settings.yolo_imgsz_max))

    def _detect_once(self, frame: np.ndarray) -> list[Detection]:
        results = self.model.predict(
            frame,
            conf=self.conf,
            iou=self.iou,
            classes=[0],  # person only
            imgsz=self._imgsz_for(frame),
            max_det=200,
            verbose=False,
        )
        out: list[Detection] = []
        if not results:
            return out
        boxes = results[0].boxes
        if boxes is None:
            return out
        for i in range(len(boxes)):
            xyxy = boxes.xyxy[i].tolist()
            conf = float(boxes.conf[i])
            out.append(Detection(bbox=xyxy, confidence=conf))
        return out


class HogPersonDetector(PersonDetector):
    """OpenCV HOG + SVM pedestrian detector (CPU-friendly fallback)."""

    def __init__(self):
        import cv2

        self.cv2 = cv2
        self.hog = cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    @property
    def info(self) -> EngineInfo:
        return EngineInfo(name="hog-pedestrian", backend="opencv")

    # The default people detector uses a 64x128 window, so a person must be ~100+ px tall
    # to be found. The old code shrank frames to 480 px, which made typical CCTV people
    # ~50 px tall and HOG found almost nobody. Work at ~1150 px on the long side instead.
    MIN_SIDE = 960
    MAX_SIDE = 1280

    def detect(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        side = max(h, w)
        target = min(max(side * 1.5, self.MIN_SIDE), self.MAX_SIDE)
        scale = target / float(side)
        img = frame if abs(scale - 1.0) < 1e-3 else self.cv2.resize(
            frame, (int(w * scale), int(h * scale)), interpolation=self.cv2.INTER_LINEAR
        )
        rects, weights = self.hog.detectMultiScale(
            img, winStride=(8, 8), padding=(8, 8), scale=1.05
        )
        out: list[Detection] = []
        inv = 1.0 / scale
        for (x, y, bw, bh), weight in zip(rects, weights):
            conf = float(np.ravel(weight)[0]) if np.size(weight) else 0.0
            if conf < 0.3:
                continue  # weakest SVM responses are mostly background texture
            x1, y1 = x * inv, y * inv
            x2, y2 = (x + bw) * inv, (y + bh) * inv
            out.append(Detection(bbox=[float(x1), float(y1), float(x2), float(y2)], confidence=conf))
        return _nms(out, 0.45)


@lru_cache(maxsize=1)
def get_person_detector() -> PersonDetector:
    try:
        det = YoloPersonDetector()
        logger.info(
            "Loaded YOLO person detector model=%s imgsz=%s conf=%s",
            settings.yolo_model_name,
            settings.yolo_imgsz,
            settings.yolo_conf,
        )
        return det
    except Exception as exc:  # noqa: BLE001
        logger.warning("YOLO unavailable (%s). Falling back to OpenCV HOG.", exc)
        return HogPersonDetector()


def detector_status() -> dict[str, Any]:
    det = get_person_detector()
    return {
        "engine": det.info.name,
        "backend": det.info.backend,
        "yolo_model": settings.yolo_model_name,
        "yolo_imgsz": settings.yolo_imgsz,
        "yolo_conf": settings.yolo_conf,
        "yolo_iou": settings.yolo_iou,
        "yolo_tiling": settings.yolo_tiling,
        "yolo_tile_size": settings.yolo_tile_size,
        "fallback_detector": det.info.backend != "ultralytics-yolo",
        "warning": (
            None
            if det.info.backend == "ultralytics-yolo"
            else "YOLO is not installed, so the weak OpenCV HOG detector is counting people. "
            "Counts will miss small, sitting or partly hidden people. "
            "Install it with: pip install -r requirements-ml.txt"
        ),
        "demo_frame_stride": settings.demo_frame_stride,
        "demo_max_frames": settings.demo_max_frames,
    }


def warm_detector() -> dict[str, Any]:
    """Force-load detector into memory (startup warmup)."""
    return detector_status()
