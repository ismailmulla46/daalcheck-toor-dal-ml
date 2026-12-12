"""End-to-end REST API, frontend serving, validation, and dual-model pipeline tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app import create_app
from backend.config import Settings
from tests.conftest import export_tiny_torchscript_cnn, make_image_bytes


def test_pages_and_health_endpoint(client: TestClient) -> None:
    for route in (
        "/",
        "/landing_home.html",
        "/upload_capture.html",
        "/history.html",
        "/analytics_dashboard.html",
        "/about_help.html",
        "/result_page_batch_td_2041.html",
    ):
        resp = client.get(route)
        assert resp.status_code == 200
        assert '<script src="/static/app.js"></script>' in resp.text

    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["database_connected"] is True
    assert body["status"] == "degraded"  # best.pt & CNN specs not provided in base workspace
    assert body["yolov8"]["ready"] is False
    assert body["cnn"]["ready"] is False


def test_upload_validation_and_missing_models_returns_503(client: TestClient) -> None:
    bad_ext = client.post(
        "/api/predict",
        files={"image": ("bad.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400

    corrupt = client.post(
        "/api/predict",
        files={"image": ("corrupt.jpg", b"\xff\xd8\xff\xe0bad", "image/jpeg")},
    )
    assert corrupt.status_code == 400

    # Valid image, but models aren't configured -> must return 503 rather than fake predictions
    valid = client.post(
        "/api/predict",
        files={"image": ("sample.jpg", make_image_bytes("JPEG"), "image/jpeg")},
    )
    assert valid.status_code == 503
    assert "error" in valid.json()


def test_full_dual_model_pipeline_history_dashboard_export_delete(
    tmp_path: Path,
    test_settings: Settings,
) -> None:
    cnn_path = export_tiny_torchscript_cnn(tmp_path / "cnn_ts.pt", num_classes=3)
    cfg = Settings(
        **{
            **test_settings.__dict__,
            "cnn_model_path": cnn_path,
            "cnn_framework": "pytorch",
            "cnn_architecture": "torchscript",
            "cnn_input_width": 64,
            "cnn_input_height": 64,
            "cnn_classes": ["Good Batch", "Discoloured Lot", "Infested Lot"],
            "cnn_threshold": 0.5,
            "cnn_multilabel": False,
            "cnn_preprocessing": "rescale_0_1",
            "cnn_color_mode": "RGB",
        }
    )
    application = create_app(cfg)

    # Provide an explicit YOLOv8 test double on app.state while running real CNN + real DB + real image annotation
    class _StubYolo:
        def get_status(self):
            return {
                "ready": True,
                "model_path": "stub/best.pt",
                "file_exists": True,
                "runtime_available": True,
                "missing_requirements": [],
                "details": {},
            }

        def predict(self, _image):
            return {
                "model_name": "best.pt",
                "total_detections": 5,
                "good_count": 4,
                "defect_count": 1,
                "avg_confidence": 0.89,
                "counts": {"Good Toor Dal": 4, "Broken Toor Dal": 1},
                "class_avg_confidence": {"Good Toor Dal": 0.91, "Broken Toor Dal": 0.81},
                "detections": [
                    {"class_id": 3, "class_name": "Good Toor Dal", "confidence": 0.91, "bbox": [10, 10, 40, 40]},
                    {"class_id": 3, "class_name": "Good Toor Dal", "confidence": 0.91, "bbox": [45, 10, 75, 40]},
                    {"class_id": 3, "class_name": "Good Toor Dal", "confidence": 0.91, "bbox": [80, 10, 110, 40]},
                    {"class_id": 3, "class_name": "Good Toor Dal", "confidence": 0.91, "bbox": [115, 10, 145, 40]},
                    {"class_id": 0, "class_name": "Broken Toor Dal", "confidence": 0.81, "bbox": [20, 60, 50, 85]},
                ],
            }

    application.state.yolo_service = _StubYolo()
    application.state.pipeline.yolo_service = _StubYolo()

    with TestClient(application) as tc:
        health = tc.get("/api/health").json()
        assert health["status"] == "ok"

        # Independent endpoints work separately
        yolo_resp = tc.post("/api/yolo/predict", files={"image": ("s.jpg", make_image_bytes("JPEG"), "image/jpeg")})
        assert yolo_resp.status_code == 200
        assert yolo_resp.json()["total_detections"] == 5

        cnn_resp = tc.post("/api/cnn/predict", files={"image": ("s.jpg", make_image_bytes("JPEG"), "image/jpeg")})
        assert cnn_resp.status_code == 200
        assert cnn_resp.json()["predicted_classes"] == ["Good Batch"]

        # Combined dual-model prediction with formula-like supplier to test CSV sanitization
        pred_resp = tc.post(
            "/api/predict",
            files={"image": ("dal_sample.png", make_image_bytes("PNG", (220, 180)), "image/png")},
            data={
                "supplier": "=CMD_TEST_SUPPLIER",
                "batch": "TD-777",
                "weight": "500",
                "date": "2026-12-11",
            },
        )
        assert pred_resp.status_code == 201
        pred = pred_resp.json()
        assert pred["batch"] == "TD-777"
        assert pred["score"] == 80
        assert pred["grade"] == "Standard"
        assert pred["yolov8"]["total_detections"] == 5
        assert pred["cnn"]["status"] == "completed"
        assert pred["cnn"]["predicted_classes"] == ["Good Batch"]
        assert pred["image"].startswith("/uploads/originals/")
        assert pred["annotated_image"].startswith("/uploads/annotated/")

        # Both original and annotated images are served
        assert tc.get(pred["image"]).status_code == 200
        assert tc.get(pred["annotated_image"]).status_code == 200

        # History & detail retrieval
        hist = tc.get("/api/predictions").json()
        assert len(hist) == 1
        detail = tc.get(f"/api/predictions/{pred['id']}")
        assert detail.status_code == 200
        assert detail.json()["id"] == pred["id"]

        # Dashboard reflects real stored record
        dash = tc.get("/api/dashboard?days=30").json()
        assert dash["total_samples"] == 1
        assert dash["avg_quality_score"] == 80.0
        assert dash["standard_count"] == 1

        # CSV export sanitizes leading '='
        csv_resp = tc.get("/api/export")
        assert csv_resp.status_code == 200
        assert "'=CMD_TEST_SUPPLIER" in csv_resp.text

        # Delete removes DB record and uploaded files
        del_resp = tc.delete(f"/api/predictions/{pred['id']}")
        assert del_resp.status_code == 200
        assert tc.get(f"/api/predictions/{pred['id']}").status_code == 404
        assert tc.get(pred["image"]).status_code == 404
        assert tc.get(pred["annotated_image"]).status_code == 404
