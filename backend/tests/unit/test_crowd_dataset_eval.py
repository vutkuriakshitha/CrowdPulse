"""Ground-truth readers for the crowd VIDEO datasets used to check counting accuracy."""

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import scipy.io

_spec = importlib.util.spec_from_file_location(
    "evaluate_crowd_dataset", Path(__file__).resolve().parents[2] / "scripts" / "evaluate_crowd_dataset.py"
)
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)


def test_mot_gt_counts_heads_per_frame_and_skips_ignored(tmp_path):
    p = tmp_path / "gt.txt"
    p.write_text(
        "1,1,10,10,5,5,1,1,1\n"   # visible pedestrian
        "1,2,20,20,5,5,1,1,0\n"   # occluded pedestrian: still a person
        "1,3,30,30,5,5,0,1,1\n"   # flag 0: not considered
        "1,4,40,40,5,5,1,3,1\n"   # class 3 ignore (statue / print)
        "2,1,11,10,5,5,1,2,1\n"   # static person
    )
    assert ev.load_mot_counts(p) == {1: 2, 2: 1}
    assert ev.load_mot_counts(p, visible_only=True) == {1: 1, 2: 1}


def test_mall_gt(tmp_path):
    p = tmp_path / "mall_gt.mat"
    scipy.io.savemat(p, {"count": np.array([[29], [30], [31]])})
    assert ev.load_mall_counts(p) == {1: 29, 2: 30, 3: 31}
    assert ev.frame_number(Path("seq_000002.jpg")) == 2
    assert ev.frame_number(Path("000117.jpg")) == 117


def test_frames_to_video_and_back(tmp_path):
    d = tmp_path / "img1"
    d.mkdir()
    for i in range(1, 6):
        cv2.imwrite(str(d / f"{i:06d}.jpg"), np.full((90, 160, 3), 40 * i, np.uint8))
    out = tmp_path / "seq.mp4"
    ev.make_video(sorted(d.glob("*.jpg")), out, fps=5)
    got = [fno for fno, _, _ in ev.iter_video(out, stride=2, limit=0)]
    assert got == [1, 3, 5]
    assert ev.bucket(150) == "100-499" and ev.bucket(5000) == "2000+"
