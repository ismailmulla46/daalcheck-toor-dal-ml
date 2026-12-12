"""
app.py — Main Flask application and REST API for DaalCheck (Toor Dal Quality Prediction).
"""

import csv
import io
import os
import re
import uuid

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
    os.environ.setdefault("ULTRALYTICS_CONFIG_DIR", "/tmp/Ultralytics")
    os.environ.setdefault("YOLO_CONFIG_DIR", "/tmp/Ultralytics")
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
from datetime import date, datetime
from flask import Flask, Response, jsonify, render_template, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

import database
import detector

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_IS_SERVERLESS = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
UPLOAD_FOLDER = (
    os.environ.get("UPLOAD_FOLDER")
    or ("/tmp/daalcheck_uploads" if _IS_SERVERLESS else os.path.join(BASE_DIR, "uploads"))
)
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024

app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
database.init_db()


def _sanitize_csv_cell(value):
    """
    Protect exported CSV cells from formula injection (=, +, -, @, tab, CR).
    """
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _generate_batch_number():
    """Create a short readable batch code when the user leaves Batch Number blank."""
    today_part = date.today().strftime("%m%d")
    rand_part = uuid.uuid4().hex[:4].upper()
    return f"TD-{today_part}-{rand_part}"


def _valid_date_or_today(raw_date):
    """Validate YYYY-MM-DD date string or default to today's date."""
    cleaned = (raw_date or "").strip()
    if not cleaned:
        return date.today().isoformat()
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
        return cleaned
    except ValueError:
        return None


# --- Error Handlers ---

@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(_err):
    return jsonify({"error": "Image is too large. Maximum allowed size is 15 MB."}), 413


@app.errorhandler(500)
def handle_server_error(_err):
    return jsonify({"error": "Unexpected server error. Please try again."}), 500


# --- Page Routes ---

@app.route("/")
@app.route("/landing_home.html")
def home():
    """Serve the landing / home page."""
    return render_template("landing_home.html")


@app.route("/upload")
@app.route("/upload_capture.html")
def upload_page():
    """Serve the upload and capture page."""
    return render_template("upload_capture.html")


@app.route("/result")
@app.route("/result_page_batch_td_2041.html")
def result_page():
    """Serve the batch inspection result page."""
    return render_template("result_page_batch_td_2041.html")


@app.route("/history")
@app.route("/history.html")
def history_page():
    """Serve the inspection history page."""
    return render_template("history.html")


@app.route("/dashboard")
@app.route("/analytics_dashboard.html")
def dashboard_page():
    """Serve the quality analytics dashboard page."""
    return render_template("analytics_dashboard.html")


@app.route("/about")
@app.route("/about_help.html")
def about_page():
    """Serve the about and grading criteria help page."""
    return render_template("about_help.html")


@app.route("/uploads/<path:filename>")
def serve_upload(filename):
    """Serve saved sample images from local disk or Supabase Storage fallback."""
    safe_name = os.path.basename(filename)
    local_path = os.path.join(app.config["UPLOAD_FOLDER"], safe_name)
    if os.path.isfile(local_path):
        return send_from_directory(app.config["UPLOAD_FOLDER"], safe_name)

    remote_bytes = database.download_image_bytes(safe_name)
    if remote_bytes:
        ext = os.path.splitext(safe_name)[1].lower()
        mimetype = "image/png" if ext == ".png" else "image/jpeg"
        return Response(
            remote_bytes,
            mimetype=mimetype,
            headers={"Cache-Control": "public, max-age=86400"},
        )
    return jsonify({"error": "Image not found."}), 404


# --- API Routes ---

@app.route("/api/health", methods=["GET"])
def api_health():
    """Report basic app, database backend, and model status."""
    model_exists = os.path.isfile(detector.DEFAULT_MODEL_PATH)
    classifier_exists = os.path.isfile(detector.DEFAULT_CLASSIFIER_PATH)
    classes = []
    if model_exists:
        try:
            loaded = detector.get_model()
            classes = detector._extract_class_names(loaded)
        except Exception:
            classes = []
    return jsonify(
        {
            "status": "ok",
            "database": database.get_backend_name(),
            "model_present": model_exists,
            "classifier_present": classifier_exists,
            "classes": classes,
        }
    )


@app.route("/api/analyse", methods=["POST"])
def api_analyse():
    """
    Validate uploaded JPG/PNG, run YOLOv8 grain detection, compute demo score,
    save image + record to SQLite, and return the new batch id.
    """
    image_bytes = None
    orig_ext = ".jpg"

    if "image" in request.files and request.files["image"].filename:
        file_obj = request.files["image"]
        filename = file_obj.filename or ""
        ext = os.path.splitext(filename)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            return jsonify({"error": "Invalid file type. Please upload a JPG or PNG image."}), 400
        orig_ext = ".png" if ext == ".png" else ".jpg"
        image_bytes = file_obj.read()
    elif request.form.get("use_sample") == "true":
        sample_path = os.path.join(BASE_DIR, "static", "sample.jpg")
        if not os.path.isfile(sample_path):
            return jsonify({"error": "Sample image (static/sample.jpg) is not available yet."}), 404
        with open(sample_path, "rb") as f:
            image_bytes = f.read()
    else:
        return jsonify({"error": "Please select or capture a JPG or PNG image first."}), 400

    if not image_bytes:
        return jsonify({"error": "The uploaded image file is empty."}), 400

    if len(image_bytes) > MAX_UPLOAD_BYTES:
        return jsonify({"error": "Image is too large. Maximum allowed size is 15 MB."}), 413

    # Parse and validate optional metadata fields
    supplier = (request.form.get("supplier") or "").strip() or "Unspecified"
    batch_number = (request.form.get("batch_number") or "").strip() or _generate_batch_number()

    # Keep batch_number tidy and safe
    batch_number = re.sub(r"[\r\n]+", " ", batch_number)[:60]
    supplier = re.sub(r"[\r\n]+", " ", supplier)[:100]

    weight_raw = (request.form.get("weight") or "").strip()
    weight = None
    if weight_raw:
        try:
            weight = float(weight_raw)
            if weight <= 0:
                return jsonify({"error": "Sample weight must be greater than 0."}), 400
        except ValueError:
            return jsonify({"error": "Sample weight must be a valid number."}), 400

    inspection_date = _valid_date_or_today(request.form.get("inspection_date"))
    if inspection_date is None:
        return jsonify({"error": "Inspection date must be in YYYY-MM-DD format."}), 400

    # Preprocess image and run YOLOv8 prediction + CSV condition classifier
    try:
        pil_img, width, height = detector.preprocess_image(image_bytes)
        prediction = detector.predict_grains(pil_img)
        metrics = detector.compute_quality_metrics(prediction["counts"], prediction["total"])
        classifier_scores = detector.predict_sample_conditions(pil_img)
    except detector.InvalidImageError as exc:
        return jsonify({"error": str(exc)}), 400
    except detector.NoGrainsDetectedError as exc:
        return jsonify({"error": str(exc)}), 422
    except (detector.ModelMissingError, detector.ModelConfigError) as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception:
        return jsonify({"error": "Failed to analyse image due to a server error."}), 500

    # Save the EXIF-corrected RGB image so bounding-box coordinates match 1:1
    saved_filename = f"{uuid.uuid4().hex}{orig_ext}"
    saved_path = os.path.join(app.config["UPLOAD_FOLDER"], saved_filename)
    save_format = "PNG" if orig_ext == ".png" else "JPEG"
    content_type = "image/png" if orig_ext == ".png" else "image/jpeg"

    img_buf = io.BytesIO()
    pil_img.save(img_buf, format=save_format, quality=92)
    encoded_bytes = img_buf.getvalue()

    with open(saved_path, "wb") as f:
        f.write(encoded_bytes)
    database.upload_image_bytes(saved_filename, encoded_bytes, content_type=content_type)

    batch_record = {
        "supplier": supplier,
        "batch_number": batch_number,
        "weight": weight,
        "inspection_date": inspection_date,
        "score": metrics["score"],
        "grade": metrics["grade"],
        "total": prediction["total"],
        "counts": prediction["counts"],
        "boxes": prediction["boxes"],
        "classifier_scores": classifier_scores,
        "image_path": f"/uploads/{saved_filename}",
        "width": width,
        "height": height,
    }

    new_id = database.insert_batch(batch_record)
    saved_batch = database.get_batch(new_id)
    saved_batch["reasons"] = metrics["reasons"]
    saved_batch["good_pct"] = metrics["good_pct"]
    return jsonify({"id": new_id, "batch": saved_batch}), 201


@app.route("/api/batches", methods=["GET"])
def api_list_batches():
    """Return paginated and filtered inspection history."""
    search = request.args.get("search", "")
    grade = request.args.get("grade", "all")
    supplier = request.args.get("supplier", "all")
    period = request.args.get("period", "all")
    try:
        page = int(request.args.get("page", 1))
    except ValueError:
        page = 1
    try:
        per_page = int(request.args.get("per_page", 10))
    except ValueError:
        per_page = 10

    result = database.list_batches(
        search=search,
        grade=grade,
        supplier=supplier,
        period=period,
        page=page,
        per_page=per_page,
    )
    return jsonify(result)


@app.route("/api/batches/<int:batch_id>", methods=["GET"])
def api_get_batch(batch_id):
    """Return one batch inspection record with computed quality reasons."""
    batch = database.get_batch(batch_id)
    if batch is None:
        return jsonify({"error": "Inspection batch not found."}), 404

    if batch["total"] > 0:
        try:
            metrics = detector.compute_quality_metrics(batch["counts"], batch["total"])
            batch["reasons"] = metrics["reasons"]
            batch["good_pct"] = metrics["good_pct"]
            batch["good_class"] = metrics["good_class"]
        except detector.ModelConfigError:
            batch["reasons"] = []
            batch["good_pct"] = batch["score"]
            batch["good_class"] = "Good"
    else:
        batch["reasons"] = []
        batch["good_pct"] = 0
        batch["good_class"] = "Good"

    return jsonify(batch)


@app.route("/api/stats", methods=["GET"])
def api_stats():
    """Return real dashboard statistics for the chosen supplier and period."""
    supplier = request.args.get("supplier", "all")
    period = request.args.get("period", "30d")
    stats = database.get_stats(supplier=supplier, period=period)
    return jsonify(stats)


@app.route("/api/export.csv", methods=["GET"])
def api_export_csv():
    """Export filtered inspection history as a formula-safe CSV file."""
    search = request.args.get("search", "")
    grade = request.args.get("grade", "all")
    supplier = request.args.get("supplier", "all")
    period = request.args.get("period", "all")

    rows = database.list_all_filtered_batches(
        search=search,
        grade=grade,
        supplier=supplier,
        period=period,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "ID",
            "Inspection Date",
            "Batch Number",
            "Supplier",
            "Weight (g)",
            "Grade",
            "Score",
            "Defect %",
            "Total Grains",
            "Class Counts",
            "Created At",
        ]
    )

    for b in rows:
        counts_summary = "; ".join(f"{k}: {v}" for k, v in b["counts"].items())
        writer.writerow(
            [
                _sanitize_csv_cell(b["id"]),
                _sanitize_csv_cell(b["inspection_date"]),
                _sanitize_csv_cell(b["batch_number"]),
                _sanitize_csv_cell(b["supplier"]),
                _sanitize_csv_cell("" if b["weight"] is None else b["weight"]),
                _sanitize_csv_cell(b["grade"]),
                _sanitize_csv_cell(b["score"]),
                _sanitize_csv_cell(f"{b['defect_pct']}%"),
                _sanitize_csv_cell(b["total"]),
                _sanitize_csv_cell(counts_summary),
                _sanitize_csv_cell(b["created_at"]),
            ]
        )

    csv_text = output.getvalue()
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="daalcheck_history.csv"'},
    )


if __name__ == "__main__":
    if os.path.isfile(detector.DEFAULT_MODEL_PATH):
        try:
            detector.get_model()
        except Exception:
            pass
    port = int(os.environ.get("PORT", 5000))
    app.run(host="127.0.0.1", port=port, debug=True)
