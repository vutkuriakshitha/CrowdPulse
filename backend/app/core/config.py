from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_DATA_DIR.mkdir(parents=True, exist_ok=True)
_DEFAULT_SQLITE = f"sqlite+aiosqlite:///{(_DATA_DIR / 'crowdpulse.db').as_posix()}"
_UPLOAD_DIR = _DATA_DIR / "uploads"
_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


DEFAULT_SECRET_KEY = "change-me-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "CrowdPulse"
    environment: str = "development"
    debug: bool = False
    secret_key: str = DEFAULT_SECRET_KEY
    # Control-room JWT auth (Telangana police / stadium ops). Set false only for local script bypass.
    auth_required: bool = True
    access_token_expire_minutes: int = 480  # 8-hour control-room shift

    database_url: str = _DEFAULT_SQLITE
    redis_url: str = "redis://localhost:6379/0"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "crowdpulse"

    video_upload_dir: str = str(_UPLOAD_DIR.resolve())
    max_upload_bytes: int = 500 * 1024 * 1024

    cors_origins: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    detection_stream_key: str = "cp:detections"
    metrics_channel: str = "cp:metrics"
    alerts_channel: str = "cp:alerts"

    risk_orange_threshold: float = 60.0
    risk_red_threshold: float = 80.0
    forecast_horizons_min: List[int] = [5, 10]

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1"

    # Detection quality (balanced for laptop CPU — prefer recall over speed)
    demo_frame_stride: int = 4
    demo_max_frames: int = 90
    yolo_model_name: str = "yolov8n.pt"
    yolo_imgsz: int = 640
    yolo_imgsz_auto: bool = True        # use the frame's own size (640..yolo_imgsz_max)
    yolo_imgsz_max: int = 960
    yolo_conf: float = 0.22
    yolo_iou: float = 0.45
    # Tiled detection for wide / dense crowd shots: auto | on | off
    yolo_tiling: str = "auto"
    yolo_tile_size: int = 640
    yolo_tile_overlap: float = 0.25
    # Drop fixed person-shaped objects (poles/signs) that are 'detected' in the same spot all clip long
    static_filter_enabled: bool = True
    # Dense-crowd counting (density map) -- used when person detection cannot resolve individuals
    count_mode: str = "auto"            # auto | detect | density
    density_weights: str = "auto"       # auto (SHA; QNRF for extreme crowds) | QNRF | SHA | SHB
    # DM-Count input size. 768 px measured best on the crowded-square clip (MAE 3.3 vs 3.9 at
    # 1280) and is ~2.8x faster; packed crowds (QNRF weights) keep 1280 for their tiny heads.
    density_max_side: int = 768
    density_max_side_extreme: int = 1280
    density_time_budget_s: float = 12.0  # CPU seconds spent on density maps per clip
    density_switch_count: int = 150     # auto: switch to density mode above this estimated count
    static_filter_max_conf: float = 0.65
    warm_models_on_startup: bool = True
    # Wording and timing of recommended actions: religious_gathering (temple / mosque /
    # festival, default) or stadium
    venue_profile: str = "religious_gathering"
    # Demo control-room accounts (tsp.operator / tsp.admin / stadium.ops). Their passwords
    # can be overridden with DEMO_OPERATOR_PASSWORD / DEMO_ADMIN_PASSWORD / DEMO_STADIUM_PASSWORD.
    seed_demo_users: bool = True
    demo_operator_password: str = "Operator@TS2026"
    demo_admin_password: str = "Admin@TS2026"
    demo_stadium_password: str = "Stadium@TS2026"
    # Login brute-force protection: failed attempts per username+IP within the window
    login_max_failures: int = 5
    login_window_sec: int = 300

    @property
    def is_dev(self) -> bool:
        return self.environment.strip().lower() in DEV_ENVIRONMENTS


DEV_ENVIRONMENTS = {"development", "dev", "local", "test"}


def check_runtime_security(s: "Settings") -> list[str]:
    """Refuse unsafe settings outside development; return warnings for development."""
    problems: list[str] = []
    if s.secret_key == DEFAULT_SECRET_KEY or len(s.secret_key) < 32:
        problems.append("SECRET_KEY is the default or shorter than 32 characters")
    if not s.auth_required:
        problems.append("AUTH_REQUIRED is false (every request is treated as admin)")
    if s.seed_demo_users and s.demo_admin_password == "Admin@TS2026":
        problems.append("demo accounts are enabled with their published passwords")
    if problems and not s.is_dev:
        raise RuntimeError(
            f"Refusing to start with ENVIRONMENT={s.environment!r}: " + "; ".join(problems)
            + ". Set a random SECRET_KEY (e.g. python -c \"import secrets;print(secrets.token_urlsafe(48))\"),"
            " AUTH_REQUIRED=true, and SEED_DEMO_USERS=false or new DEMO_*_PASSWORD values."
        )
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
