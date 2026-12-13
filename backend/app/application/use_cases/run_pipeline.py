"""Day 12 — one-click end-to-end CrowdPulse pipeline."""

from __future__ import annotations

import logging
import shutil
import time
import uuid
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.use_cases.process_video import ProcessVideoUseCase
from app.core.config import settings
from app.infrastructure.persistence.models import VideoAssetModel
from app.infrastructure.persistence.seed import VENUE_ID
from app.infrastructure.persistence.twin_store import twin_store
from app.infrastructure.storage.video_storage import LocalVideoStorage

logger = logging.getLogger(__name__)

BUNDLED_SAMPLES_DIR = Path(__file__).resolve().parents[3] / "sample_videos"

# Venue test clips that are NOT stored in the repo. They are free Pexels videos
# (Pexels Licence, pexels.com/license); the backend downloads the exact file from Pexels
# the first time its button is clicked and keeps it in data/uploads/samples/.
# Offline: download the same URL by hand and put it in backend/sample_videos/ under this name.
# (filename -> (download URL, expected size in bytes, Pexels page))
REMOTE_SAMPLES: dict[str, tuple[str, int, str]] = {
    "test_mall_pexels14393753_720p.mp4": (
        "https://videos.pexels.com/video-files/14393753/14393753-hd_1280_720_30fps.mp4",
        11804539,
        "https://www.pexels.com/video/shopping-mall-escalator-in-mall-14393753/",
    ),
    "test_temple_pexels39477760_1080p.mp4": (
        "https://videos.pexels.com/video-files/39477760/16818429_1920_1080_25fps.mp4",
        22407928,
        "https://www.pexels.com/video/bustling-scene-at-jing-an-temple-shanghai-39477760/",
    ),
    "test_kumbh_pexels33998875_1080p.mp4": (
        "https://videos.pexels.com/video-files/33998875/14422586_1920_1080_25fps.mp4",
        29049331,
        "https://www.pexels.com/video/crowd-crossing-pontoon-bridge-at-kumbh-mela-33998875/",
    ),
}


def download_remote_sample(filename: str, dest: Path, *, timeout: int = 120) -> None:
    """Fetch a REMOTE_SAMPLES clip to dest (via a .part file, size checked)."""
    import urllib.request

    url, expected, page = REMOTE_SAMPLES[filename]
    part = dest.with_name(dest.name + ".part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CrowdPulse sample fetch"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(part, "wb") as fh:
            shutil.copyfileobj(resp, fh, length=1 << 20)
        got = part.stat().st_size
        if got != expected:
            raise OSError(f"got {got} bytes, expected {expected}")
        part.replace(dest)
    except Exception as exc:  # network down, Pexels changed the file, ...
        part.unlink(missing_ok=True)
        raise FileNotFoundError(
            f"Could not download sample '{filename}' from Pexels ({exc}). "
            f"Download it by hand from {page} (or {url}) and save it as "
            f"backend/sample_videos/{filename}."
        ) from exc


class PipelineRunRequest(BaseModel):
    video_id: UUID | None = None
    sample_filename: str | None = Field(
        default="synthetic_crowd.mp4",
        description="Used when video_id is omitted; file under data/uploads/samples/",
    )
    use_latest_upload: bool = False
    frame_stride: int = Field(default_factory=lambda: settings.demo_frame_stride, ge=1, le=60)
    max_frames: int = Field(default_factory=lambda: settings.demo_max_frames, ge=5, le=400)
    include_twin: bool = True
    visible_area_m2: float | None = Field(
        default=None, gt=0, le=200000,
        description="Ground area (m2) visible to the camera; used for density in dense-crowd mode",
    )


class RunPipelineUseCase:
    """Orchestrate: resolve video → detect/track/analytics → DCRS → ERA → GB → twin."""

    STAGES = (
        "resolve_video",
        "detect_track_analytics",
        "dcrs_era_recommend",
        "twin_snapshot",
    )

    def __init__(self, session: AsyncSession):
        self.session = session
        self.storage = LocalVideoStorage()

    async def _latest_video(self) -> VideoAssetModel | None:
        result = await self.session.execute(
            select(VideoAssetModel).order_by(VideoAssetModel.created_at.desc()).limit(1)
        )
        return result.scalar_one_or_none()

    async def _ensure_sample_video(self, filename: str) -> VideoAssetModel:
        samples_dir = Path(self.storage.root) / "samples"
        samples_dir.mkdir(parents=True, exist_ok=True)
        src = samples_dir / Path(filename).name

        if not src.exists():
            # Clips shipped in the repo (backend/sample_videos/) so the sample buttons work
            # on a fresh clone; data/ is git-ignored.
            bundled = BUNDLED_SAMPLES_DIR / src.name
            if bundled.exists():
                shutil.copy2(bundled, src)
            elif src.name in REMOTE_SAMPLES:
                import asyncio

                logger.info("Downloading sample %s from Pexels (first use)", src.name)
                await asyncio.to_thread(download_remote_sample, src.name, src)
        if not src.exists():
            available = sorted(p.name for p in BUNDLED_SAMPLES_DIR.glob("*.mp4"))
            raise FileNotFoundError(
                f"Sample clip '{src.name}' is not installed. Bundled clips: {', '.join(available) or 'none'}. "
                f"Or copy a clip into {samples_dir}."
            )

        # Reuse existing registered sample with same original name if present
        existing = await self.session.execute(
            select(VideoAssetModel)
            .where(VideoAssetModel.original_filename == src.name)
            .order_by(VideoAssetModel.created_at.desc())
            .limit(1)
        )
        row = existing.scalar_one_or_none()
        if row and Path(row.storage_path).exists():
            return row

        asset_id = uuid.uuid4()
        dest_name = f"{asset_id.hex}{src.suffix.lower()}"
        dest = Path(self.storage.root) / dest_name
        shutil.copy2(src, dest)
        row = VideoAssetModel(
            id=asset_id,
            venue_id=VENUE_ID,
            original_filename=src.name,
            stored_filename=dest_name,
            content_type="video/mp4",
            size_bytes=dest.stat().st_size,
            storage_path=str(dest.resolve()),
            source="sample",
            status="uploaded",
            notes="Auto-registered by pipeline/run",
        )
        self.session.add(row)
        await self.session.commit()
        await self.session.refresh(row)
        return row

    async def _resolve_video(self, req: PipelineRunRequest) -> VideoAssetModel:
        if req.video_id is not None:
            row = await self.session.get(VideoAssetModel, req.video_id)
            if not row:
                raise FileNotFoundError(f"Video not found: {req.video_id}")
            return row

        if req.use_latest_upload:
            row = await self._latest_video()
            if row:
                return row

        sample = req.sample_filename or "synthetic_crowd.mp4"
        return await self._ensure_sample_video(sample)

    async def execute(self, req: PipelineRunRequest) -> dict:
        started = time.perf_counter()
        stages: list[dict] = []
        logger.info(
            "pipeline.run start stride=%s max_frames=%s use_latest=%s",
            req.frame_stride,
            req.max_frames,
            req.use_latest_upload,
        )

        try:
            t0 = time.perf_counter()
            video = await self._resolve_video(req)
            stages.append(
                {
                    "name": "resolve_video",
                    "ok": True,
                    "ms": round((time.perf_counter() - t0) * 1000, 1),
                    "video_id": str(video.id),
                    "filename": video.original_filename,
                }
            )
            logger.info("pipeline.stage=resolve_video file=%s id=%s", video.original_filename, video.id)

            t1 = time.perf_counter()
            process = await ProcessVideoUseCase(self.session).execute(
                video.id,
                frame_stride=req.frame_stride,
                max_frames=req.max_frames,
                visible_area_m2=req.visible_area_m2,
            )
            stages.append(
                {
                    "name": "detect_track_analytics",
                    "ok": True,
                    "ms": round((time.perf_counter() - t1) * 1000, 1),
                    "engine": process.get("engine"),
                    "backend": process.get("backend"),
                    "tracker": process.get("tracker"),
                    "max_count": (process.get("summary") or {}).get("max_count"),
                    "unique_tracks": (process.get("summary") or {}).get("unique_tracks"),
                    "empty_detections": process.get("empty_detections"),
                }
            )
            stages.append(
                {
                    "name": "dcrs_era_recommend",
                    "ok": True,
                    "ms": 0.0,
                    "peak_dcrs": process.get("peak_dcrs"),
                    "peak_zone": process.get("peak_zone"),
                    "peak_band": process.get("peak_band"),
                    "alerts": len(process.get("alerts") or []),
                    "zones_scored": len(process.get("risk_by_zone") or {}),
                }
            )

            twin = None
            if req.include_twin:
                t2 = time.perf_counter()
                zone_cards = list(twin_store.latest_risks.values())
                zone_cards.sort(key=lambda c: c["risk"]["dcrs"], reverse=True)
                twin = {
                    "venue": twin_store.venue,
                    "zones": zone_cards,
                    "alerts": list(twin_store.alerts[:20]),
                    "generated_at": time.time(),
                    "peak_dcrs": process.get("peak_dcrs"),
                    "peak_zone": process.get("peak_zone"),
                    "peak_band": process.get("peak_band"),
                }
                stages.append(
                    {
                        "name": "twin_snapshot",
                        "ok": True,
                        "ms": round((time.perf_counter() - t2) * 1000, 1),
                        "zones": len(zone_cards),
                        "alerts": len(twin["alerts"]),
                    }
                )

            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.info(
                "pipeline.run done elapsed_ms=%s peak=%s:%s empty=%s",
                elapsed_ms,
                process.get("peak_zone"),
                process.get("peak_band"),
                process.get("empty_detections"),
            )
            return {
                "ok": True,
                "pipeline": "crowdpulse.level_a",
                "stages": stages,
                "elapsed_ms": elapsed_ms,
                "video": process.get("video"),
                "run_id": process.get("run_id"),
                "engine": process.get("engine"),
                "backend": process.get("backend"),
                "tracker": process.get("tracker"),
                "summary": process.get("summary"),
                "zone_summary": process.get("zone_summary"),
                "zone_analytics": process.get("zone_analytics"),
                "risk_by_zone": process.get("risk_by_zone"),
                "peak_dcrs": process.get("peak_dcrs"),
                "peak_zone": process.get("peak_zone"),
                "peak_band": process.get("peak_band"),
                "alerts": process.get("alerts") or [],
                "timeline": process.get("timeline"),
                "twin": twin,
                "empty_detections": process.get("empty_detections"),
                "warning": process.get("warning"),
                "count_confidence": process.get("count_confidence"),
                "count_mode_reason": process.get("count_mode_reason"),
                "analysis_note": process.get("analysis_note"),
                "annotated_url": process.get("annotated_url"),
                "preview_url": process.get("preview_url"),
                "flow": [
                    "video",
                    "detect",
                    "track",
                    "zone_analytics",
                    "dcrs",
                    "era_explain",
                    "gb_recommend",
                    "twin",
                ],
            }
        except Exception:
            logger.exception("pipeline.run failed after stages=%s", [s.get("name") for s in stages])
            raise
