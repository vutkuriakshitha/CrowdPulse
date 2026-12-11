"""Build ZoneMetrics for the risk engine from measured video analytics only.

Every value here comes from the detector/tracker output. Nothing is invented:
* no people in view  -> no motion signals at all (an empty zone cannot be "slowing down")
* no speed samples   -> speed is treated as unknown, which means "no slow-down signal"
* no event schedule / hotspot history -> those priors stay 0
* forecast_surge starts at 0 and is filled in by the forecaster from the measured trend
"""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

import numpy as np

from app.domain.entities.crowd import ZoneMetrics

BASELINE_SPEED_MPS = 1.2

# Fruin level-of-service: below ~0.5 p/m^2 people walk freely; around 2 p/m^2 movement
# becomes restricted. Motion-based danger signals only matter once a crowd is present.
FREE_FLOW_DENSITY = 0.5
RESTRICTED_DENSITY = 2.0


def crowd_gate(density: float) -> float:
    """0 for a sparse zone, rising linearly to 1 at restricted-flow density."""
    span = RESTRICTED_DENSITY - FREE_FLOW_DENSITY
    return float(np.clip((float(density) - FREE_FLOW_DENSITY) / span, 0.0, 1.0))


def density_trend_per_min(
    counts: Sequence[float],
    times_sec: Sequence[float],
    area_m2: float,
) -> float:
    """Least-squares slope of density over the clip, in people/m^2 per minute.

    Returns 0.0 when there is not enough evidence (fewer than 4 samples or < 5 s of video).
    """
    if len(counts) < 4 or len(counts) != len(times_sec):
        return 0.0
    t = np.asarray(times_sec, dtype=float)
    c = np.asarray(counts, dtype=float)
    span = float(t.max() - t.min())
    if span < 5.0:
        return 0.0
    slope_per_sec, intercept = (float(v) for v in np.polyfit(t, c, 1))
    # Count noise (people walking in and out of a small zone) produces a slope on any short
    # clip. Ignore slopes that are not clearly different from zero (|slope| < 2 standard errors),
    # and trust a clip shorter than a minute only in proportion to its length.
    resid = c - (slope_per_sec * t + intercept)
    dof = len(c) - 2
    sxx = float(((t - t.mean()) ** 2).sum())
    if dof > 0 and sxx > 0:
        se = float(np.sqrt((resid ** 2).sum() / dof / sxx))
        if abs(slope_per_sec) < 2.0 * se:
            return 0.0
    evidence = min(1.0, span / 60.0)
    return round(float(slope_per_sec) * evidence * 60.0 / max(float(area_m2), 1.0), 4)


def build_zone_metrics(
    zone_id: str | UUID,
    *,
    timestamp: float,
    count: int,
    density: float,
    mean_speed: float | None,
    speed_samples: int = 0,
    opposing_flow: float = 0.0,
    abnormal_motion: float = 0.0,
    group_cohesion: float = 0.0,
    congestion_index: float = 0.0,
    density_trend: float = 0.0,
) -> ZoneMetrics:
    count = max(int(count), 0)
    density = max(float(density), 0.0)

    if count == 0:
        # Empty zone: measured, but nothing moving and nothing to escalate.
        return ZoneMetrics(
            zone_id=UUID(str(zone_id)),
            timestamp=timestamp,
            count=0,
            density=0.0,
            mean_speed=BASELINE_SPEED_MPS,
            opposing_flow=0.0,
            group_cohesion=0.0,
            abnormal_motion=0.0,
            exit_pressure=0.0,
            density_trend=round(float(density_trend), 4),
        )

    # Unknown speed must not read as "stopped". Only use speed when it was measured.
    if mean_speed is None or speed_samples <= 0:
        speed = BASELINE_SPEED_MPS
    else:
        speed = float(mean_speed)

    gate = crowd_gate(density)
    opposing = float(np.clip(opposing_flow, 0.0, 1.0))
    # Exit pressure builds once flow is restricted, plus flow conflict inside a real crowd.
    exit_pressure = (
        max(0.0, (density - RESTRICTED_DENSITY) / 3.0)
        + opposing * 0.5 * gate
        + float(np.clip(congestion_index, 0.0, 1.0)) * 0.4 * gate
    )

    return ZoneMetrics(
        zone_id=UUID(str(zone_id)),
        timestamp=timestamp,
        count=count,
        density=round(density, 4),
        mean_speed=round(speed, 3),
        opposing_flow=round(opposing, 3),
        group_cohesion=float(np.clip(group_cohesion, 0.0, 1.0)),
        abnormal_motion=float(np.clip(abnormal_motion, 0.0, 1.0)),
        exit_pressure=round(float(np.clip(exit_pressure, 0.0, 2.0)), 3),
        weather_factor=0.0,
        time_prior=0.0,
        historical_hotspot=0.0,
        emergency_flag=0.0,
        forecast_surge=0.0,
        density_trend=round(float(density_trend), 4),
    )
