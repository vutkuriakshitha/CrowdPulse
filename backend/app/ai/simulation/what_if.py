"""What-if simulation on the live twin.

Every number here comes from one of three places, and nothing else:

1. Measured from the analysed video: people per zone, density, the density trend over the
   clip (people/m^2 per minute), walking speed, counter-flow, motion.
2. Venue settings an administrator enters (Settings page): zone areas, which exits serve
   which zone, exit widths, which zones are entry zones.
3. What the operator types into the scenario: which exits to close, how many extra people
   arrive and where, whether entries are held, and how far ahead to look.

The projection itself is the documented zone forecaster (damped measured trend + spillover)
and the DCRS risk score. Exit flow capacity uses the UK Green Guide planning figure of
82 people per metre of exit width per minute on a level route. There are no hidden
multipliers (an earlier version scaled density by fixed factors for rain, VIP visits and
closed exits; those had no source and were removed).
"""

from __future__ import annotations

import time
from copy import deepcopy
from uuid import uuid4

from app.ai.decision.cdse import CognitiveDecisionSupportEngine
from app.ai.forecasting.zone_forecaster import ZoneGraphForecaster, ZoneNodeState, state_from_metrics
from app.ai.risk.dcrs import DCRSEngine
from app.ai.risk.zone_metrics import RESTRICTED_DENSITY
from app.ai.xai.attributor import ExplainableRiskAttributor
from app.domain.entities.crowd import SimulationResult, SimulationScenario, ZoneMetrics

# Green Guide (Guide to Safety at Sports Grounds), egress capacity of a level route:
# 82 people per metre width per minute (66 on stairs). Used only when exit widths are set.
LEVEL_FLOW_PER_M_PER_MIN = 82.0
# Share of a zone's crowd an operator could realistically redirect in one tested response.
# This is a stated planning assumption shown in the response title, not a measurement.
REDIRECT_SHARE = 0.25


def _people_area(m: ZoneMetrics, meta: dict) -> float:
    """Area (m^2) that the zone's measured density refers to.

    In person-detection mode density is people in the camera's view divided by the ground
    area that view covers, which can be smaller than the zone's full area. Converting
    between people and density must use that same area, or counts would not match."""
    if m.count > 0 and m.density > 1e-9:
        return m.count / m.density
    return max(float(meta.get("area_m2") or 1.0), 1.0)


def _exit_pressure_at(m: ZoneMetrics, new_density: float) -> float:
    """Same formula as build_zone_metrics: only the density part changes with the forecast."""
    now_part = max(0.0, (m.density - RESTRICTED_DENSITY) / 3.0)
    new_part = max(0.0, (new_density - RESTRICTED_DENSITY) / 3.0)
    return max(0.0, min(2.0, m.exit_pressure - now_part + new_part))


class WhatIfSimulator:
    def __init__(
        self,
        forecaster: ZoneGraphForecaster,
        risk_engine: DCRSEngine | None = None,
        cdse: CognitiveDecisionSupportEngine | None = None,
    ):
        self.forecaster = forecaster
        self.risk_engine = risk_engine or DCRSEngine()
        self.cdse = cdse or CognitiveDecisionSupportEngine()
        self.xai = ExplainableRiskAttributor()

    # ── scenario → forecast states ─────────────────────────────────────────────
    def _states(
        self,
        scenario: SimulationScenario,
        metrics: dict[str, ZoneMetrics],
        zone_meta: dict[str, dict],
        *,
        apply: bool,
    ) -> tuple[dict[str, ZoneNodeState], dict[str, list[str]]]:
        """Forecast states with (apply=True) or without the scenario, and each zone's open exits."""
        closed = set(scenario.close_exits or []) if apply else set()
        extra_code = (scenario.extra_zone or "").strip().upper() if apply else ""
        states: dict[str, ZoneNodeState] = {}
        open_exits: dict[str, list[str]] = {}
        for zid, m in metrics.items():
            meta = zone_meta[zid]
            s = state_from_metrics(zid, m)
            exits = list(meta.get("exits") or [])
            still_open = [e for e in exits if e not in closed]
            open_exits[zid] = still_open
            if exits and len(still_open) < len(exits):
                # People can only leave at the rate the remaining exits allow.
                s.outflow *= len(still_open) / len(exits)
            if apply and scenario.hold_ingress and meta.get("is_ingress"):
                s.inflow = 0.0  # entries held: the measured rise stops
            if (
                apply
                and extra_code
                and meta.get("code") == extra_code
                and scenario.extra_people > 0
                and not (scenario.hold_ingress and meta.get("is_ingress"))
            ):
                area = _people_area(m, meta)
                s.planned_inflow = scenario.extra_people / area / max(scenario.horizon_minutes, 1)
            states[zid] = s
        return states, open_exits

    def _score(
        self,
        metrics: dict[str, ZoneMetrics],
        zone_meta: dict[str, dict],
        states: dict[str, ZoneNodeState],
        horizon: int,
    ) -> dict[str, tuple]:
        """Risk of each zone after ``horizon`` minutes: {zid: (risk, feats, contribs, metrics, density)}."""
        forecasts = self.forecaster.forecast(states, [horizon])
        out = {}
        for zid, m in metrics.items():
            fut = float(forecasts[zid][horizon])
            tmp = deepcopy(m)
            tmp.forecast_surge = self.forecaster.surge_feature(m.density, fut)
            tmp.density = fut
            tmp.exit_pressure = _exit_pressure_at(m, fut)
            risk, feats, contribs = self.risk_engine.evaluate(tmp, horizon_minutes=horizon)
            out[zid] = (risk, feats, contribs, tmp, fut)
        return out

    @staticmethod
    def _clear_minutes(people: float, exits: list[str], widths: dict[str, float]) -> float | None:
        """Minutes for ``people`` to leave through ``exits`` at the Green Guide level-route rate.
        None when any of those exits has no width set (we do not guess a width)."""
        if not exits:
            return None
        if any(not widths.get(e) for e in exits):
            return None
        capacity = LEVEL_FLOW_PER_M_PER_MIN * sum(float(widths[e]) for e in exits)
        return round(people / capacity, 1) if capacity > 0 else None

    # ── tested responses ────────────────────────────────────────────────────────
    def _response_options(
        self,
        scenario: SimulationScenario,
        metrics: dict[str, ZoneMetrics],
        zone_meta: dict[str, dict],
        worst_zid: str,
    ) -> list[dict]:
        code = lambda z: zone_meta[z]["code"]  # noqa: E731
        code_to_id = {meta["code"]: zid for zid, meta in zone_meta.items()}
        near = [code_to_id[c] for c in zone_meta[worst_zid].get("adjacent") or [] if c in code_to_id]
        dst = min(near, key=lambda z: metrics[z].density) if near else None

        responses: list[tuple[str, dict, bool]] = []
        if not scenario.hold_ingress and any(zone_meta[z].get("is_ingress") for z in metrics):
            responses.append(("Hold new entries at the entry zones", {"hold_ingress": True}, False))
        if scenario.close_exits:
            responses.append((f"Keep {', '.join(scenario.close_exits)} open (use a steward-controlled exit instead of closing it)",
                              {"close_exits": []}, False))
        if dst:
            responses.append((
                f"Redirect about 1 in 4 people from Zone {code(worst_zid)} to Zone {code(dst)}",
                {}, True,
            ))
        options = []
        for title, change, redirect in responses:
            sc = scenario.model_copy(update=change)
            states, _ = self._states(sc, metrics, zone_meta, apply=True)
            m2 = {z: deepcopy(v) for z, v in metrics.items()}
            if redirect and dst:
                a_src = _people_area(metrics[worst_zid], zone_meta[worst_zid])
                a_dst = _people_area(metrics[dst], zone_meta[dst])
                moved = REDIRECT_SHARE * m2[worst_zid].density * a_src
                m2[worst_zid].density -= moved / a_src
                m2[dst].density += moved / a_dst
                states[worst_zid].density = m2[worst_zid].density
                states[dst].density = m2[dst].density
            scored = self._score(m2, zone_meta, states, scenario.horizon_minutes)
            zid, (risk, *_rest) = max(scored.items(), key=lambda kv: kv[1][0].dcrs)
            options.append({"title": title, "peak": round(risk.dcrs, 2), "band": risk.band.value, "zone": code(zid)})
        return sorted(options, key=lambda o: o["peak"])

    # ── main entry ──────────────────────────────────────────────────────────────
    def run(
        self,
        *,
        scenario: SimulationScenario,
        base_metrics: dict[str, ZoneMetrics],
        zone_meta: dict[str, dict],
        exit_widths: dict[str, float] | None = None,
    ) -> SimulationResult:
        if not base_metrics or not zone_meta:
            return SimulationResult(
                scenario=scenario, predicted_peak_dcrs=0.0, baseline_peak_dcrs=0.0, dcrs_delta=0.0,
                congested_zones=[], recommended_actions=[],
                narrative="No zone has measured data yet. Analyse a video first.", zone_risks=[],
            )
        widths = {k: float(v) for k, v in (exit_widths or {}).items() if v}
        horizon = scenario.horizon_minutes
        metrics = {k: deepcopy(v) for k, v in base_metrics.items() if k in zone_meta}

        base_states, all_exits = self._states(scenario, metrics, zone_meta, apply=False)
        base = self._score(metrics, zone_meta, base_states, horizon)
        states, open_exits = self._states(scenario, metrics, zone_meta, apply=True)
        scored = self._score(metrics, zone_meta, states, horizon)

        zone_risks: list[dict] = []
        warnings: list[str] = []
        congested: list[str] = []
        actions = []
        for zid, (risk, feats, contribs, m, fut) in scored.items():
            meta = zone_meta[zid]
            code = meta["code"]
            people_now = int(base_metrics[zid].count)
            people_then = max(0, int(round(fut * _people_area(base_metrics[zid], meta))))
            if meta.get("exits") and not open_exits[zid]:
                warnings.append(f"Zone {code} has no open exit in this scenario: people there cannot leave.")
            zone_risks.append({
                "zone_code": code,
                "people_now": people_now,
                "people_predicted": people_then,
                "density_now": round(float(base_metrics[zid].density), 3),
                "forecast_density": round(fut, 3),
                "before": round(base[zid][0].dcrs, 2),
                "dcrs": round(risk.dcrs, 2),
                "band": risk.band.value,
                "exits_effective": open_exits[zid],
                "clear_min_before": self._clear_minutes(people_then, all_exits[zid], widths),
                "clear_min": self._clear_minutes(people_then, open_exits[zid], widths),
            })
            if risk.dcrs >= 60:
                congested.append(code)
                weights = {k: getattr(self.risk_engine.weights, k) for k in feats}
                expl = self.xai.explain(risk_id=risk.id, zone_id=m.zone_id, dcrs=risk.dcrs,
                                        features=feats, contributions=contribs, weights=weights)
                bundle = self.cdse.recommend(
                    alert_id=uuid4(), risk=risk, explanation=expl, zone_code=code,
                    available_exits=open_exits[zid], adjacent_zones=meta.get("adjacent", []),
                    feature_values=feats,
                )
                actions.extend(bundle.actions)

        zone_risks.sort(key=lambda r: r["dcrs"], reverse=True)
        peak = max(r["dcrs"] for r in zone_risks)
        baseline_peak = max(round(b[0].dcrs, 2) for b in base.values())
        delta = round(peak - baseline_peak, 2)

        changes = []
        if scenario.close_exits:
            changes.append(f"closing {', '.join(scenario.close_exits)}")
        if scenario.extra_people > 0 and scenario.extra_zone:
            changes.append(f"{scenario.extra_people} more people arriving in Zone {scenario.extra_zone.upper()}")
        if scenario.hold_ingress:
            changes.append("holding entries at the entry zones")
        what = ", ".join(changes) or "no change"
        parts = [
            f"In {horizon} minutes with {what}: highest zone risk {peak:.0f} "
            f"(without the change {baseline_peak:.0f}, {delta:+.0f})."
        ]
        if congested:
            parts.append(f"High or critical: {', '.join(f'Zone {c}' for c in sorted(set(congested)))}.")
        if not any(zone_meta[z].get("exits") for z in metrics):
            parts.append("No exits are set for this venue, so exit closures and clearance times cannot be tested.")

        # Only real, doable actions: drop placeholders like "no adjacent exit with data".
        uniq, seen = [], set()
        for a in actions:
            p = a.payload or {}
            if ("exit" in p and p.get("exit") is None) or ("to" in p and p.get("to") is None):
                continue
            key = (a.action_type, a.title)
            if key not in seen:
                seen.add(key)
                uniq.append(a)

        options: list[dict] = []
        if delta > 0.5 or peak >= 40:
            worst = next(z for z in metrics if zone_meta[z]["code"] == zone_risks[0]["zone_code"])
            options = self._response_options(scenario, metrics, zone_meta, worst)

        return SimulationResult(
            scenario=scenario,
            options=options,
            warnings=warnings,
            predicted_peak_dcrs=round(peak, 2),
            baseline_peak_dcrs=round(baseline_peak, 2),
            dcrs_delta=delta,
            congested_zones=sorted(set(congested)),
            recommended_actions=uniq[:6],
            narrative=" ".join(parts),
            zone_risks=zone_risks,
            generated_at=time.time(),
        )
