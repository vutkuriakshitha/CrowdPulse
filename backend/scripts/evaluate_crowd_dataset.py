"""Check CrowdPulse's people counts against crowd VIDEO datasets with per-frame ground truth.

Video datasets on Kaggle (download yourself; check each licence on its Kaggle page first):

  CroHD / Head Tracking 21   dense crowds (50-260 people per frame), Full-HD video split into
                             frames img1/000001.jpg + gt/gt.txt (MOT format, one head per row)
  Mall dataset               shopping-mall CCTV, 2000 frames + mall_gt.mat (count per frame)
  Any .mp4/.avi              with an optional MOT-format gt.txt

HAJJv2 and "Abnormal High-density Crowds" have behaviour labels, not head counts: upload those
clips on the Video Upload page to see the alerts; they can't be scored here.

It counts frames with the same engine the platform uses: the DM-Count density-map counter
when PyTorch is installed, otherwise the person detector (YOLO, or HOG fallback), and
prints MAE / RMSE overall and per crowd size, plus a per-frame CSV.

  python scripts/evaluate_crowd_dataset.py --video HT21-03.mp4 --mot-gt HT21-03/gt/gt.txt
  python scripts/evaluate_crowd_dataset.py --frames HT21-03/img1 --mot-gt HT21-03/gt/gt.txt --stride 25
  python scripts/evaluate_crowd_dataset.py --frames mall/frames --mall-gt mall/mall_gt.mat

Turn a frame folder into an .mp4 to upload on the Video Upload page:

  python scripts/evaluate_crowd_dataset.py --frames HT21-03/img1 --make-video HT21-03.mp4 --fps 25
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
def load_mot_counts(path: Path, visible_only: bool = False) -> dict[int, int]:
    """MOT / CroHD gt.txt: frame,id,x,y,w,h,flag,class,visibility -> people per frame.

    Counted: class 1 pedestrian, 2 static person, 4 person on vehicle. Skipped: flag 0 and
    class 3 ("ignore", e.g. statues and faces printed on clothing). Occluded heads (visibility 0)
    are still people in the crowd and are counted unless visible_only=True.
    """
    counts: dict[int, int] = {}
    for line in Path(path).read_text().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 6:
            continue
        if len(parts) >= 7 and parts[6] in ("0", "0.0"):
            continue
        if len(parts) >= 8 and parts[7] not in ("", "-1") and int(float(parts[7])) == 3:
            continue
        if visible_only and len(parts) >= 9 and float(parts[8]) <= 0:
            continue
        f = int(float(parts[0]))
        counts[f] = counts.get(f, 0) + 1
    return counts


def load_mall_counts(path: Path) -> dict[int, int]:
    """Mall dataset mall_gt.mat: 'count' per frame, frame numbers from 1."""
    import scipy.io

    counts = scipy.io.loadmat(str(path))["count"].ravel()
    return {i + 1: int(c) for i, c in enumerate(counts)}


def frame_number(p: Path) -> int | None:
    m = re.findall(r"(\d+)", p.stem)
    return int(m[-1]) if m else None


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
def make_video(frames: list[Path], out: Path, fps: float = 25.0, max_side: int = 1920) -> None:
    first = cv2.imread(str(frames[0]))
    if first is None:
        raise SystemExit(f"Cannot read {frames[0]}")
    h, w = first.shape[:2]
    s = min(1.0, max_side / max(h, w))
    size = (int(w * s) // 2 * 2, int(h * s) // 2 * 2)
    vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    n = 0
    for p in frames:
        img = cv2.imread(str(p))
        if img is None:
            continue
        vw.write(cv2.resize(img, size) if img.shape[1::-1] != size else img)
        n += 1
    vw.release()
    print(f"Wrote {out} ({n} frames at {fps:g} fps = {n / fps:.0f} s). Upload it on the Video Upload page.")


def iter_video(path: Path, stride: int, limit: int):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"Cannot open video {path}")
    idx = 0
    taken = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        idx += 1  # MOT / Mall frame numbers start at 1
        if (idx - 1) % stride:
            continue
        yield idx, f"frame_{idx:06d}", frame
        taken += 1
        if limit and taken >= limit:
            break
    cap.release()


def iter_frames(frames: list[Path], stride: int, limit: int):
    taken = 0
    for i, p in enumerate(frames):
        if i % stride:
            continue
        img = cv2.imread(str(p))
        if img is None:
            continue
        yield frame_number(p) or (i + 1), p.name, img
        taken += 1
        if limit and taken >= limit:
            break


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
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--video", type=Path, help="video file (.mp4/.avi)")
    src.add_argument("--frames", type=Path, help="folder of a video's frames, in order (e.g. CroHD img1/)")
    ap.add_argument("--mot-gt", type=Path, help="MOT-format gt.txt (CroHD / Head Tracking 21)")
    ap.add_argument("--mall-gt", type=Path, help="Mall dataset mall_gt.mat")
    ap.add_argument("--stride", type=int, default=25, help="score every Nth frame (default 25 = 1 per second)")
    ap.add_argument("--limit", type=int, default=0, help="stop after N scored frames (0 = all)")
    ap.add_argument("--mode", choices=["auto", "density", "detect"], default="auto")
    ap.add_argument("--out", type=Path, default=_BACKEND / "data" / "reports" / "crowd_eval.csv")
    ap.add_argument("--make-video", type=Path, help="with --frames: write them into an .mp4 and stop")
    ap.add_argument("--fps", type=float, default=25.0)
    a = ap.parse_args(argv)

    frames: list[Path] = []
    if a.frames:
        frames = sorted(p for p in a.frames.rglob("*") if p.suffix.lower() in IMG_EXT)
        if not frames:
            print(f"No frames found under {a.frames}")
            return 1
        if a.make_video:
            make_video(frames, a.make_video, fps=a.fps)
            return 0

    gt: dict[int, int] | None = None
    if a.mot_gt:
        gt = load_mot_counts(a.mot_gt)
    elif a.mall_gt:
        gt = load_mall_counts(a.mall_gt)

    counter = Counter(a.mode)
    stride = max(1, a.stride)
    source = iter_video(a.video, stride, a.limit) if a.video else iter_frames(frames, stride, a.limit)
    print(f"Counting every {stride}th frame with {counter.name}")

    rows = []
    t0 = time.time()
    for i, (fno, name, img) in enumerate(source, 1):
        pred = counter.count(img)
        rows.append({"frame": fno, "name": name, "ground_truth": gt.get(fno) if gt else None,
                     "predicted": round(pred, 1)})
        if i % 10 == 0:
            print(f"  {i} frames  {time.time() - t0:.0f}s")

    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["frame", "name", "ground_truth", "predicted"])
        w.writeheader()
        w.writerows(rows)

    scored = [r for r in rows if r["ground_truth"] is not None]
    print(f"\nEngine: {counter.name}")
    print(f"Frames counted: {len(rows)}, with ground truth: {len(scored)}  (per-frame CSV: {a.out})")
    if not scored:
        print("No ground truth for these frames; pass --mot-gt or --mall-gt to get accuracy numbers.")
        return 0

    def stats(rs):
        err = np.array([r["predicted"] - r["ground_truth"] for r in rs], float)
        g = np.array([r["ground_truth"] for r in rs], float)
        return (float(np.mean(np.abs(err))), float(math.sqrt(np.mean(err**2))),
                float(np.mean(np.abs(err) / np.maximum(g, 1)) * 100), float(np.mean(err)))

    mae, rmse, rel, bias = stats(scored)
    print(f"\n{'Group':<14}{'frames':>7}{'MAE':>10}{'RMSE':>10}{'error %':>9}{'bias':>10}")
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
