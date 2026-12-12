"""Database ORM, CRUD, cascade deletion, and dashboard aggregation tests."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from backend.database import create_db_engine, create_session_factory, init_database
from backend.services.repository import (
    create_prediction,
    delete_prediction,
    get_dashboard_summary,
    get_prediction_by_id,
    list_predictions,
)


def test_crud_cascade_and_dashboard_calculations(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'db.sqlite').as_posix()}")
    init_database(engine)
    SessionLocal = create_session_factory(engine)

    uploads_dir = tmp_path / "uploads"
    (uploads_dir / "originals").mkdir(parents=True)
    (uploads_dir / "annotated").mkdir(parents=True)
    (uploads_dir / "originals" / "u1.jpg").write_bytes(b"img1")
    (uploads_dir / "annotated" / "u1.jpg").write_bytes(b"ann1")

    with SessionLocal() as db:
        rec1 = create_prediction(
            db,
            prediction_uuid="u1",
            batch_code="TD-100",
            supplier_name="Kaveri Mills",
            sample_weight_g=500.0,
            inspection_date=date.today(),
            original_filename="batch1.jpg",
            original_image_path="originals/u1.jpg",
            annotated_image_path="annotated/u1.jpg",
            image_width=640,
            image_height=480,
            yolo_result={
                "model_name": "best.pt",
                "total_detections": 10,
                "good_count": 9,
                "defect_count": 1,
                "avg_confidence": 0.91,
                "counts": {"Good Toor Dal": 9, "Broken Toor Dal": 1},
                "detections": [
                    {"class_id": 3, "class_name": "Good Toor Dal", "confidence": 0.92, "bbox": [1, 2, 30, 40]},
                    {"class_id": 0, "class_name": "Broken Toor Dal", "confidence": 0.85, "bbox": [40, 2, 70, 35]},
                ],
            },
            cnn_result={
                "status": "completed",
                "model_name": "cnn.pt",
                "is_multilabel": False,
                "threshold": 0.5,
                "predicted_classes": ["Premium Grade"],
                "probabilities": {"Premium Grade": 0.93, "Defective": 0.07},
                "scores": [
                    {"class_name": "Premium Grade", "probability": 0.93, "is_positive": True},
                    {"class_name": "Defective", "probability": 0.07, "is_positive": False},
                ],
            },
            quality_score=90.0,
            quality_grade="Premium",
            assessment_basis="Good Toor Dal percentage",
        )

        # Two Low-grade batches for the same supplier to test repeat issue alerts
        for idx in (2, 3):
            create_prediction(
                db,
                prediction_uuid=f"u{idx}",
                batch_code=f"TD-10{idx}",
                supplier_name="Deccan Traders",
                sample_weight_g=250.0,
                inspection_date=date.today(),
                original_filename=f"batch{idx}.jpg",
                original_image_path=f"originals/u{idx}.jpg",
                annotated_image_path=None,
                image_width=640,
                image_height=480,
                yolo_result={
                    "model_name": "best.pt",
                    "total_detections": 10,
                    "good_count": 5,
                    "defect_count": 5,
                    "avg_confidence": 0.80,
                    "counts": {"Good Toor Dal": 5, "Infested Toor Dal": 5},
                    "detections": [],
                },
                cnn_result={"status": "completed", "predicted_classes": [], "probabilities": {}, "scores": []},
                quality_score=50.0,
                quality_grade="Low",
                assessment_basis="Good Toor Dal percentage",
            )

        assert len(list_predictions(db)) == 3
        assert len(list_predictions(db, grade="Premium")) == 1
        assert len(list_predictions(db, search="TD-100")) == 1

        fetched = get_prediction_by_id(db, rec1.id)
        assert fetched is not None
        assert len(fetched.detections) == 2
        assert len(fetched.cnn_scores) == 2

        summary = get_dashboard_summary(db, days=30)
        assert summary.total_samples == 3
        assert summary.premium_count == 1
        assert summary.low_count == 2
        assert len(summary.repeat_issue_alerts) == 1
        assert summary.repeat_issue_alerts[0]["supplier"] == "Deccan Traders"

        deleted = delete_prediction(db, rec1.id, uploads_dir)
        assert deleted is True
        assert get_prediction_by_id(db, rec1.id) is None
        assert not (uploads_dir / "originals" / "u1.jpg").exists()
        assert not (uploads_dir / "annotated" / "u1.jpg").exists()
