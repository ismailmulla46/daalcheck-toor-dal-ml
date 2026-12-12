"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

EXPECTED_YOLO_CLASSES: List[str] = [
    "Broken Toor Dal",
    "Discoloured Toor Dal",
    "Fungal Infected Toor Dal",
    "Good Toor Dal",
    "Infested Toor Dal",
    "Live Infestation",
]


def _parse_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_optional_int(value: Optional[str]) -> Optional[int]:
    if value is None or not value.strip():
        return None
    return int(value.strip())


def _parse_optional_float(value: Optional[str]) -> Optional[float]:
    if value is None or not value.strip():
        return None
    return float(value.strip())


def _parse_classes(value: Optional[str]) -> List[str]:
    if value is None or not value.strip():
        return []
    raw = value.strip()
    if raw.startswith("["):
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            raise ValueError("CNN_CLASSES JSON must be a list of class names.")
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [item.strip() for item in raw.split(",") if item.strip()]


def _resolve_path(raw: str, base_dir: Path) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else (base_dir / path)


@dataclass
class Settings:
    """Typed runtime settings for backend, database, image processing, and ML models."""

    base_dir: Path = BASE_DIR
    app_host: str = "127.0.0.1"
    app_port: int = 5000
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(BASE_DIR / 'daal.db').as_posix()}"
    uploads_dir: Path = BASE_DIR / "uploads"
    originals_dir: Path = BASE_DIR / "uploads" / "originals"
    annotated_dir: Path = BASE_DIR / "uploads" / "annotated"
    logs_dir: Path = BASE_DIR / "logs"

    max_upload_mb: int = 15
    allowed_extensions: List[str] = field(default_factory=lambda: [".jpg", ".jpeg", ".png"])

    # YOLOv8 configuration
    yolo_model_path: Path = BASE_DIR / "model" / "best.pt"
    yolo_confidence: float = 0.25
    yolo_imgsz: int = 960
    yolo_max_det: int = 1000

    # CNN configuration (must be explicitly configured; never assumed)
    cnn_model_path: Optional[Path] = None
    cnn_framework: Optional[str] = None
    cnn_architecture: Optional[str] = None
    cnn_input_width: Optional[int] = None
    cnn_input_height: Optional[int] = None
    cnn_classes: List[str] = field(default_factory=list)
    cnn_threshold: Optional[float] = None
    cnn_multilabel: bool = False
    cnn_preprocessing: Optional[str] = None
    cnn_color_mode: str = "RGB"

    # Pipeline behavior
    require_both_models: bool = True

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.originals_dir.mkdir(parents=True, exist_ok=True)
        self.annotated_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    """Build a Settings instance from the current environment."""
    base_dir = Path(os.getenv("DAALCHECK_BASE_DIR", str(BASE_DIR))).resolve()
    uploads_dir = _resolve_path(os.getenv("UPLOADS_DIR", "uploads"), base_dir)
    db_path = _resolve_path(os.getenv("SQLITE_DB_PATH", "daal.db"), base_dir)
    default_db_url = f"sqlite:///{db_path.as_posix()}"

    cnn_path_raw = os.getenv("CNN_MODEL_PATH", "").strip()
    cnn_model_path = _resolve_path(cnn_path_raw, base_dir) if cnn_path_raw else None

    settings = Settings(
        base_dir=base_dir,
        app_host=os.getenv("APP_HOST", "127.0.0.1"),
        app_port=int(os.getenv("APP_PORT", "5000")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        database_url=os.getenv("DATABASE_URL", default_db_url),
        uploads_dir=uploads_dir,
        originals_dir=uploads_dir / "originals",
        annotated_dir=uploads_dir / "annotated",
        logs_dir=_resolve_path(os.getenv("LOGS_DIR", "logs"), base_dir),
        max_upload_mb=int(os.getenv("MAX_UPLOAD_MB", "15")),
        yolo_model_path=_resolve_path(os.getenv("YOLO_MODEL_PATH", "model/best.pt"), base_dir),
        yolo_confidence=float(os.getenv("YOLO_CONFIDENCE", "0.25")),
        yolo_imgsz=int(os.getenv("YOLO_IMGSZ", "960")),
        yolo_max_det=int(os.getenv("YOLO_MAX_DET", "1000")),
        cnn_model_path=cnn_model_path,
        cnn_framework=os.getenv("CNN_FRAMEWORK", "").strip().lower() or None,
        cnn_architecture=os.getenv("CNN_ARCHITECTURE", "").strip() or None,
        cnn_input_width=_parse_optional_int(os.getenv("CNN_INPUT_WIDTH")),
        cnn_input_height=_parse_optional_int(os.getenv("CNN_INPUT_HEIGHT")),
        cnn_classes=_parse_classes(os.getenv("CNN_CLASSES")),
        cnn_threshold=_parse_optional_float(os.getenv("CNN_THRESHOLD")),
        cnn_multilabel=_parse_bool(os.getenv("CNN_MULTILABEL"), default=False),
        cnn_preprocessing=os.getenv("CNN_PREPROCESSING", "").strip().lower() or None,
        cnn_color_mode=os.getenv("CNN_COLOR_MODE", "RGB").strip().upper() or "RGB",
        require_both_models=_parse_bool(os.getenv("REQUIRE_BOTH_MODELS"), default=True),
    )
    settings.ensure_directories()
    return settings
