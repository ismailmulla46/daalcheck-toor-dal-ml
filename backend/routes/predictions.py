"""REST API endpoints for predictions, history, dashboard analytics, and CSV export."""

from __future__ import annotations

import csv
import io
import json
import logging
from datetime import date
from typing import Generator, List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.schemas import (
    CnnResultOut,
    DashboardSummaryOut,
    PredictionOut,
    YoloResultOut,
)
from backend.services.cnn_service import CNNConfigurationError
from backend.services.image_processor import ImageValidationError, validate_and_load_image
from backend.services.pipeline import NoDetectionsError
from backend.services.repository import (
    delete_prediction,
    get_dashboard_summary,
    get_prediction_by_id,
    list_predictions,
    serialize_prediction,
)
from backend.services.yolo_service import YoloUnavailableError

logger = logging.getLogger("daalcheck.api")

router = APIRouter(prefix="/api", tags=["predictions"])


def get_db(request: Request) -> Generator[Session, None, None]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def _parse_optional_weight(raw: Optional[str]) -> Optional[float]:
    if raw is None or not raw.strip():
        return None
    try:
        val = float(raw.strip())
    except ValueError as exc:
        raise ImageValidationError("Sample weight must be a valid number.") from exc
    if val < 0:
        raise ImageValidationError("Sample weight cannot be negative.")
    return val


def _parse_optional_date(raw: Optional[str]) -> Optional[date]:
    if raw is None or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ImageValidationError("Inspection date must use YYYY-MM-DD format.") from exc


async def _handle_combined_prediction(
    request: Request,
    db: Session,
    image: UploadFile,
    supplier: Optional[str],
    batch: Optional[str],
    weight: Optional[str],
    sample_date: Optional[str],
):
    pipeline = request.app.state.pipeline
    try:
        parsed_weight = _parse_optional_weight(weight)
        parsed_date = _parse_optional_date(sample_date)
        raw_bytes = await image.read()
        result = pipeline.run_combined_prediction(
            db,
            file_bytes=raw_bytes,
            filename=image.filename or "upload.jpg",
            supplier=supplier,
            batch=batch,
            weight=parsed_weight,
            inspection_date=parsed_date,
        )
        return JSONResponse(status_code=201, content=result.model_dump(mode="json"))
    except ImageValidationError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    except NoDetectionsError as exc:
        return JSONResponse(status_code=422, content={"error": str(exc)})
    except (YoloUnavailableError, CNNConfigurationError) as exc:
        return JSONResponse(
            status_code=503,
            content={
                "error": str(exc),
                "yolov8": request.app.state.yolo_service.get_status(),
                "cnn": request.app.state.cnn_service.get_status(),
            },
        )
    except Exception as exc:
        logger.exception("Unexpected error during combined prediction")
        return JSONResponse(status_code=500, content={"error": f"Prediction failed: {exc}"})


@router.post("/predict", response_model=PredictionOut, status_code=201)
async def predict_endpoint(
    request: Request,
    image: UploadFile = File(...),
    supplier: Optional[str] = Form(None),
    batch: Optional[str] = Form(None),
    weight: Optional[str] = Form(None),
    date: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Run independent YOLOv8 detection and CNN classification, combine results, and save to DB."""
    return await _handle_combined_prediction(request, db, image, supplier, batch, weight, date)


@router.post("/analyse", response_model=PredictionOut, status_code=201)
async def analyse_compat_endpoint(
    request: Request,
    image: UploadFile = File(...),
    supplier: Optional[str] = Form(None),
    batch: Optional[str] = Form(None),
    weight: Optional[str] = Form(None),
    date: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Compatibility alias for /api/predict used by existing frontend scripts."""
    return await _handle_combined_prediction(request, db, image, supplier, batch, weight, date)


@router.post("/yolo/predict", response_model=YoloResultOut)
async def yolo_only_endpoint(request: Request, image: UploadFile = File(...)):
    """Execute YOLOv8 object detection independently without CNN or DB persistence."""
    settings = request.app.state.settings
    try:
        raw_bytes = await image.read()
        validated = validate_and_load_image(
            file_bytes=raw_bytes,
            filename=image.filename or "upload.jpg",
            max_bytes=settings.max_upload_bytes,
            allowed_extensions=settings.allowed_extensions,
        )
        result = request.app.state.yolo_service.predict(validated.image)
        return YoloResultOut(**result)
    except ImageValidationError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    except YoloUnavailableError as exc:
        return JSONResponse(status_code=503, content={"error": str(exc)})


@router.post("/cnn/predict", response_model=CnnResultOut)
async def cnn_only_endpoint(request: Request, image: UploadFile = File(...)):
    """Execute the configured CNN classification model independently."""
    settings = request.app.state.settings
    try:
        raw_bytes = await image.read()
        validated = validate_and_load_image(
            file_bytes=raw_bytes,
            filename=image.filename or "upload.jpg",
            max_bytes=settings.max_upload_bytes,
            allowed_extensions=settings.allowed_extensions,
        )
        result = request.app.state.cnn_service.predict(validated.image)
        return CnnResultOut(**result)
    except ImageValidationError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    except CNNConfigurationError as exc:
        return JSONResponse(status_code=503, content={"error": str(exc)})


@router.get("/predictions", response_model=List[PredictionOut])
def get_predictions(
    search: Optional[str] = Query(None),
    grade: Optional[str] = Query(None),
    supplier: Optional[str] = Query(None),
    days: Optional[int] = Query(None, ge=1),
    ytd: bool = Query(False),
    db: Session = Depends(get_db),
) -> List[PredictionOut]:
    """List prediction history records ordered newest first."""
    rows = list_predictions(db, search=search, grade=grade, supplier=supplier, days=days, ytd=ytd)
    return [serialize_prediction(r) for r in rows]


@router.get("/batches", response_model=List[PredictionOut])
def get_batches_compat(
    search: Optional[str] = Query(None),
    grade: Optional[str] = Query(None),
    supplier: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> List[PredictionOut]:
    """Compatibility alias for /api/predictions."""
    rows = list_predictions(db, search=search, grade=grade, supplier=supplier)
    return [serialize_prediction(r) for r in rows]


@router.get("/predictions/{prediction_id}", response_model=PredictionOut)
def get_prediction_detail(prediction_id: int, db: Session = Depends(get_db)):
    """Retrieve a single prediction record by ID."""
    record = get_prediction_by_id(db, prediction_id)
    if record is None:
        return JSONResponse(status_code=404, content={"error": f"Prediction {prediction_id} not found."})
    return serialize_prediction(record)


@router.delete("/predictions/{prediction_id}")
def delete_prediction_record(prediction_id: int, request: Request, db: Session = Depends(get_db)):
    """Delete a prediction record and remove associated uploaded/annotated images."""
    deleted = delete_prediction(db, prediction_id, request.app.state.settings.uploads_dir)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": f"Prediction {prediction_id} not found."})
    return {"deleted": True, "id": prediction_id}


@router.get("/dashboard", response_model=DashboardSummaryOut)
def dashboard_analytics(
    supplier: Optional[str] = Query(None),
    days: Optional[int] = Query(None, ge=1),
    ytd: bool = Query(False),
    db: Session = Depends(get_db),
) -> DashboardSummaryOut:
    """Return real analytics calculated exclusively from database prediction records."""
    return get_dashboard_summary(db, supplier=supplier, days=days, ytd=ytd)


def _csv_safe(value: object) -> object:
    text = str(value) if value is not None else ""
    if text[:1] in {"=", "+", "-", "@"}:
        return "'" + text
    return text


@router.get("/export")
def export_csv(db: Session = Depends(get_db)) -> Response:
    """Export all prediction history records as CSV."""
    rows = list_predictions(db)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "id",
            "date",
            "batch",
            "supplier",
            "weight_g",
            "grade",
            "score",
            "total_grains",
            "good_grains",
            "defect_grains",
            "yolo_avg_confidence",
            "cnn_status",
            "cnn_predicted_classes",
            "original_filename",
            "created_at",
        ]
    )
    for r in rows:
        cnn_classes = ", ".join(json.loads(r.cnn_predicted_classes_json or "[]"))
        writer.writerow(
            [
                _csv_safe(v)
                for v in [
                    r.id,
                    r.inspection_date.isoformat(),
                    r.batch_code,
                    r.supplier_name,
                    r.sample_weight_g if r.sample_weight_g is not None else "",
                    r.quality_grade,
                    round(r.quality_score) if r.quality_score is not None else "",
                    r.total_detections,
                    r.good_count,
                    r.defect_count,
                    round(r.yolo_avg_confidence, 4) if r.yolo_avg_confidence is not None else "",
                    r.cnn_status,
                    cnn_classes,
                    r.original_filename,
                    r.created_at.isoformat(),
                ]
            ]
        )

    return Response(
        content=out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=history.csv"},
    )
