"""System health and model readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request
from sqlalchemy import text

from backend.schemas import HealthOut, ModelStatusOut

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthOut)
def health_check(request: Request) -> HealthOut:
    """Verify database connectivity and inspect YOLOv8 + CNN model readiness."""
    db_ok = False
    session = request.app.state.session_factory()
    try:
        session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    finally:
        session.close()

    yolo_status = request.app.state.yolo_service.get_status()
    cnn_status = request.app.state.cnn_service.get_status()

    overall = "ok" if (db_ok and yolo_status["ready"] and cnn_status["ready"]) else "degraded"
    return HealthOut(
        status=overall,
        database_connected=db_ok,
        yolov8=ModelStatusOut(**yolo_status),
        cnn=ModelStatusOut(**cnn_status),
    )
