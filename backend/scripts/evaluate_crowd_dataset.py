"""Check CrowdPulse's people counts against a public crowd dataset with ground truth.

Works with the Kaggle copies of the common dense-crowd datasets (download them yourself;
check each dataset's licence on its Kaggle page first):

  ShanghaiTech  images/IMG_1.jpg + ground-truth/GT_IMG_1.mat   (Part A = dense, Part B = street)
  UCF-QNRF      img_0001.jpg + img_0001_ann.mat                  (very dense, up to ~12k people)
  JHU-Crowd++   images/0001.jpg + gt/0001.txt                     (one head per line)
  Mall          frames/seq_000001.jpg + mall_gt.mat               (shopping mall CCTV, 2000 frames)
  CSV           any folder of images + a CSV with columns: filename,count

It counts every image with the same engine the platform uses: the DM-Count density-map
counter when PyTorch is installed, otherwise the person detector (YOLO, or HOG fallback).
It prints MAE / RMSE overall and per crowd size, and writes a per-image CSV.

  python scripts/evaluate_crowd_dataset.py --images path/to/part_A/test_data/images --limit 50
  python scripts/evaluate_crowd_dataset.py --images frames --mall-gt mall_gt.mat
  python scripts/evaluate_crowd_dataset.py --images imgs --csv counts.csv

Turn the same images into a video you can upload on the Video Upload page:

  python scripts/evaluate_crowd_dataset.py --images path/to/images --make-video pilgrims.mp4
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
import time
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp"}


# ----------------------------------------------------------------------------- ground truth
def _mat_points(path: Path) -> int | None:
    import scipy.io

    m = scipy.io.loadmat(str(path))
    if "image_info" in m:  # ShanghaiTech
        pts = m["image_info"][0, 0][0, 0][0]
        return int(len(pts))
    if "annPoints" in m:  # UCF-QNRF
        return int(len(m["annPoints"]))
    return None


def ground_truth_for(img: Path, *, csv_counts: dict[str, int] | None, mall: dict[str, int] | None) -> int | None:
    if csv_counts is not None:
        return csv_counts.get(img.name)
    if mall is not None:
        return mall.get(img.name)
    stem = img.stem
    candidates = [
        img.parent.parent / "ground-truth" / f"GT_{stem}.mat",  # ShanghaiTech
        img.parent.parent / "ground_truth" / f"GT_{stem}.mat",
        img.with_name(f"{stem}_ann.mat"),                         # UCF-QNRF
        img.parent.parent / "gt" / f"{stem}.txt",                # JHU-Crowd++
        img.parent / f"{stem}.txt",
    ]
    for c in candidates:
        if not c.exists():
            continue
        if c.suffix == ".mat":
            n = _mat_points(c)
            if n is not None:
                return n
        else:
            return sum(1 for line in c.read_text().splitlines() if line.strip())
    return None


def load_csv_counts(path: Path) -> dict[str, int]:
    with open(path, newline="") as f:
        return {Path(r["filename"]).name: int(float(r["count"])) for r in csv.DictReader(f)}


def load_mall_counts(path: Path, frames: list[Path]) -> dict[str, int]:
    import scipy.io

    counts = scipy.io.loadmat(str(path))["count"].ravel()
    out = {}
    for f in frames:
        m = re.search(r"(\d+)", f.stem)
        if m and 1 <= int(m.group(1)) <= len(counts):
            out[f.name] = int(counts[int(m.group(1)) - 1])
    return out


# ----------------------------------------------------------------------------- counting
class Counter:
    """Same choice the platform makes: density map if available, else detector boxes."""

    def __init__(self, mode: str):
        self.density = None
        self.detector = None
        if mode in ("auto", "density"):
            try:
                from app.ai.perception.density_counter import get_density_counter

                self.density = get_density_counter()
            except Exception as exc:  # noqa: BLE001
                if mode == "density":
                    raise SystemExit(f"Density counter unavailable: {exc}. Install requirements-ml.txt") from exc
                print(f"[info] density counter unavailable ({exc}); using the person detector")
        if self.density is None:
            from app.ai.perception.detector import get_person_detector

            self.detector = get_person_detector()

    @property
    def name(self) -> str:
        if self.density is not None:
            return f"density-map ({self.density.label})"
        return f"detector ({self.detector.info.backend}/{self.detector.info.name})"

    def count(self, img: np.ndarray) -> float:
        if self.density is not None:
            n, _ = self.density.estimate(img)
            return float(n)
        return float(len(self.detector.detect(img)))


# ----------------------------------------------------------------------------- video
def make_video(images: list[Path], out: Path, size=(1280, 720), seconds_per_image: float = 2.0, fps: int = 10) -> None:
    w, h = size
    vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for p in images:
        img = cv2.imread(str(p))
        if img is None:
            continue
        s = min(w / img.shape[1], h / img.shape[0])
        r = cv2.resize(img, (int(img.shape[1] * s), int(img.shape[0] * s)))
        canvas = np.full((h, w, 3), 245, np.uint8)  # light letterbox
        y0, x0 = (h - r.shape[0]) // 2, (w - r.shape[1]) // 2
        canvas[y0 : y0 + r.shape[0], x0 : x0 + r.shape[1]] = r
        for _ in range(max(1, int(seconds_per_image * fps))):
            vw.write(canvas)
    vw.release()
    print(f"Wrote {out} ({len(images)} images, {seconds_per_image}s each). Upload it on the Video Upload page.")


def bucket(n: int) -> str:
    if n < 100:
        return "<100 people"
    if n < 500:
        return "100-499"
    if n < 2000:
        return "500-1999"
    return "2000+"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", required=True, type=Path, help="folder of dataset images (searched recursively)")
    ap.add_argument("--csv", type=Path, help="ground truth CSV with columns filename,count")
    ap.add_argument("--mall-gt", type=Path, help="Mall dataset mall_gt.mat")
    ap.add_argument("--limit", type=int, default=0, help="only the first N images (0 = all)")
    ap.add_argument("--mode", choices=["auto", "density", "detect"], default="auto")
    ap.add_argument("--out", type=Path, default=_BACKEND / "data" / "reports" / "crowd_eval.csv")
    ap.add_argument("--make-video", type=Path, help="write the images into an .mp4 instead of evaluating")
    ap.add_argument("--seconds-per-image", type=float, default=2.0)
    a = ap.parse_args(argv)

    images = sorted(p for p in a.images.rglob("*") if p.suffix.lower() in IMG_EXT)
    if a.limit:
        images = images[: a.limit]
    if not images:
        print(f"No images found under {a.images}")
        return 1

    if a.make_video:
        make_video(images, a.make_video, seconds_per_image=a.seconds_per_image)
        return 0

    csv_counts = load_csv_counts(a.csv) if a.csv else None
    mall = load_mall_counts(a.mall_gt, images) if a.mall_gt else None
    counter = Counter(a.mode)
    print(f"Counting {len(images)} images with {counter.name}")

    rows = []
    t0 = time.time()
    for i, p in enumerate(images, 1):
        gt = ground_truth_for(p, csv_counts=csv_counts, mall=mall)
        img = cv2.imread(str(p))
        if img is None:
            continue
        pred = counter.count(img)
        rows.append({"image": p.name, "ground_truth": gt, "predicted": round(pred, 1)})
        if i % 10 == 0:
            print(f"  {i}/{len(images)}  {time.time() - t0:.0f}s")

    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["image", "ground_truth", "predicted"])
        w.writeheader()
        w.writerows(rows)

    scored = [r for r in rows if r["ground_truth"] is not None]
    print(f"\nEngine: {counter.name}")
    print(f"Images counted: {len(rows)}, with ground truth: {len(scored)}  (per-image CSV: {a.out})")
    if not scored:
        print("No ground truth found next to these images; pass --csv or --mall-gt.")
        return 0

    def stats(rs):
        err = np.array([r["predicted"] - r["ground_truth"] for r in rs], float)
        gt = np.array([r["ground_truth"] for r in rs], float)
        mae = float(np.mean(np.abs(err)))
        rmse = float(math.sqrt(np.mean(err**2)))
        rel = float(np.mean(np.abs(err) / np.maximum(gt, 1)) * 100)
        bias = float(np.mean(err))
        return mae, rmse, rel, bias

    mae, rmse, rel, bias = stats(scored)
    print(f"\n{'Group':<14}{'images':>7}{'MAE':>10}{'RMSE':>10}{'error %':>9}{'bias':>10}")
    print(f"{'All':<14}{len(scored):>7}{mae:>10.1f}{rmse:>10.1f}{rel:>8.0f}%{bias:>+10.1f}")
    for b in ("<100 people", "100-499", "500-1999", "2000+"):
        rs = [r for r in scored if bucket(r["ground_truth"]) == b]
        if rs:
            m, r_, e, bi = stats(rs)
            print(f"{b:<14}{len(rs):>7}{m:>10.1f}{r_:>10.1f}{e:>8.0f}%{bi:>+10.1f}")
    if counter.density is None and bias < 0:
        print("\nNegative bias = undercounting. Box detectors miss most people in packed crowds;"
              " install requirements-ml.txt so the density-map counter is used.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
