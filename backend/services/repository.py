"""Database CRUD and analytics repository for Toor Dal quality predictions."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from backend.models import CnnClassScore, Prediction, YoloDetection
from backend.schemas import (
    CnnClassScoreOut,
    CnnResultOut,
    DashboardSummaryOut,
    DetectionBoxOut,
    PredictionOut,
    QualityAssessmentOut,
    YoloResultOut,
)


def _image_url(rel_path: Optional[str]) -> Optional[str]:
    if not rel_path:
        return None
    normalized = rel_path.replace("\\", "/").lstrip("/")
    return f"/uploads/{normalized}"


def serialize_prediction(record: Prediction) -> PredictionOut:
    """Convert a SQLAlchemy Prediction ORM instance into the structured API response schema."""
    counts: Dict[str, int] = json.loads(record.yolo_counts_json or "{}")
    predicted_classes: List[str] = json.loads(record.cnn_predicted_classes_json or "[]")
    probabilities: Dict[str, float] = json.loads(record.cnn_probabilities_json or "{}")

    conf_buckets: Dict[str, List[float]] = {}
    det_items: List[DetectionBoxOut] = []
    legacy_boxes: List[Dict[str, object]] = []

    for det in record.detections:
        conf_buckets.setdefault(det.class_name, []).append(det.confidence)
        det_items.append(
            DetectionBoxOut(
                class_id=det.class_id,
                class_name=det.class_name,
                confidence=round(det.confidence, 4),
                bbox=[round(det.x1, 2), round(det.y1, 2), round(det.x2, 2), round(det.y2, 2)],
            )
        )
        legacy_boxes.append(
            {
                "c": det.class_name,
                "conf": round(det.confidence, 4),
                "b": [round(det.x1), round(det.y1), round(det.x2), round(det.y2)],
            }
        )

    class_avg_confidence = {
        cls_name: round(sum(vals) / len(vals), 4) for cls_name, vals in conf_buckets.items()
    }

    score_int = round(record.quality_score) if record.quality_score is not None else None
    good_pct = round(100.0 * record.good_count / record.total_detections, 1) if record.total_detections else None
    defect_pct = round(100.0 - good_pct, 1) if good_pct is not None else None

    cnn_scores = [
        CnnClassScoreOut(
            class_name=item.class_name,
            probability=round(item.probability, 4),
            is_positive=item.is_positive,
        )
        for item in record.cnn_scores
    ]

    orig_url = _image_url(record.original_image_path) or ""
    ann_url = _image_url(record.annotated_image_path)

    return PredictionOut(
        id=record.id,
        prediction_uuid=record.prediction_uuid,
        batch=record.batch_code,
        supplier=record.supplier_name,
        weight=record.sample_weight_g,
        date=record.inspection_date,
        created_at=record.created_at,
        original_filename=record.original_filename,
        image=orig_url,
        annotated_image=ann_url,
        width=record.image_width,
        height=record.image_height,
        score=score_int,
        grade=record.quality_grade,
        total=record.total_detections,
        counts=counts,
        boxes=legacy_boxes,
        assessment=QualityAssessmentOut(
            score=score_int,
            good_percentage=good_pct,
            defect_percentage=defect_pct,
            grade=record.quality_grade,
            basis=record.assessment_basis,
        ),
        yolov8=YoloResultOut(
            model_name=record.yolo_model_name,
            total_detections=record.total_detections,
            good_count=record.good_count,
            defect_count=record.defect_count,
            avg_confidence=round(record.yolo_avg_confidence, 4) if record.yolo_avg_confidence is not None else None,
            counts=counts,
            class_avg_confidence=class_avg_confidence,
            detections=det_items,
            annotated_image_url=ann_url,
        ),
        cnn=CnnResultOut(
            status=record.cnn_status,
            model_name=record.cnn_model_name,
            is_multilabel=record.cnn_is_multilabel,
            threshold=record.cnn_threshold,
            predicted_classes=predicted_classes,
            probabilities=probabilities,
            scores=cnn_scores,
        ),
    )


def create_prediction(
    session: Session,
    *,
    prediction_uuid: str,
    batch_code: str,
    supplier_name: str,
    sample_weight_g: Optional[float],
    inspection_date: date,
    original_filename: str,
    original_image_path: str,
    annotated_image_path: Optional[str],
    image_width: int,
    image_height: int,
    yolo_result: Dict[str, object],
    cnn_result: Dict[str, object],
    quality_score: Optional[float],
    quality_grade: str,
    assessment_basis: str,
) -> Prediction:
    """Persist a dual-model prediction record and all child rows atomically."""
    record = Prediction(
        prediction_uuid=prediction_uuid,
        batch_code=batch_code,
        supplier_name=supplier_name,
        sample_weight_g=sample_weight_g,
        inspection_date=inspection_date,
        original_filename=original_filename,
        original_image_path=original_image_path,
        annotated_image_path=annotated_image_path,
        image_width=image_width,
        image_height=image_height,
        total_detections=int(yolo_result["total_detections"]),
        good_count=int(yolo_result["good_count"]),
        defect_count=int(yolo_result["defect_count"]),
        yolo_avg_confidence=yolo_result.get("avg_confidence"),
        yolo_model_name=str(yolo_result.get("model_name", "best.pt")),
        yolo_counts_json=json.dumps(yolo_result.get("counts", {})),
        quality_score=quality_score,
        quality_grade=quality_grade,
        assessment_basis=assessment_basis,
        cnn_status=str(cnn_result.get("status", "completed")),
        cnn_model_name=cnn_result.get("model_name"),
        cnn_predicted_classes_json=json.dumps(cnn_result.get("predicted_classes", [])),
        cnn_probabilities_json=json.dumps(cnn_result.get("probabilities", {})),
        cnn_threshold=cnn_result.get("threshold"),
        cnn_is_multilabel=bool(cnn_result.get("is_multilabel", False)),
    )

    for det in yolo_result.get("detections", []):
        x1, y1, x2, y2 = det["bbox"]
        record.detections.append(
            YoloDetection(
                class_id=int(det["class_id"]),
                class_name=str(det["class_name"]),
                confidence=float(det["confidence"]),
                x1=float(x1),
                y1=float(y1),
                x2=float(x2),
                y2=float(y2),
            )
        )

    for score_row in cnn_result.get("scores", []):
        record.cnn_scores.append(
            CnnClassScore(
                class_name=str(score_row["class_name"]),
                probability=float(score_row["probability"]),
                is_positive=bool(score_row["is_positive"]),
            )
        )

    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def list_predictions(
    session: Session,
    *,
    search: Optional[str] = None,
    grade: Optional[str] = None,
    supplier: Optional[str] = None,
    days: Optional[int] = None,
    ytd: bool = False,
) -> List[Prediction]:
    """Retrieve stored prediction records ordered newest first with optional filters."""
    query = session.query(Prediction)

    if grade and grade.lower() != "all":
        query = query.filter(Prediction.quality_grade == grade)
    if supplier and supplier not in {"all", "All Suppliers"}:
        query = query.filter(Prediction.supplier_name == supplier)
    if ytd:
        start_of_year = date(date.today().year, 1, 1)
        query = query.filter(Prediction.inspection_date >= start_of_year)
    elif days is not None and days > 0:
        cutoff = date.today() - timedelta(days=days)
        query = query.filter(Prediction.inspection_date >= cutoff)

    rows = query.order_by(desc(Prediction.id)).all()
    if search and search.strip():
        needle = search.strip().lower()
        rows = [
            r
            for r in rows
            if needle in r.batch_code.lower()
            or needle in r.supplier_name.lower()
            or needle in r.original_filename.lower()
        ]
    return rows


def get_prediction_by_id(session: Session, prediction_id: int) -> Optional[Prediction]:
    """Fetch a single prediction record by primary key."""
    return session.query(Prediction).filter(Prediction.id == prediction_id).first()


def delete_prediction(session: Session, prediction_id: int, uploads_dir: Path) -> bool:
    """Delete a prediction record and remove its stored original/annotated files if present."""
    record = get_prediction_by_id(session, prediction_id)
    if record is None:
        return False

    paths_to_remove = [record.original_image_path, record.annotated_image_path]
    session.delete(record)
    session.commit()

    for rel in paths_to_remove:
        if not rel:
            continue
        target = (uploads_dir / rel).resolve()
        if uploads_dir.resolve() in target.parents and target.is_file():
            target.unlink(missing_ok=True)
    return True


def get_dashboard_summary(
    session: Session,
    *,
    supplier: Optional[str] = None,
    days: Optional[int] = None,
    ytd: bool = False,
) -> DashboardSummaryOut:
    """Compute real analytics metrics exclusively from persisted prediction records."""
    rows = list_predictions(session, supplier=supplier, days=days, ytd=ytd)
    total_samples = len(rows)

    scored = [r.quality_score for r in rows if r.quality_score is not None]
    avg_score = round(sum(scored) / len(scored), 1) if scored else None

    premium = sum(1 for r in rows if r.quality_grade == "Premium")
    standard = sum(1 for r in rows if r.quality_grade == "Standard")
    low = sum(1 for r in rows if r.quality_grade == "Low")

    def _pct(part: int, whole: int) -> float:
        return round((100.0 * part / whole), 1) if whole else 0.0

    trend = [
        {
            "id": r.id,
            "batch": r.batch_code,
            "date": r.inspection_date.isoformat(),
            "score": round(r.quality_score, 1) if r.quality_score is not None else 0.0,
            "grade": r.quality_grade,
        }
        for r in reversed(rows[:20])
    ]

    by_supplier: Dict[str, List[Prediction]] = {}
    for r in rows:
        by_supplier.setdefault(r.supplier_name, []).append(r)

    suppliers_table = []
    repeat_alerts = []
    for sup_name, items in by_supplier.items():
        sup_scores = [x.quality_score for x in items if x.quality_score is not None]
        sup_avg = round(sum(sup_scores) / len(sup_scores), 1) if sup_scores else 0.0
        sup_defect = round(100.0 - sup_avg, 1) if sup_scores else 0.0
        low_batches = sum(1 for x in items if x.quality_grade == "Low")
        suppliers_table.append(
            {
                "supplier": sup_name,
                "batches": len(items),
                "avg_score": sup_avg,
                "defect_pct": sup_defect,
                "low_count": low_batches,
            }
        )
        if low_batches >= 2:
            repeat_alerts.append(
                {
                    "supplier": sup_name,
                    "low_batches": low_batches,
                    "total_batches": len(items),
                    "avg_score": sup_avg,
                }
            )

    suppliers_table.sort(key=lambda x: x["avg_score"], reverse=True)

    defect_totals: Dict[str, int] = {}
    total_grains = 0
    for r in rows:
        total_grains += r.total_detections
        counts = json.loads(r.yolo_counts_json or "{}")
        for cls_name, cnt in counts.items():
            if not str(cls_name).strip().lower().startswith("good"):
                defect_totals[cls_name] = defect_totals.get(cls_name, 0) + int(cnt)

    top_defects = [
        {
            "class_name": cls_name,
            "count": cnt,
            "percentage": round((100.0 * cnt / total_grains), 1) if total_grains else 0.0,
        }
        for cls_name, cnt in sorted(defect_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    return DashboardSummaryOut(
        total_samples=total_samples,
        avg_quality_score=avg_score,
        premium_count=premium,
        standard_count=standard,
        low_count=low,
        premium_percentage=_pct(premium, total_samples),
        standard_percentage=_pct(standard, total_samples),
        low_percentage=_pct(low, total_samples),
        trend=trend,
        suppliers=suppliers_table,
        top_defects=top_defects,
        repeat_issue_alerts=repeat_alerts,
    )
