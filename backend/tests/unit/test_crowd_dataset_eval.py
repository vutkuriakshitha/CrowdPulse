"""Ground-truth readers for the public crowd datasets used to check counting accuracy."""

import importlib.util
from pathlib import Path

import numpy as np
import scipy.io

_spec = importlib.util.spec_from_file_location(
    "evaluate_crowd_dataset", Path(__file__).resolve().parents[2] / "scripts" / "evaluate_crowd_dataset.py"
)
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)


def test_shanghaitech_mat(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "ground-truth").mkdir()
    img = tmp_path / "images" / "IMG_3.jpg"
    img.write_bytes(b"")
    cell = np.empty((1, 1), dtype=object)
    cell[0, 0] = {"location": np.zeros((42, 2)), "number": np.array([[42.0]])}
    scipy.io.savemat(tmp_path / "ground-truth" / "GT_IMG_3.mat", {"image_info": cell})
    assert ev.ground_truth_for(img, csv_counts=None, mall=None) == 42


def test_ucf_qnrf_mat(tmp_path):
    img = tmp_path / "img_0007.jpg"
    img.write_bytes(b"")
    scipy.io.savemat(tmp_path / "img_0007_ann.mat", {"annPoints": np.zeros((1234, 2))})
    assert ev.ground_truth_for(img, csv_counts=None, mall=None) == 1234


def test_jhu_txt(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "gt").mkdir()
    img = tmp_path / "images" / "0001.jpg"
    img.write_bytes(b"")
    (tmp_path / "gt" / "0001.txt").write_text("1 2 3 4 0 0\n5 6 7 8 0 0\n\n")
    assert ev.ground_truth_for(img, csv_counts=None, mall=None) == 2


def test_csv_and_buckets(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("filename,count\nx/a.jpg,150\n")
    counts = ev.load_csv_counts(p)
    assert ev.ground_truth_for(Path("a.jpg"), csv_counts=counts, mall=None) == 150
    assert ev.bucket(150) == "100-499" and ev.bucket(5000) == "2000+"
