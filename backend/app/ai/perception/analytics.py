"""Crowd analytics derived from tracked trajectories."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np


@dataclass
class TrackSample:
    track_id: int
    zone_code: str | None
    x: float
    y: float
    time_sec: float
    confidence: float
    # person box height in px; used to convert px -> metres (an adult is ~1.7 m tall)
    height_px: float = 0.0


PERSON_HEIGHT_M = 1.7
RUNNING_SPEED_MPS = 2.5   # faster than a brisk walk: people are running
MAX_SAMPLE_GAP_SEC = 1.0  # longer gaps: the ID match is a guess, so no speed from it


def px_per_meter(a: "TrackSample", b: "TrackSample", fallback: float) -> float:
    hs = [h for h in (a.height_px, b.height_px) if h and h > 8]
    return (float(np.mean(hs)) / PERSON_HEIGHT_M) if hs else fallback


def running_share(speeds: list[float]) -> float:
    """Share of motion samples at running pace (a panic / crush-escape signal)."""
    if len(speeds) < 2:
        return 0.0
    return float(np.mean(np.asarray(speeds) > RUNNING_SPEED_MPS))


MOVING_MPS = 0.3          # slower than this counts as standing
GROUP_RADIUS_M = 1.5      # walking together: within arm's reach of each other
CONFLICT_RADIUS_M = 3.0   # counter-flow: close enough to have to step around each other


def local_motion_interactions(
    moves: list[tuple[str, float, float, float, float, float]],
) -> tuple[dict[str, list[int]], dict[str, list[int]]]:
    """For people seen at the same moment: (zone, x, y, vx, vy, px_per_m), velocity in m/s.

    Returns per zone, for each moving person, 1/0 flags for
      * cohesion: a neighbour within 1.5 m moving the same way (< 30 deg) at a similar speed
      * counter-flow: a neighbour within 3 m moving the opposite way (> 120 deg apart)
    """
    cohesive: dict[str, list[int]] = defaultdict(list)
    conflict: dict[str, list[int]] = defaultdict(list)
    for i, (zc, x, y, vx, vy, ppm) in enumerate(moves):
        sp = float(np.hypot(vx, vy))
        if sp < MOVING_MPS:
            continue
        together = opposed = False
        for j, (zc2, x2, y2, vx2, vy2, ppm2) in enumerate(moves):
            if i == j:
                continue
            sp2 = float(np.hypot(vx2, vy2))
            if sp2 < MOVING_MPS:
                continue
            dist_m = float(np.hypot(x2 - x, y2 - y)) / max((ppm + ppm2) / 2.0, 1e-6)
            cos = (vx * vx2 + vy * vy2) / (sp * sp2)
            if dist_m <= GROUP_RADIUS_M and cos >= 0.87 and 0.6 <= sp2 / sp <= 1.67:
                together = True
            if dist_m <= CONFLICT_RADIUS_M and cos <= -0.5:
                opposed = True
        cohesive[zc].append(int(together))
        conflict[zc].append(int(opposed))
    return cohesive, conflict


def compute_zone_analytics(
    samples: list[TrackSample],
    *,
    zone_areas: dict[str, float],
    latest_counts: dict[str, int],
    pixels_per_meter: float = 25.0,
) -> dict[str, dict]:
    """Compute per-zone density, speed, opposing flow, congestion proxies."""
    by_track: dict[int, list[TrackSample]] = defaultdict(list)
    for s in samples:
        by_track[s.track_id].append(s)

    # per-zone accumulators
    speeds: dict[str, list[float]] = defaultdict(list)
    headings: dict[str, list[float]] = defaultdict(list)
    confs: dict[str, list[float]] = defaultdict(list)
    dwell: dict[str, list[float]] = defaultdict(list)
    # people moving at each sampled moment, for neighbour-based cohesion / counter-flow
    moments: dict[float, list[tuple[str, float, float, float, float, float]]] = defaultdict(list)

    for tid, seq in by_track.items():
        seq = sorted(seq, key=lambda s: s.time_sec)
        if len(seq) < 2:
            if seq and seq[0].zone_code:
                confs[seq[0].zone_code].append(seq[0].confidence)
            continue

        # segment-wise metrics
        zone_time: dict[str, float] = defaultdict(float)
        for a, b in zip(seq, seq[1:]):
            dt = max(b.time_sec - a.time_sec, 1e-3)
            if dt > MAX_SAMPLE_GAP_SEC:
                continue
            dist_px = float(np.hypot(b.x - a.x, b.y - a.y))
            speed_mps = (dist_px / px_per_meter(a, b, pixels_per_meter)) / dt
            heading = float(np.arctan2(b.y - a.y, b.x - a.x))
            zc = b.zone_code or a.zone_code
            if not zc:
                continue
            speeds[zc].append(max(0.0, min(speed_mps, 3.5)))
            headings[zc].append(heading)
            ppm = px_per_meter(a, b, pixels_per_meter)
            moments[round(b.time_sec, 3)].append(
                (zc, b.x, b.y, (b.x - a.x) / ppm / dt, (b.y - a.y) / ppm / dt, ppm)
            )
            confs[zc].append(b.confidence)
            zone_time[zc] += dt
        for zc, t in zone_time.items():
            dwell[zc].append(t)

    cohesive: dict[str, list[int]] = defaultdict(list)
    conflict: dict[str, list[int]] = defaultdict(list)
    for moves in moments.values():
        c1, c2 = local_motion_interactions(moves)
        for zc, flags in c1.items():
            cohesive[zc].extend(flags)
        for zc, flags in c2.items():
            conflict[zc].extend(flags)

    out: dict[str, dict] = {}
    for code, area in zone_areas.items():
        count = int(latest_counts.get(code, 0))
        density = count / max(area, 1e-6)
        sp = speeds.get(code, [])
        hd = headings.get(code, [])
        mean_speed = float(np.mean(sp)) if sp else 0.0
        # opposing flow: fraction of heading pairs that disagree > 90 deg
        # counter-flow: share of moving people with someone close by walking the opposite way.
        # (The old value, 1 - mean resultant length of all headings, was high for any plaza
        # where people simply walk in different directions far apart.)
        cf = conflict.get(code, [])
        opposing = float(np.mean(cf)) if cf else 0.0
        # congestion: high density + low speed
        congestion = float(np.clip((density / 4.0) * (1.0 - min(mean_speed / 1.2, 1.0)), 0.0, 1.0))
        # abnormal motion: share of people moving at running pace
        abnormal = running_share(sp)
        # group cohesion: share of moving people walking with a close neighbour at matching
        # speed and direction (families, fan groups). Replaces track duration / 5 s.
        ch = cohesive.get(code, [])
        cohesion = float(np.mean(ch)) if ch else 0.0
        # exit pressure proxy: density * opposing
        exit_pressure = float(np.clip(density / 3.0 + opposing * 0.5, 0.0, 2.0))

        out[code] = {
            "count": count,
            "density": round(density, 4),
            "mean_speed": round(mean_speed, 3),
            "opposing_flow": round(opposing, 3),
            "congestion_index": round(congestion, 3),
            "abnormal_motion": round(abnormal, 3),
            "group_cohesion": round(cohesion, 3),
            "exit_pressure": round(exit_pressure, 3),
            "avg_confidence": round(float(np.mean(confs[code])), 3) if confs.get(code) else 0.0,
            "speed_samples": len(sp),
            "moving_people_samples": len(ch),
        }
    return out
