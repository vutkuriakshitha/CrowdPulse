"""Per-frame people counts must not jump when the detector misses or hallucinates once."""

from pathlib import Path

import cv2
import numpy as np

from app.ai.perception.detector import Detection, EngineInfo, PersonDetector, _nms, tile_windows, tiled_detect
from app.ai.perception.video_processor import process_video_file, smooth_counts


class ScriptedDetector(PersonDetector):
    """4 people walking slowly; person #2 is missed on some frames, a ghost appears once."""

    def __init__(self, backend="ultralytics-yolo"):
        self.i = 0
        self._backend = backend

    @property
    def info(self):
        return EngineInfo(name="scripted", backend=self._backend)

    def detect(self, frame):
        i = self.i
        self.i += 1
        out = []
        for p in range(4):
            if p == 2 and i in (5, 6, 12, 20):
                continue  # occluded / missed
            x = 40 + p * 120 + i * 2
            out.append(Detection(bbox=[x, 100, x + 40, 200], confidence=0.8))
        if i == 15:
            out.append(Detection(bbox=[500, 20, 540, 120], confidence=0.5))  # one-frame ghost
            out.append(Detection(bbox=[560, 20, 600, 120], confidence=0.5))
        return out


def _clip(tmp: Path, n=30, fps=10) -> Path:
    p = tmp / "clip.mp4"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 360))
    for _ in range(n):
        w.write(np.full((360, 640, 3), 128, np.uint8))
    w.release()
    return p


def test_smooth_counts_removes_single_sample_spikes():
    assert smooth_counts([1, 2, 3, 6, 3, 3]) == [2, 2, 3, 3, 3, 3]
    assert smooth_counts([4, 4, 3, 4, 4]) == [4, 4, 4, 4, 4]


def test_counts_stay_stable_through_misses_and_ghosts(tmp_path):
    res = process_video_file(
        _clip(tmp_path), detector=ScriptedDetector(), max_frames=30, static_filter=False, count_mode="detect"
    )
    counts = [tp.count for tp in res.timeline]
    assert len(counts) == 30
    # after the first frame everyone is counted, and nobody vanishes or doubles
    assert all(c == 4 for c in counts[1:]), counts
    assert res.max_count == 4
    assert res.warnings == []


def test_hog_fallback_is_reported(tmp_path):
    res = process_video_file(
        _clip(tmp_path), detector=ScriptedDetector(backend="opencv"), max_frames=10, static_filter=False
    )
    assert any("HOG" in w for w in res.warnings)


def test_tiles_cover_frame_and_merge_duplicates():
    wins = tile_windows(1920, 1080, 640, 0.25)
    assert wins[0][:2] == (0, 0)
    assert max(x2 for *_, x2, _ in wins) == 1920 and max(y2 for *_, y2 in wins) == 1080

    # the same person seen in the full frame and in two overlapping tiles -> one detection
    def fake(img):
        h, w = img.shape[:2]
        if (w, h) == (1920, 1080):
            return [Detection([600, 300, 650, 420], 0.6)]
        return [Detection([10, 10, 30, 60], 0.4)]  # a small far person in every tile

    frame = np.zeros((1080, 1920, 3), np.uint8)
    merged = tiled_detect(frame, fake, tile=640, overlap=0.25, iou_thr=0.45)
    assert len(merged) >= 2  # full-frame person kept + small people found only by tiles
    assert len(_nms(merged + merged, 0.45)) == len(merged)


def test_count_mode_decision_for_unseen_videos():
    from app.ai.perception.video_processor import count_confidence, decide_count_mode

    assert decide_count_mode(400, 60, 150)[0] is True      # packed crowd
    assert decide_count_mode(80, 30, 150)[0] is True       # detector misses occluded people
    assert decide_count_mode(80, 72, 150)[0] is False      # detector agrees: keep boxes + tracking
    assert decide_count_mode(8, 2, 150)[0] is False        # near-empty scene
    assert count_confidence(False, 20, 19, "ultralytics-yolo").startswith("high")
    assert count_confidence(False, None, None, "opencv").startswith("low")
    assert count_confidence(True, 500, 40, "ultralytics-yolo").startswith("medium")
