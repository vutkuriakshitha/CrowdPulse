"""Venue/zone/camera repository — DB-backed access layer."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.persistence.models import CameraModel, VenueModel, ZoneModel


def venue_to_dict(venue: VenueModel, *, include_cameras: bool = True) -> dict:
    zones = sorted(venue.zones, key=lambda z: z.code)
    payload = {
        "id": str(venue.id),
        "name": venue.name,
        "timezone": venue.timezone,
        "location": (venue.boundary or {}).get("location", ""),
        "exit_widths": (venue.boundary or {}).get("exit_widths", {}),
        "boundary": venue.boundary or {},
        "created_at": venue.created_at.isoformat() if venue.created_at else None,
        "zones": [
            {
                "id": str(z.id),
                "code": z.code,
                "name": z.name,
                "polygon": z.polygon or [],
                "area_m2": z.area_m2,
                "capacity": z.capacity,
                "exits": z.exits or [],
                "adjacent": z.adjacent or [],
                "is_ingress": z.is_ingress,
            }
            for z in zones
        ],
    }
    if include_cameras:
        cams = sorted(venue.cameras, key=lambda c: c.code)
        payload["cameras"] = [
            {
                "id": str(c.id),
                "code": c.code,
                "stream_url": c.stream_url,
                "fps": c.fps,
                "edge_node_id": c.edge_node_id,
                "is_active": c.is_active,
                "homography": c.homography or [],
            }
            for c in cams
        ]
    return payload


class VenueRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_venues(self) -> list[dict]:
        result = await self.session.execute(
            select(VenueModel).options(
                selectinload(VenueModel.zones),
                selectinload(VenueModel.cameras),
            )
        )
        venues = result.scalars().unique().all()
        return [venue_to_dict(v) for v in venues]

    async def get_venue(self, venue_id: UUID) -> dict | None:
        result = await self.session.execute(
            select(VenueModel)
            .options(selectinload(VenueModel.zones), selectinload(VenueModel.cameras))
            .where(VenueModel.id == venue_id)
        )
        venue = result.scalar_one_or_none()
        return venue_to_dict(venue) if venue else None

    async def list_zones(self, venue_id: UUID) -> list[dict]:
        venue = await self.get_venue(venue_id)
        return venue["zones"] if venue else []

    async def list_cameras(self, venue_id: UUID) -> list[dict]:
        result = await self.session.execute(
            select(CameraModel).where(CameraModel.venue_id == venue_id).order_by(CameraModel.code)
        )
        cams = result.scalars().all()
        return [
            {
                "id": str(c.id),
                "code": c.code,
                "stream_url": c.stream_url,
                "fps": c.fps,
                "edge_node_id": c.edge_node_id,
                "is_active": c.is_active,
                "homography": c.homography or [],
            }
            for c in cams
        ]

    async def get_zone(self, zone_id: UUID) -> dict | None:
        result = await self.session.execute(select(ZoneModel).where(ZoneModel.id == zone_id))
        z = result.scalar_one_or_none()
        if not z:
            return None
        return {
            "id": str(z.id),
            "venue_id": str(z.venue_id),
            "code": z.code,
            "name": z.name,
            "polygon": z.polygon or [],
            "area_m2": z.area_m2,
            "capacity": z.capacity,
            "exits": z.exits or [],
            "adjacent": z.adjacent or [],
            "is_ingress": z.is_ingress,
        }


def alert_explanation_payload(alert: dict) -> dict:
    """What we store in AlertModel.explanation: ERA explanation + actions + rationale."""
    expl = alert.get("explanation")
    base = {"narrative": expl} if isinstance(expl, str) else dict(expl or {})
    return {
        **base,
        "zone_code": alert.get("zone_code"),
        "actions": alert.get("actions"),
        "rationale": alert.get("rationale"),
    }


async def upsert_alerts(session, alerts: list[dict]) -> int:
    """Insert or update live twin alerts in the database (caller commits).

    Every alert the twin raises is stored, whichever path produced it (single video,
    batch upload, live polling), so the decision log survives a restart.
    """
    from uuid import UUID

    from app.infrastructure.persistence.models import AlertModel

    n = 0
    for alert in alerts:
        try:
            aid = UUID(str(alert["id"]))
            zid = UUID(str(alert["zone_id"]))
        except (KeyError, ValueError):
            continue
        row = await session.get(AlertModel, aid)
        payload = alert_explanation_payload(alert)
        status = "open" if alert.get("queue_status", "open") == "open" else str(alert.get("queue_status"))
        if row is None:
            session.add(
                AlertModel(
                    id=aid,
                    zone_id=zid,
                    severity=alert.get("severity") or "warning",
                    status=status,
                    dcrs=float(alert.get("dcrs") or 0.0),
                    band=str(alert.get("band") or ""),
                    explanation=payload,
                )
            )
        else:
            row.dcrs = float(alert.get("dcrs") or row.dcrs)
            row.band = str(alert.get("band") or row.band)
            row.severity = alert.get("severity") or row.severity
            row.explanation = payload
        n += 1
    return n
