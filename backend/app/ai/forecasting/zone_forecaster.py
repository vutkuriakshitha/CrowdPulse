"""Short-horizon zone density forecaster.

This is a transparent physics-style projection, not a trained TFT or GNN model:

1. Local trend: each zone continues its *measured* density trend (people/m^2 per minute),
   damped by 0.8 per minute. No trend measured means no change is assumed.
2. Spillover: when a zone is over its safe density, part of the excess spills into
   neighbouring zones each minute (mass is conserved: what leaves one zone enters others).
3. Congestion feedback: above ~3.5 p/m^2 outflow is impeded, so density keeps building.
4. Planned arrivals (what-if only): people the operator says will arrive are added evenly
   over the horizon, undamped.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from app.domain.entities.crowd import ZoneMetrics

SPILL_THRESHOLD = 3.5   # p/m^2 above which a zone pushes people into neighbours
TREND_DAMPING = 0.8     # per minute: a short clip's trend fades rather than running forever
FREE_FLOW_DENSITY = 0.5 # p/m^2: rises below this level do not add risk
SPILL_RATE = 0.05       # share of the excess that moves per minute
MAX_DENSITY = 8.0       # physical ceiling for standing crowds


@dataclass
class ZoneNodeState:
    zone_id: str
    density: float
    mean_speed: float
    outflow: float  # p/m^2 per minute leaving the zone (measured or scenario-driven)
    inflow: float   # p/m^2 per minute entering the zone (measured or scenario-driven)
    # p/m^2 per minute from arrivals the operator states in a what-if (e.g. "300 more people
    # in 10 minutes"). Not damped: it is a stated plan, not an extrapolated trend.
    planned_inflow: float = 0.0


def state_from_metrics(zid: str, m: ZoneMetrics) -> ZoneNodeState:
    """Forecast state from measured metrics only: the observed density trend."""
    trend = float(getattr(m, "density_trend", 0.0) or 0.0)
    return ZoneNodeState(
        zone_id=zid,
        density=float(m.density),
        mean_speed=float(m.mean_speed),
        inflow=max(0.0, trend),
        outflow=max(0.0, -trend),
    )


class ZoneGraphForecaster:
    """Projects zone density over multi-minute horizons (see module docstring)."""

    def __init__(self, adjacency: Dict[str, List[str]], alpha: float = SPILL_RATE):
        self.adjacency = adjacency
        self.alpha = alpha

    def forecast(
        self,
        states: Dict[str, ZoneNodeState],
        horizons_min: List[int] | None = None,
    ) -> Dict[str, Dict[int, float]]:
        horizons_min = horizons_min or [5, 10]
        net_flow = {z: s.inflow - s.outflow for z, s in states.items()}
        planned = {z: s.planned_inflow for z, s in states.items()}
        damp = 1.0
        results: Dict[str, Dict[int, float]] = {z: {} for z in states}

        dens = {z: s.density for z, s in states.items()}
        for minute in range(1, max(horizons_min) + 1):
            # damped trend (Gardner & McKenzie): extrapolating a 1-minute clip's slope
            # linearly for 10 minutes overstates it
            damp *= TREND_DAMPING
            nxt = {z: d + damp * net_flow.get(z, 0.0) + planned.get(z, 0.0) for z, d in dens.items()}
            # spillover from over-threshold zones into monitored neighbours
            for z, d in dens.items():
                excess = d - SPILL_THRESHOLD
                neighbours = [n for n in self.adjacency.get(z, []) if n in dens]
                if excess <= 0 or not neighbours:
                    continue
                moved = self.alpha * excess
                nxt[z] -= moved
                for n in neighbours:
                    nxt[n] += moved / len(neighbours)
            # congestion feedback: impeded outflow above the threshold
            for z, d in nxt.items():
                pressure = max(0.0, d - SPILL_THRESHOLD) * 0.02
                nxt[z] = min(MAX_DENSITY, max(0.0, d + pressure))
            dens = nxt
            if minute in horizons_min:
                for z, d in dens.items():
                    results[z][minute] = round(float(d), 3)
        return results

    def surge_feature(self, current: float, forecasted: float) -> float:
        """Predicted rise in density (p/m^2) above the free-walking level over the horizon.
        0 if flat, falling, or still sparse (0.1 -> 0.4 p/m^2 is not a surge)."""
        rise = max(0.0, forecasted - max(current, FREE_FLOW_DENSITY))
        # A rise that still ends in a sparse crowd (e.g. 0.4 -> 1.2 p/m^2) is not a crush surge:
        # weight it by how close the forecast gets to restricted-flow density (2 p/m^2).
        from app.ai.risk.zone_metrics import crowd_gate

        return round(rise * crowd_gate(forecasted), 4)
