"""Pre-presentation check: run the 3 demo datasets and print an accuracy table.

Put the downloaded datasets under one folder (any sub-folder names work):

  demo_data/
    crohd/HT21-01/img1/*.jpg  + HT21-01/gt/gt.txt     (CroHD / Head Tracking 21, train set)
    crohd/HT21-02/...                                  (stadium entrance at night)
    crohd/HT21-03/...                                  (dense pedestrian crossing)
    mall/frames/*.jpg + mall/mall_gt.mat               (Mall dataset)
    hajj/*.mp4 or *.avi                                (HAJJv2 clips, no head counts)

  python scripts/demo_check.py --root demo_data

Clips with ground truth get MAE and a PASS / CHECK verdict (PASS = average error within
--max-error percent of the true count). Videos without ground truth are run through the
full upload pipeline so you can see they process cleanly, how many people were counted,
and any warnings. A Markdown summary is written to data/reports/demo_check.md.
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import sys
import time
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

import numpy as np  # noqa: E402

_spec = importlib.util.spec_from_file_location("evaluate_crowd_dataset", Path(__file__).with_name("evaluate_crowd_dataset.py"))
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)

VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}


def find_clips(root: Path):
    """Yield (kind, name, frames_or_video, gt_counts)."""
    for gt in sorted(root.rglob("gt/gt.txt")):
        seq = gt.parent.parent
        img = seq / "img1"
        frames = sorted(p for p in img.glob("*") if p.suffix.lower() in ev.IMG_EXT) if img.exists() else []
        if frames:
            yield "crohd", seq.name, frames, ev.load_mot_counts(gt)
    for mat in sorted(root.rglob("mall_gt.mat")):
        frames = sorted(p for p in mat.parent.rglob("*") if p.suffix.lower() in ev.IMG_EXT)
        if frames:
            yield "mall", "Mall", frames, ev.load_mall_counts(mat)
    for v in sorted(p for p in root.rglob("*") if p.suffix.lower() in VIDEO_EXT):
        yield "video", v.name, v, None


def pick_engine(counter, frames) -> tuple[str, str]:
    """Same per-clip choice the upload pipeline makes (density map vs person detection)."""
    if counter.density is None:
        return "detect", "density counter not installed"
    from app.ai.perception.detector import get_person_detector
    from app.ai.perception.video_processor import decide_count_mode
    from app.core.config import settings

    probe = [frames[int(len(frames) * f)] for f in (0.25, 0.5, 0.75)]
    import cv2

    imgs = [cv2.imread(str(p)) for p in probe]
    dens = float(np.median([counter.density.estimate(i)[0] for i in imgs]))
    det = float(np.median([len(get_person_detector().detect(i)) for i in imgs]))
    use, reason = decide_count_mode(dens, det, settings.density_switch_count)
    return ("density" if use else "detect"), reason


def score_frames(counter, frames, gt, stride: int, limit: int) -> dict:
    from app.ai.perception.detector import get_person_detector

    engine, reason = pick_engine(counter, frames)
    detector = get_person_detector()
    rows = []
    t0 = time.time()
    for fno, _, img in ev.iter_frames(frames, stride, limit):
        if fno in gt:
            n = counter.density.estimate(img)[0] if engine == "density" else len(detector.detect(img))
            rows.append((gt[fno], float(n)))
    secs = time.time() - t0
    if not rows:
        return {"frames": 0}
    g = np.array([r[0] for r in rows], float)
    p = np.array([r[1] for r in rows], float)
    err = p - g
    return {
        "frames": len(rows),
        "true_avg": float(g.mean()),
        "pred_avg": float(p.mean()),
        "mae": float(np.abs(err).mean()),
        "rmse": float(math.sqrt((err**2).mean())),
        "error_pct": float(np.abs(err).mean() / max(g.mean(), 1) * 100),
        "bias": float(err.mean()),
        "sec_per_frame": secs / len(rows),
        "engine": engine,
        "reason": reason,
    }


def run_video(path: Path) -> dict:
    from app.ai.perception.video_processor import process_video_file
    from app.infrastructure.persistence.seed import DEMO_ZONES

    t0 = time.time()
    r = process_video_file(path, max_frames=90, venue_zones=[{**z, "id": str(z["id"])} for z in DEMO_ZONES])
    return {
        "engine": f"{r.backend}/{r.engine}",
        "frames": r.frames_processed,
        "peak": r.max_count,
        "avg": r.avg_count,
        "warnings": r.warnings,
        "secs": time.time() - t0,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--stride", type=int, default=25, help="score every Nth frame (25 = once per second)")
    ap.add_argument("--limit", type=int, default=40, help="max scored frames per clip (0 = all)")
    ap.add_argument("--max-error", type=float, default=15.0, help="PASS if average error <= this %% of the true count")
    ap.add_argument("--mode", choices=["auto", "density", "detect"], default="auto")
    a = ap.parse_args(argv)

    counter = ev.Counter(a.mode)
    print(f"Counters available: {counter.name}; each clip uses the same density/detection choice as an upload\n")
    lines = ["# CrowdPulse demo check", "", f"Counters available: {counter.name}", "",
             "| Clip | Engine | Frames | True avg | Counted avg | MAE | Error | Verdict |",
             "|---|---|---|---|---|---|---|---|"]
    vids = []
    any_found = False
    for kind, name, src, gt in find_clips(a.root):
        any_found = True
        if kind == "video":
            print(f"[video] {name} ...", flush=True)
            v = run_video(src)
            vids.append((name, v))
            print(f"   peak {v['peak']}, avg {v['avg']:.1f} people, {v['frames']} frames, {v['secs']:.0f}s")
            for w in v["warnings"]:
                print(f"   ! {w}")
            continue
        print(f"[{kind}] {name} ...", flush=True)
        s = score_frames(counter, src, gt, a.stride if kind == "crohd" else max(1, a.stride // 5), a.limit)
        if not s["frames"]:
            print("   no frames matched the ground truth")
            continue
        verdict = "PASS" if s["error_pct"] <= a.max_error else "CHECK"
        print(f"   true avg {s['true_avg']:.1f}, counted {s['pred_avg']:.1f}, MAE {s['mae']:.1f} "
              f"({s['error_pct']:.1f}%), bias {s['bias']:+.1f}, {s['sec_per_frame']:.2f}s/frame -> {verdict}")
        print(f"   engine: {s['engine']} ({s['reason']})")
        lines.append(f"| {name} | {s['engine']} | {s['frames']} | {s['true_avg']:.1f} | {s['pred_avg']:.1f} | {s['mae']:.1f} | "
                     f"{s['error_pct']:.1f}% | {verdict} |")
    if not any_found:
        print(f"Nothing found under {a.root}. See the folder layout at the top of this script.")
        return 1
    if vids:
        lines += ["", "| Video (no ground truth) | Frames | Peak | Average | Warnings |", "|---|---|---|---|---|"]
        for name, v in vids:
            lines.append(f"| {name} | {v['frames']} | {v['peak']} | {v['avg']:.1f} | {len(v['warnings'])} |")
    out = _BACKEND / "data" / "reports" / "demo_check.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSummary written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
