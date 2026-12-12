# DaalCheck — Toor Dal Quality Prediction Using ML Techniques
**Complete Technical Context Document (For Project Report & Viva Preparation)**

---

## 1. Project Overview & Problem Statement
**Project Title:** DaalCheck — AI Toor Daal Quality Detection System (`Toor Dal Quality Prediction Using ML Techniques`)

**Problem:** Traditional quality inspection of Toor Dal (pigeon pea) at agricultural mandis, mills, and retail counters relies on manual visual checking, which is slow, subjective, inconsistent across inspectors, and hard to log for supplier accountability.

**Solution:** DaalCheck is an end-to-end web application that lets a user capture or upload a single top-down photograph of Toor Dal grains, detects and classifies each individual grain using a trained **YOLOv8 object detection model** (`model/best.pt`), computes an objective **0–100 Quality Score** and grade (**Premium / Standard / Low**) with plain-English explanations, plots color-coded bounding boxes directly over the photo, stores every inspection in **Supabase PostgreSQL** (with local **SQLite** offline fallback), and provides searchable batch history, CSV export, printable PDF reports, and a supplier quality analytics dashboard.

**Honesty & Scope Guardrails:**
- The app never fabricates sample/mock results; all displayed metrics come from real model detections and database records.
- Foreign matter (stones, husk, dust) and chemical adulteration (e.g., metanil yellow surface dye) require laboratory or dedicated tests and are not included in this version; the UI explicitly labels them **"Not tested"** / **"not included"**.
- Quality thresholds (Premium ≥ 90, Standard 70–89, Low < 70) are project demonstration rules, not official FSSAI/AGMARK grading standards.

---

## 2. Technology Stack

| Layer | Technologies & Libraries Used | Purpose |
|---|---|---|
| **Backend Web Framework** | Python 3.13, **Flask** (`flask>=3.0.0`) | Serves HTML templates, uploaded images, REST API endpoints, and CSV export |
| **Machine Learning / Vision** | **Ultralytics YOLOv8** (`ultralytics>=8.3.0`), PyTorch (`torch`), TorchVision (`torchvision`) | Grain localization & 6-class defect/quality object detection using `model/best.pt` |
| **Image Preprocessing** | **Pillow** (`pillow>=10.0.0`) | Magic-byte / format validation, EXIF orientation correction, RGB conversion, LANCZOS downscaling |
| **Primary Cloud Database** | **Supabase PostgreSQL** (Project `DaalCheck`, region `ap-south-1` Mumbai) via PostgREST HTTPS API + **HTTPX** (`httpx>=0.27.0`) | Cloud Postgres storage with `jsonb`, check constraints, B-tree indexes, and Row Level Security (RLS) |
| **Offline Fallback Database** | **SQLite** (Python built-in `sqlite3`, `daalcheck.db`) | Automatic local fallback when `SUPABASE_SECRET_KEY` is not set or during isolated unit tests |
| **Frontend Markup & Styling** | HTML5, **Tailwind CSS** (CDN with Forms & Container Queries plugins), custom theme tokens, `@media print` CSS | Responsive mobile-first UI, printable PDF certificates |
| **Typography & Icons** | Google Fonts (`Wix Madefor Display`, `Instrument Sans`, `Source Code Pro`), **Lucide Icons** (`lucide@latest`) | Accessible headings, tabular numeric readouts, crisp UI icons |
| **Client-Side Logic** | **Plain (Vanilla) JavaScript** (modular per-page scripts, no React/SPA framework) | Drag-and-drop, mobile camera input, HTML5 Canvas cropper, SVG bounding-box/chart rendering, Fetch API |
| **Automated Testing** | **pytest** (`test_app.py`) + Flask `test_client()` | Unit & integration tests for routes, EXIF, scoring, NMS, CSV security, filters, and Supabase routing |

---

## 3. Project Folder Structure

```text
toor_dal_project/
├── app.py                  # Flask app factory, page routes, REST APIs, CSV export, error handlers
├── detector.py             # YOLOv8 loader, EXIF/RGB preprocessing, multi-pass tiled inference, IoU NMS, scoring
├── database.py             # Dual-mode DB layer (Supabase Postgres REST + SQLite fallback) & analytics queries
├── requirements.txt        # Python dependencies (flask, ultralytics, pillow, httpx)
├── test_app.py             # Automated pytest suite (9 tests)
├── README.md               # Setup, run instructions, API reference, demo rules
├── PROJECT_CONTEXT.md      # Full technical context for report preparation
├── .env / .env.example     # SUPABASE_URL and server-only SUPABASE_SECRET_KEY (git-ignored)
├── .gitignore              # Excludes .env, *.db, __pycache__, .pytest_cache, uploads
├── model/
│   └── best.pt             # Trained YOLOv8s object detection weights (~22.5 MB)
├── uploads/                # Saved EXIF-corrected RGB sample photos served at /uploads/<filename>
├── templates/              # 6 HTML5 Jinja-compatible templates
│   ├── landing_home.html
│   ├── upload_capture.html
│   ├── result_page_batch_td_2041.html
│   ├── history.html
│   ├── analytics_dashboard.html
│   └── about_help.html
└── static/
    ├── sample.jpg          # Optional sample photo for "Use Sample Image" button
    └── js/
        ├── common.js       # Active nav highlighting, mobile menu toggle, escapeHtml()
        ├── home.js         # Landing page icon initialization
        ├── upload.js       # Upload, drag/drop, camera, Canvas rectangle cropper, pipeline stepper
        ├── result.js       # SVG bounding box overlay, legend filter, score gauge, donut chart, PDF print
        ├── history.js      # Search, grade/supplier filters, 10-per-page pagination, CSV export
        ├── dashboard.js    # KPIs, repeat-issue alert banner, trend line, grade donut, supplier comparison
        └── about.js        # FAQ <details> accordion icon rotation
```

---

## 4. End-to-End System Architecture & Data Flow

1. **Client Upload / Capture (`/upload` + `static/js/upload.js`):**
   - User captures a photo via mobile camera (`capture="environment"` on mobile devices, file picker on desktop), drags and drops a file, or clicks **Use Sample Image** (`/static/sample.jpg`).
   - Client validates file extension/MIME (`.jpg`, `.jpeg`, `.png`) and max size (`15 MB`), displays filename + size, and optionally lets the user drag a rectangle on an HTML5 `<canvas>` overlay to crop the image at full natural resolution before upload.
   - User fills optional metadata (Supplier Name, Batch/Lot Number, Sample Weight in grams, Inspection Date defaulting to today) and clicks **Analyse Sample**.
   - Button locks immediately (`isSubmitting = true`, `disabled = true`) to prevent duplicate requests, and the **AI Inspection Pipeline** panel shows active loading state while `Foreign Matter` and `Adulteration` stay marked `(not included)`.

2. **Backend Preprocessing & ML Inference (`app.py` → `detector.py`):**
   - `POST /api/analyse` validates extension, non-empty payload, `<= 15 MB` size (`413` if exceeded), positive weight, and `YYYY-MM-DD` date.
   - `detector.preprocess_image()` verifies image integrity using `Image.verify()`, restricts format to `JPEG` or `PNG`, fixes smartphone camera rotation tags via `ImageOps.exif_transpose()`, and converts to `RGB`.
   - The EXIF-corrected `pil_img` is saved to `uploads/<uuid>.jpg` (or `.png`) **after** detection succeeds so that saved image `(width, height)` matches the bounding-box coordinates 1:1.
   - `detector.get_model()` loads `model/best.pt` once into a module-level cache (`_model`) and dynamically reads `model.names` (verifying at least one class name starts with `"Good"`).

3. **Quality Scoring & Persistence (`detector.py` → `database.py`):**
   - `detector.compute_quality_metrics()` computes score, grade, defect %, and plain-English reasons ordered largest defect first.
   - `database.insert_batch()` stores the batch metadata, JSON `counts`, JSON `boxes`, image path, and dimensions in Supabase Postgres `public.batches` (or SQLite `daalcheck.db` if offline) and returns the new `id`.
   - Frontend redirects to `/result?id=<new_id>`.

4. **Interactive Inspection Result (`/result?id=...` + `static/js/result.js`):**
   - Fetches `GET /api/batches/<id>`.
   - Renders the uploaded photo inside a tightly wrapped `relative inline-block` stage with `w-auto h-auto max-w-full` (preserving natural aspect ratio) overlaid by `<svg id="grain-overlay-svg" viewBox="0 0 width height">` so bounding boxes stay pixel-aligned at every screen size.
   - Clicking any class pill in the legend isolates/highlights boxes of that class; hovering a box shows `<class> (<confidence>%)` via `<title>`; **Show overlay** toggles visibility.
   - Renders circular SVG Quality Score gauge, Grade badge, Good % / Defect % cards, `Not tested` Foreign Matter & Adulteration cards, SVG class donut chart, class breakdown table, "Why this grade?" list, and actions (**Download PDF** via `@media print` + `window.print()`, **Share** via clipboard copy, **Save** toast confirmation, **Analyse Another Sample**).

5. **History & Analytics (`/history`, `/dashboard`):**
   - `/history` queries `GET /api/batches` with debounced search, Grade filter, Supplier filter, and 10-per-page pagination; clicking a row opens `/result?id=<id>`; **Export CSV** triggers `GET /api/export.csv` with current filters.
   - `/dashboard` queries `GET /api/stats` with period (`30d`, `90d`, `year`) and supplier filters to render KPI cards, repeat-issue alert banner, SVG score trend polyline, grade distribution donut, supplier comparison table, and top defect progress bars.

---

## 5. Machine Learning Model (`model/best.pt`) & Adaptive Inference

### Model Details (Observed from Checkpoint Metadata)
- **Framework & Base Architecture:** Ultralytics YOLOv8 Detection (`yolov8s.pt`, `task: detect`, file size `22,529,578` bytes).
- **Training Configuration Recorded in `best.pt`:** `epochs: 100`, `patience: 25`, `batch: 8`, `imgsz: 640`, `optimizer: AdamW`, `lr0: 0.001`, `lrf: 0.01`, `cos_lr: True`.
- **Validation Metrics Recorded in `best.pt`:** `precision(B) = 0.47053`, `recall(B) = 0.15492`, `mAP50(B) = 0.13513`, `mAP50-95(B) = 0.0806`.
- **Detected Class Names (`model.names` read dynamically at runtime, never hardcoded):**
  - `0`: `Broken Toor Dal`
  - `1`: `Discoloured Toor Dal`
  - `2`: `Fungal Infected Toor Dal`
  - `3`: `Good Toor Dal`
  - `4`: `Infested Toor Dal`
  - `5`: `Live Infestation`

### Real-World Challenge Solved in `detector.py`
Because `best.pt` was trained on macro close-ups at `imgsz=640` and has `recall = 0.155`, wide smartphone photos (where grains sit in the center with a large background border) or shadowed lighting initially caused `0` detections at `conf=0.25, imgsz=960`.

To solve this accurately using only real `best.pt` predictions (zero fabricated boxes), `predict_grains()` implements a **4-pass adaptive inference pipeline** with class-agnostic **IoU Non-Maximum Suppression (`_nms_boxes`, `iou_threshold=0.45`, capped at `max_det=1000`)**:
1. **Pass 1 (Standard):** Full-frame `model.predict(pil_img, conf=0.25, imgsz=960, max_det=1000)`. Returns immediately if `>= 12` grains are found.
2. **Pass 2 (Zoomed Tiling):** If `< 12` grains are found, runs 5 overlapping `60% × 60%` crops (4 corners + center) at `conf=0.25, imgsz=960` and merges via IoU NMS.
3. **Pass 3 (Low-Contrast Recovery):** If `< 20` grains are found, runs `conf=0.10, imgsz=960` (full-frame + 5 zoomed tiles if `< 15`) and merges via IoU NMS.
4. **Pass 4 (High-Res / Shadow Deep Recovery):** If `< 10` grains remain, runs Pillow `LANCZOS`-downscaled passes (`max_dim=960` at `conf=0.05, imgsz=960` and `max_dim=640` at `conf=0.05, imgsz=640`) plus tiled `conf=0.06` if needed, mapping coordinates back to original image dimensions and merging via IoU NMS.
- Verified on empty shadowed paper: `0` false positives at `conf=0.05`.
- Verified on cropped `sample 1` test image (`1200×984`): recovered `64` deduplicated grain detections (`63 Good Toor Dal`, `1 Infested Toor Dal`).

---

## 6. Quality Scoring & Analytics Rules (Demo Rules)

- **Quality Score:** `score = round((good_detections / total_detections) * 100)` (clamped `0..100`, where the good class is dynamically matched by `name.strip().lower().startswith("good")`).
- **Defect Percentage:** `defect_pct = 100 - score`.
- **Grade Classification:**
  - **Premium:** `score >= 90`
  - **Standard:** `70 <= score <= 89`
  - **Low:** `score < 70`
- **"Why this grade?" Explanation Generator:**
  1. First sentence states the `Good` grain percentage and how it compares to the 90+ Premium / 70 Standard thresholds.
  2. Subsequent sentences list every defect class with `count > 0`, sorted **largest defect count first**, showing share `%` and `(count of total grains)`.
  3. Final sentence notes that foreign matter and adulteration checks are not tested in this version.
- **Dashboard Repeat Issue Alert:** Triggers **only** if a supplier (excluding `"Unspecified"`) has at least 3 batches and **each of their latest 3 batches** (ordered `inspection_date DESC, id DESC`) has `defect_pct > 20%` (`score < 80`).

---

## 7. Database Design (Supabase PostgreSQL + SQLite Fallback)

- **Supabase Project:** `DaalCheck` (`ref: csqpxtwqcyfucdnlyppq`), organization `ismailmulla46's Org` (`Free` plan, `ap-south-1` Mumbai), URL `https://csqpxtwqcyfucdnlyppq.supabase.co`.
- **Table `public.batches` (created via migration `create_batches_table`):**

| Column | Postgres Type | Constraints / Default | Purpose |
|---|---|---|---|
| `id` | `bigint` | `generated always as identity primary key` | Unique inspection batch ID |
| `supplier` | `text` | `not null default 'Unspecified'` | Supplier / mill name |
| `batch_number` | `text` | `not null` | User-supplied or auto-generated (`TD-MMDD-XXXX`) |
| `weight` | `double precision` | nullable | Optional sample weight in grams |
| `inspection_date` | `date` | `not null default current_date` | Inspection date (`YYYY-MM-DD`) |
| `score` | `smallint` | `not null check (score >= 0 and score <= 100)` | Rounded quality score |
| `grade` | `text` | `not null check (grade in ('Premium', 'Standard', 'Low'))` | Assigned quality grade |
| `total` | `integer` | `not null check (total >= 0)` | Total detected grains |
| `counts` | `jsonb` | `not null default '{}'::jsonb` | Per-class grain counts |
| `boxes` | `jsonb` | `not null default '[]'::jsonb` | Array of `{class, confidence, x1, y1, x2, y2}` |
| `image_path` | `text` | `not null` | Local served path `/uploads/<uuid>.<ext>` |
| `width` | `integer` | `not null check (width > 0)` | EXIF-corrected image width (px) |
| `height` | `integer` | `not null check (height > 0)` | EXIF-corrected image height (px) |
| `created_at` | `timestamptz` | `not null default now()` | UTC creation timestamp |

- **Indexes:** `idx_batches_inspection_date_id (inspection_date desc, id desc)`, `idx_batches_supplier_date (supplier, inspection_date desc, id desc)`, `idx_batches_grade (grade)`.
- **Row Level Security (RLS):** Enabled on `public.batches`; all privileges revoked from `anon` and `authenticated` roles so public browser keys cannot access the table directly. Flask accesses PostgREST (`/rest/v1/batches`) strictly from the server using `SUPABASE_SECRET_KEY` stored in `.env`.
- **Local SQLite Fallback:** `daalcheck.db` uses matching columns so the app works seamlessly offline or in isolated `pytest` runs.

---

## 8. REST API & Page Routes (`app.py`)

### HTML Page Routes
- `GET /` (alias `/landing_home.html`) → Home landing page
- `GET /upload` (alias `/upload_capture.html`) → Upload / capture & crop page
- `GET /result` (alias `/result_page_batch_td_2041.html`) → Inspection result page (`?id=<id>`)
- `GET /history` (alias `/history.html`) → Searchable & paginated batch history
- `GET /dashboard` (alias `/analytics_dashboard.html`) → Quality analytics dashboard
- `GET /about` (alias `/about_help.html`) → Grading criteria & FAQ
- `GET /uploads/<filename>` → Serves saved sample images

### JSON & Export APIs
- `GET /api/health` → Returns `{"status": "ok", "database": "supabase"|"sqlite", "model_present": bool, "classes": [...]}`
- `POST /api/analyse` → Accepts `multipart/form-data` (`image`, optional `supplier`, `batch_number`, `weight`, `inspection_date`; or `use_sample=true`). Returns `201` `{ "id": <int>, "batch": {...} }`.
  - Error codes: `400` (missing/wrong file, invalid weight/date, corrupt image), `413` (>15 MB), `422` (0 grains detected), `503` (missing `model/best.pt` or invalid class config), `500` (unexpected server error).
- `GET /api/batches` → Supports `search`, `grade`, `supplier`, `period`, `page` (default `1`), `per_page` (default `10`). Returns `{items, total, page, per_page, total_pages, suppliers}`.
- `GET /api/batches/<id>` → Returns single batch with computed `reasons`, `good_pct`, `good_class`, or `404`.
- `GET /api/stats` → Accepts `supplier`, `period` (`30d`, `90d`, `year`). Returns KPI totals, `"adulteration": "Not tested"`, `trend`, `suppliers` comparison, `top_defects`, `repeat_alerts`, and `suppliers_list`.
- `GET /api/export.csv` → Streams formula-safe CSV (`daalcheck_history.csv`) matching current `search`, `grade`, `supplier`, `period` filters.

---

## 9. Security, Validation & Error Handling

1. **XSS Prevention:** All dynamic user-supplied strings (`supplier`, `batch_number`, class labels) are escaped via `DaalCheck.escapeHtml()` in `static/js/common.js` before DOM insertion.
2. **CSV Formula Injection Protection:** `_sanitize_csv_cell()` in `app.py` prefixes any cell starting with `=`, `+`, `-`, `@`, `\t`, or `\r` with a leading single quote (`'`) so spreadsheet applications cannot execute formulas.
3. **SQL & Query Safety:** SQLite queries use parameterized `?` placeholders; PostgREST queries sanitize `or()` filter delimiters (`(`, `)`, `,`, `*`).
4. **Upload Hardening:** Extension allowlist (`.jpg`, `.jpeg`, `.png`), Flask `MAX_CONTENT_LENGTH = 15 MB`, and Pillow `Image.verify()` + format check (`JPEG`/`PNG`) to reject disguised non-image files.
5. **Secret Management:** `SUPABASE_SECRET_KEY` resides strictly in server-side `.env` (listed in `.gitignore`), never exposed in HTML or frontend JavaScript.
6. **UI/UX Safeguards:** Double-click submission lock (`isSubmitting` + `disabled` button), friendly empty states on Result/History/Dashboard when no data exists, and fallback SVG hero visual if external CDN image fails.

---

## 10. Verification & Test Results Observed

- **Automated Test Suite (`pytest test_app.py -v`):** **9/9 passed** covering:
  - HTTP `200` on all 6 page routes
  - EXIF orientation transpose (`120×80` orientation `6` → `80×120` RGB)
  - Score calculation, grade thresholds, and largest-defect-first reason ordering
  - Error status codes (`400`, `422`, `503`)
  - End-to-end `/api/analyse` + CSV formula-injection protection
  - 10-per-page pagination and search/grade/supplier filters
  - Repeat-issue alert rule (triggers only on 3 consecutive `>20%` defect batches)
  - Supabase PostgREST routing and `Content-Range` parsing
  - `_nms_boxes` IoU deduplication
- **Live Browser End-to-End Verification (`http://127.0.0.1:5050`):**
  - Verified desktop (`1280×800`) and mobile (`375×812`) navigation, active page highlighting, mobile drawer, Upload preview/error states, live upload + YOLOv8 inference (`64` grains detected on `1200×984` grain crop), Result SVG box alignment (`0` out-of-bounds boxes), legend class filtering, overlay toggle, Save/Share toasts, History row click, CSV download, Dashboard charts/KPIs, and About FAQ toggles with **0 console/JS errors**.

---

## 11. Limitations & Future Scope

- **Current Limitations:**
  - Model `best.pt` has baseline validation `mAP50 = 0.135` and `recall = 0.155`, so dense overlapping heaps or poorly lit photos reduce accuracy; single-layer spreading on a matte/white background improves results.
  - Foreign matter (stones, husk, dust) and chemical adulterants (metanil yellow) are out of scope (`Not tested`).
  - Uploaded images are stored locally in `uploads/` while metadata/detections live in Supabase Postgres (so images only resolve on the host serving `/uploads/`).
- **Future Enhancements:**
  - Retrain/fine-tune YOLOv8 on a larger, multi-lighting annotated dataset (including foreign matter classes) to raise `mAP50` and recall.
  - Add Supabase Storage bucket upload for cloud-accessible sample images and optional user authentication for multi-mandi accounts.
  - Integrate UV/hyperspectral or color-calibrated chemical strip analysis for metanil yellow adulteration detection.
