
"""Analytics — hotspot ranking + crowd trends (Day 18)."""

from __future__ import annotations

import time
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.risk.dcrs import DCRSEngine
from app.ai.risk.zone_metrics import build_zone_metrics
from app.infrastructure.persistence.database import get_db
from app.infrastructure.persistence.models import (
    DetectionRunModel,
    HistoricalHotspotModel,
    RiskSnapshotModel,
)
from app.infrastructure.persistence.twin_store import twin_store

router = APIRouter()
_risk = DCRSEngine()


def _band(dcrs: float) -> str:
    return _risk.band(dcrs).value


def _density_only_dcrs(count: int, density: float) -> float:
    """DCRS for one timeline sample using the live engine, from that sample's count and
    density only (per-sample motion is not stored, so motion terms are left out)."""
    m = build_zone_metrics(
        str(uuid4()), timestamp=time.time(), count=count, density=density, mean_speed=None
    )
    risk, _, _ = _risk.evaluate(m)
    return round(risk.dcrs, 2)


def _get_dcrs_value(card) -> float:
    """Safely extract DCRS from a risk card."""
    card = card or {}
    risk = card.get("risk") or {}
    value = risk.get("dcrs")

    if isinstance(value, (int, float)):
        return float(value)

    return 0.0


@router.get("/hotspots")
async def historical_hotspots(db: AsyncSession = Depends(get_db)):
    """Rank monitored zones by live risk, with their real history from saved risk snapshots.

    historical_score = average saved DCRS / 100 for the zone (None until it has history).
    Nothing is assumed per zone.
    """
    hist_rows = await db.execute(
        select(
            RiskSnapshotModel.zone_id,
            func.avg(RiskSnapshotModel.dcrs),
            func.count(RiskSnapshotModel.id),
        ).group_by(RiskSnapshotModel.zone_id)
    )
    history = {str(zid): (float(avg or 0.0), int(n or 0)) for zid, avg, n in hist_rows.all()}

    rows = []
    for z in twin_store.venue.get("zones") or []:
        zid = z["id"]
        m = twin_store.metrics.get(zid)
        if not m:
            continue

        risk_card = twin_store.latest_risks.get(zid) or {}
        risk_data = risk_card.get("risk") or {}
        dcrs = _get_dcrs_value(risk_card)
        band = risk_data.get("band") or _band(dcrs)

        avg, n = history.get(str(zid), (0.0, 0))
        hist = round(avg / 100.0, 4) if n else None
        live_factor = min(1.0, dcrs / 100.0)
        rank_score = round(0.55 * hist + 0.45 * live_factor, 4) if hist is not None else round(live_factor, 4)
        congestion = max(0.0, min(1.0, (m.density / 4.0) * (1.0 - min(m.mean_speed / 1.2, 1.0))))

        rows.append(
            {
                "zone_id": zid,
                "zone_code": z["code"],
                "zone_name": z["name"],
                "historical_score": hist,
                "history_samples": n,
                "rank_score": rank_score,
                "current_density": round(m.density, 3),
                "current_dcrs": round(dcrs, 2),
                "band": band,
                "mean_speed": round(m.mean_speed, 3),
                "opposing_flow": round(m.opposing_flow, 3),
                "exit_pressure": round(m.exit_pressure, 3),
                "congestion_index": round(congestion, 3),
                "forecast_rise": round(m.forecast_surge, 3),
                "recommendation": (
                    "Pre-stage marshals and open secondary exit 15m before peak"
                    if (hist or 0) >= 0.6 or dcrs >= 60 or m.density >= 2.0
                    else "Monitor with standard staffing"
                ),
            }
        )

    rows.sort(key=lambda r: (r["rank_score"], r["current_dcrs"]), reverse=True)
    for i, row in enumerate(rows, start=1):
        row["rank"] = i

    # Persist the ranking for audit.
    try:
        for row_data in rows:
            zid = UUID(str(row_data["zone_id"]))
            existing = await db.execute(
                select(HistoricalHotspotModel)
                .where(
                    HistoricalHotspotModel.zone_id == zid,
                    HistoricalHotspotModel.event_phase == "peak",
                )
                .limit(1)
            )
            row = existing.scalars().first()
            if row:
                row.score = float(row_data["rank_score"])
                row.sample_count = int(row.sample_count or 0) + 1
            else:
                db.add(
                    HistoricalHotspotModel(
                        id=uuid4(),
                        zone_id=zid,
                        event_phase="peak",
                        score=float(row_data["rank_score"]),
                        sample_count=1,
                    )
                )
        await db.commit()
    except Exception:  # noqa: BLE001
        await db.rollback()

    return {"hotspots": rows, "count": len(rows)}


@router.get("/trends")
async def crowd_trends(
    zone: str | None = Query(
        default=None,
        description="Zone code, default = peak/live hot zone",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Density/DCRS trend from the latest detection run, else saved risk snapshots,
    else an empty series (never synthetic data).
    """
    zones = twin_store.venue.get("zones") or []
    code_to_zone = {z["code"]: z for z in zones}

    # Find the zone with the highest valid DCRS.
    peak_code = None

    if twin_store.latest_risks:
        peak = max(
            twin_store.latest_risks.values(),
            key=_get_dcrs_value,
            default=None,
        )

        if peak:
            peak_zone = (peak or {}).get("zone") or {}
            peak_code = peak_zone.get("code")

    zone_code = (zone or peak_code or "B").upper()

    zmeta = code_to_zone.get(zone_code) or (
        zones[0] if zones else None
    )

    area = float((zmeta or {}).get("area_m2") or 100.0)
    zid = (zmeta or {}).get("id")

    # 1. Latest detection run timeline (real processed frames).
    result = await db.execute(
        select(DetectionRunModel)
        .where(DetectionRunModel.status == "completed")
        .order_by(DetectionRunModel.created_at.desc())
        .limit(1)
    )

    run = result.scalar_one_or_none()

    if run and run.timeline:
        points = []
        # Same people-per-m² scale the live twin uses for this zone (count -> density).
        m = twin_store.metrics.get(zid) if zid else None
        per_person = (m.density / m.count) if (m and m.count) else (1.0 / max(6.0, min(area * 0.08, 20.0)))

        for p in run.timeline:
            counts = p.get("zone_counts") or {}
            if zone_code not in counts:
                continue  # this zone was not in view in that run
            count = int(counts.get(zone_code) or 0)
            density = round(count * per_person, 3)
            points.append(
                {
                    "t": round(float(p.get("time_sec") or p.get("frame_index") or 0), 2),
                    "density": density,
                    "dcrs": _density_only_dcrs(count, density),
                    "count": count,
                }
            )

        if points:
            return {
                "source": "detection_run",
                "zone_code": zone_code,
                "run_id": str(run.id),
                "points": points,
                "series": {
                    "density": "people/m² per analysed frame",
                    "dcrs": "risk from that frame's density (motion not included)",
                },
            }

    # 2. Risk snapshots history for the selected zone.
    if zid:
        snaps = await db.execute(
            select(RiskSnapshotModel)
            .where(
                RiskSnapshotModel.zone_id == UUID(str(zid))
            )
            .order_by(RiskSnapshotModel.created_at.asc())
            .limit(40)
        )

        snap_rows = snaps.scalars().all()

        if len(snap_rows) >= 2:
            points = []

            for i, snapshot in enumerate(snap_rows):
                dens = float(
                    (snapshot.metrics or {}).get("density") or 0
                )

                points.append(
                    {
                        "t": i,
                        "density": round(dens, 3),
                        "dcrs": round(float(snapshot.dcrs or 0), 2),
                        "band": snapshot.band,
                    }
                )

            return {
                "source": "risk_snapshots",
                "zone_code": zone_code,
                "points": points,
                "series": {
                    "density": "snapshot density",
                    "dcrs": "persisted DCRS",
                },
            }

    # 3. No measured history: say so instead of drawing a made-up curve.
    return {
        "source": "none",
        "zone_code": zone_code,
        "points": [],
        "series": {},
        "hint": "No trend yet for this zone. Process a CCTV clip that covers it to see a measured trend.",
    }
