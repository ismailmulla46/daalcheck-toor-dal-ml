"""
test_app.py — Automated pytest suite for DaalCheck (Flask, SQLite, Pillow, APIs, error paths).
Run with: pytest test_app.py -v
"""

import io
import os
import sys
from datetime import date, timedelta

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
    monkeypatch.setattr(database, "_supabase_config", lambda: (None, None))
    monkeypatch.setattr(
        flask_app.app,
        "config",
        {**flask_app.app.config, "UPLOAD_FOLDER": upload_dir, "TESTING": True},
    )
    database.init_db(db_path=db_file)
    return flask_app.app.test_client()


def test_all_pages_return_200(client):
    for route in ["/", "/upload", "/result", "/history", "/dashboard", "/about"]:
        resp = client.get(route)
        assert resp.status_code == 200, f"Route {route} failed"


def test_exif_transpose_and_rgb():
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
    reasons_text = "\n".join(metrics["reasons"])
    assert reasons_text.index("Broken") < reasons_text.index("Discoloured") < reasons_text.index("Infested")


def test_analyse_errors(client, monkeypatch):
    assert client.post("/api/analyse", data={}).status_code == 400
    assert client.post("/api/analyse", data={"image": (io.BytesIO(b"hi"), "notes.txt")}).status_code == 400
    assert client.post("/api/analyse", data={"image": (io.BytesIO(b"bad"), "bad.jpg")}).status_code == 400

    monkeypatch.setattr(detector, "DEFAULT_MODEL_PATH", "/nonexistent/best.pt")
    monkeypatch.setattr(detector, "_model", None)
    r_missing = client.post("/api/analyse", data={"image": (io.BytesIO(_make_jpeg_bytes()), "sample.jpg")})
    assert r_missing.status_code == 503
    assert "best.pt" in r_missing.get_json()["error"]

    monkeypatch.setattr(
        detector,
        "predict_grains",
        lambda _img: {"boxes": [], "counts": {"Good": 0}, "total": 0, "width": 120, "height": 80, "classes": ["Good"]},
    )
    r_zero = client.post("/api/analyse", data={"image": (io.BytesIO(_make_jpeg_bytes()), "empty.jpg")})
    assert r_zero.status_code == 422


def test_analyse_success_and_csv_protection(client, monkeypatch):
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
    assert created["batch"]["score"] == 67
    assert created["batch"]["grade"] == "Low"

    r_one = client.get(f"/api/batches/{new_id}")
    assert r_one.status_code == 200
    assert len(r_one.get_json()["reasons"]) >= 2
    assert client.get("/api/batches/99999").status_code == 404

    r_csv = client.get("/api/export.csv")
    assert r_csv.status_code == 200
    assert "'=CMD('calc')" in r_csv.get_data(as_text=True)


def test_history_filters_and_pagination(client):
    today = date.today()
    for i in range(15):
        database.insert_batch(
            {
                "supplier": "Kaveri Mills" if i < 12 else "Other Mill",
                "batch_number": f"TD-{100 + i}",
                "weight": 500,
                "inspection_date": (today - timedelta(days=i)).isoformat(),
                "score": 92 if i < 12 else 65,
                "grade": "Premium" if i < 12 else "Low",
                "total": 100,
                "counts": {"Good": 92 if i < 12 else 65, "Broken": 8 if i < 12 else 35},
                "boxes": [],
                "image_path": "/uploads/test.jpg",
                "width": 100,
                "height": 100,
            }
        )

    p1 = client.get("/api/batches?page=1&per_page=10").get_json()
    assert p1["total"] == 15
    assert p1["total_pages"] == 2
    assert len(p1["items"]) == 10

    p2 = client.get("/api/batches?page=2&per_page=10").get_json()
    assert len(p2["items"]) == 5

    filtered = client.get("/api/batches?search=TD-11&grade=Low&supplier=Other+Mill").get_json()
    assert filtered["total"] == 3
    assert all(item["grade"] == "Low" for item in filtered["items"])


def test_repeat_issue_alert_rule(client):
    today = date.today()
    for i in range(3):
        database.insert_batch(
            {
                "supplier": "Supplier A",
                "batch_number": f"A-{i+1}",
                "weight": 500,
                "inspection_date": (today - timedelta(days=2 - i)).isoformat(),
                "score": 75,
                "grade": "Standard",
                "total": 100,
                "counts": {"Good": 75, "Broken": 25},
                "boxes": [],
                "image_path": "/uploads/test.jpg",
                "width": 100,
                "height": 100,
            }
        )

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
    assert [a["supplier"] for a in stats["repeat_alerts"]] == ["Supplier A"]


def test_supabase_backend_routing(monkeypatch):
    monkeypatch.setattr(
        database,
        "_supabase_config",
        lambda: ("https://example.supabase.co", "sb_secret_test"),
    )
    assert database.get_backend_name() == "supabase"

    class FakeResp:
        def __init__(self, payload, headers=None):
            self._payload = payload
            self.headers = headers or {}

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["post_url"] = url
        captured["headers"] = headers
        return FakeResp([{"id": 42}])

    def fake_get(url, headers=None, params=None, timeout=None):
        captured["get_params"] = params
        if ("select", "supplier") in (params or []):
            return FakeResp([{"supplier": "Kaveri Mills"}])
        return FakeResp(
            [
                {
                    "id": 42,
                    "supplier": "Kaveri Mills",
                    "batch_number": "TD-42",
                    "weight": 500,
                    "inspection_date": "2026-12-11",
                    "score": 95,
                    "grade": "Premium",
                    "total": 100,
                    "counts": {"Good": 95, "Broken": 5},
                    "boxes": [],
                    "image_path": "/uploads/42.jpg",
                    "width": 100,
                    "height": 100,
                    "created_at": "2026-12-11T10:00:00Z",
                }
            ],
            headers={"content-range": "0-0/1"},
        )

    monkeypatch.setattr(database.httpx, "post", fake_post)
    monkeypatch.setattr(database.httpx, "get", fake_get)

    new_id = database.insert_batch(
        {
            "supplier": "Kaveri Mills",
            "batch_number": "TD-42",
            "weight": 500,
            "inspection_date": "2026-12-11",
            "score": 95,
            "grade": "Premium",
            "total": 100,
            "counts": {"Good": 95, "Broken": 5},
            "boxes": [],
            "image_path": "/uploads/42.jpg",
            "width": 100,
            "height": 100,
        }
    )
    assert new_id == 42
    assert captured["post_url"] == "https://example.supabase.co/rest/v1/batches"
    assert captured["headers"]["apikey"] == "sb_secret_test"

    listing = database.list_batches(search="TD", grade="Premium", page=1, per_page=10)
    assert listing["total"] == 1
    assert listing["items"][0]["batch_number"] == "TD-42"


def test_nms_deduplicates_overlapping_boxes():
    boxes = [
        {"class": "Good Toor Dal", "confidence": 0.62, "x1": 100, "y1": 100, "x2": 140, "y2": 140},
        {"class": "Good Toor Dal", "confidence": 0.45, "x1": 102, "y1": 101, "x2": 141, "y2": 142},
        {"class": "Broken Toor Dal", "confidence": 0.55, "x1": 220, "y1": 220, "x2": 255, "y2": 255},
    ]
    deduped = detector._nms_boxes(boxes, iou_threshold=0.45)
    assert len(deduped) == 2
    assert deduped[0]["confidence"] == 0.62
    assert deduped[1]["class"] == "Broken Toor Dal"


def test_csv_classifier_and_storage(client, monkeypatch):
    monkeypatch.setattr(
        detector,
        "predict_grains",
        lambda pil_img: {
            "boxes": [{"class": "Good Toor Dal", "confidence": 0.9, "x1": 10, "y1": 10, "x2": 30, "y2": 30}],
            "counts": {"Good Toor Dal": 1},
            "total": 1,
            "width": pil_img.size[0],
            "height": pil_img.size[1],
            "classes": ["Good Toor Dal"],
        },
    )
    monkeypatch.setattr(
        detector,
        "predict_sample_conditions",
        lambda _pil_img: {
            "arch": "mobilenet_v3_small",
            "classes": ["Dal with husk", "Damaged grains", "Good grains", "Weevilled grains"],
            "probabilities": {"Good grains": 91.5, "Damaged grains": 12.0, "Dal with husk": 3.0, "Weevilled grains": 2.0},
            "detected": ["Good grains"],
        },
    )
    r = client.post("/api/analyse", data={"image": (io.BytesIO(_make_jpeg_bytes()), "dal.jpg")})
    assert r.status_code == 201
    bid = r.get_json()["id"]
    fetched = client.get(f"/api/batches/{bid}").get_json()
    assert fetched["classifier_scores"]["detected"] == ["Good grains"]
    assert fetched["classifier_scores"]["probabilities"]["Good grains"] == 91.5
