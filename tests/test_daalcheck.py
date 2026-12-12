"""
tests/test_daalcheck.py — Automated tests for DaalCheck Flask routes, database,
EXIF preprocessing, scoring rules, CSV formula-injection protection, and error handling.
"""

import io
import os
import sys
from datetime import date, timedelta

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as flask_app
import database
import detector


def _make_jpeg_bytes(size=(120, 80), exif_orientation=None):
    img = Image.new("RGBA", size, (220, 180, 60, 255))
    rgb = img.convert("RGB")
    buf = io.BytesIO()
    if exif_orientation is not None:
        exif = rgb.getexif()
        exif[274] = exif_orientation  # 274 = Orientation
        rgb.save(buf, format="JPEG", exif=exif)
    else:
        rgb.save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_daalcheck.db")
    upload_dir = str(tmp_path / "uploads")
    os.makedirs(upload_dir, exist_ok=True)

    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(flask_app.app, "config", {**flask_app.app.config, "UPLOAD_FOLDER": upload_dir, "TESTING": True})
    database.init_db(db_path=db_file)
    return flask_app.app.test_client()


def test_all_pages_return_200(client):
    for route in ["/", "/upload", "/result", "/history", "/dashboard", "/about"]:
        resp = client.get(route)
        assert resp.status_code == 200, f"Route {route} failed"


def test_exif_transpose_and_rgb():
    # Orientation 6 rotates a 120x80 image into 80x120
    raw = _make_jpeg_bytes(size=(120, 80), exif_orientation=6)
    img, width, height = detector.preprocess_image(raw)
    assert img.mode == "RGB"
    assert (width, height) == (80, 120)


def test_scoring_and_reasons_largest_defect_first():
    counts = {
        "Good": 80,
        "Broken": 12,
        "Discoloured": 5,
        "Infested": 3,
    }
    metrics = detector.compute_quality_metrics(counts, total=100)
    assert metrics["score"] == 80
    assert metrics["defect_pct"] == 20
    assert metrics["grade"] == "Standard"
    # Largest defect (Broken 12%) appears before Discoloured (5%) before Infested (3%)
    reasons_text = "\n".join(metrics["reasons"])
    assert reasons_text.index("Broken") < reasons_text.index("Discoloured") < reasons_text.index("Infested")


def test_analyse_errors(client, monkeypatch):
    # Missing image
    r = client.post("/api/analyse", data={})
    assert r.status_code == 400

    # Wrong extension
    r = client.post("/api/analyse", data={"image": (io.BytesIO(b"hello"), "notes.txt")})
    assert r.status_code == 400

    # Corrupted JPEG
    r = client.post("/api/analyse", data={"image": (io.BytesIO(b"notanimage"), "bad.jpg")})
    assert r.status_code == 400

    # Missing model -> 503
    monkeypatch.setattr(detector, "DEFAULT_MODEL_PATH", "/nonexistent/best.pt")
    monkeypatch.setattr(detector, "_model", None)
    r = client.post("/api/analyse", data={"image": (io.BytesIO(_make_jpeg_bytes()), "sample.jpg")})
    assert r.status_code == 503
    assert "best.pt" in r.get_json()["error"]

    # Zero detections -> 422
    monkeypatch.setattr(
        detector,
        "predict_grains",
        lambda _img: {"boxes": [], "counts": {"Good": 0}, "total": 0, "width": 120, "height": 80, "classes": ["Good"]},
    )
    r = client.post("/api/analyse", data={"image": (io.BytesIO(_make_jpeg_bytes()), "empty.jpg")})
    assert r.status_code == 422


def test_analyse_success_history_stats_and_csv(client, monkeypatch):
    def fake_predict(pil_img):
        w, h = pil_img.size
        return {
            "boxes": [
                {"class": "Good", "confidence": 0.95, "x1": 10, "y1": 10, "x2": 30, "y2": 30},
                {"class": "Good", "confidence": 0.91, "x1": 40, "y1": 10, "x2": 60, "y2": 30},
                {"class": "Broken", "confidence": 0.82, "x1": 70, "y1": 10, "x2": 90, "y2": 30},
            ],
            "counts": {"Good": 2, "Broken": 1},
            "total": 3,
            "width": w,
            "height": h,
            "classes": ["Good", "Broken"],
        }

    monkeypatch.setattr(detector, "predict_grains", fake_predict)

    # 1) Auto-generated batch number + formula-injection test supplier
    r = client.post(
        "/api/analyse",
        data={
            "image": (io.BytesIO(_make_jpeg_bytes()), "dal.jpg"),
            "supplier": "=CMD('calc')",
            "batch_number": "",
            "weight": "500",
        },
    )
    assert r.status_code == 201
    created = r.get_json()
    new_id = created["id"]
    assert created["batch"]["batch_number"].startswith("TD-")
    assert created["batch"]["score"] == 67  # 2/3 * 100 rounded
    assert created["batch"]["grade"] == "Low"

    # Fetch single batch
    r_one = client.get(f"/api/batches/{new_id}")
    assert r_one.status_code == 200
    assert len(r_one.get_json()["reasons"]) >= 2

    # Missing batch -> 404
    assert client.get("/api/batches/99999").status_code == 404

    # CSV export protects formula injection
    r_csv = client.get("/api/export.csv")
    assert r_csv.status_code == 200
    csv_body = r_csv.get_data(as_text=True)
    assert "'=CMD('calc')" in csv_body


def test_repeat_issue_alert_rule(client):
    today = date.today()
    # Add 3 consecutive batches for Supplier A each with >20% defects (score < 80)
    for i in range(3):
        database.insert_batch(
            {
                "supplier": "Supplier A",
                "batch_number": f"A-{i+1}",
                "weight": 500,
                "inspection_date": (today - timedelta(days=2 - i)).isoformat(),
                "score": 75,  # 25% defects
                "grade": "Standard",
                "total": 100,
                "counts": {"Good": 75, "Broken": 25},
                "boxes": [],
                "image_path": "/uploads/test.jpg",
                "width": 100,
                "height": 100,
            }
        )

    # Supplier B has 2 batches >20% defects and 1 batch <=20% defects -> NO alert
    for i, sc in enumerate([70, 72, 85]):
        database.insert_batch(
            {
                "supplier": "Supplier B",
                "batch_number": f"B-{i+1}",
                "weight": 500,
                "inspection_date": (today - timedelta(days=2 - i)).isoformat(),
                "score": sc,
                "grade": "Standard",
                "total": 100,
                "counts": {"Good": sc, "Broken": 100 - sc},
                "boxes": [],
                "image_path": "/uploads/test.jpg",
                "width": 100,
                "height": 100,
            }
        )

    r_stats = client.get("/api/stats?period=30d")
    assert r_stats.status_code == 200
    stats = r_stats.get_json()
    assert stats["adulteration"] == "Not tested"
    alert_suppliers = [a["supplier"] for a in stats["repeat_alerts"]]
    assert alert_suppliers == ["Supplier A"]
