# DaalCheck — Toor Dal Quality Prediction Using ML Techniques

A simple full-stack Flask + SQLite + YOLOv8 web application that inspects Toor Dal photos, detects and counts grains by condition, calculates a demo quality score and grade, and tracks batch history and supplier analytics.

---

## Project Structure

```text
toor_dal_project/
├── app.py                  # Flask page routes, REST APIs, CSV export, error handlers
├── detector.py             # YOLOv8 model loader, EXIF/RGB preprocessing, scoring logic
├── database.py             # SQLite setup, batch CRUD, filters, pagination, dashboard stats
├── requirements.txt        # Python dependencies (Flask, Ultralytics, Pillow)
├── model/
│   └── best.pt             # Place your trained YOLOv8 weights here
├── static/
│   ├── sample.jpg          # Optional sample image for "Use Sample Image"
│   └── js/
│       ├── common.js       # Shared navigation, mobile drawer, HTML escaping
│       ├── home.js         # Landing page script
│       ├── upload.js       # Upload, camera, drag/drop, rectangle crop, /api/analyse
│       ├── result.js       # Aligned bounding boxes, score gauge, donut, print PDF
│       ├── history.js      # Search, filters, pagination, CSV export
│       ├── dashboard.js    # KPIs, trend chart, grade donut, supplier comparison, alerts
│       └── about.js        # FAQ accordion toggle
├── templates/              # 6 HTML templates
└── uploads/                # Saved EXIF-corrected uploaded photos
```

---

## Setup & How to Run

1. **Install dependencies**:
   ```powershell
   cd c:\Users\Lenovo\Downloads\toor_dal_project\toor_dal_project
   pip install -r requirements.txt
   ```
2. **Connect Supabase Postgres**:
   - Your Supabase project **DaalCheck** (`https://csqpxtwqcyfucdnlyppq.supabase.co`) already has the `public.batches` table, indexes, and Row Level Security configured.
   - Open your Supabase Dashboard → **DaalCheck** → **Project Settings** → **API Keys**, copy your **Secret key** (`sb_secret_...`), and paste it into `.env`:
     ```env
     SUPABASE_URL=https://csqpxtwqcyfucdnlyppq.supabase.co
     SUPABASE_SECRET_KEY=sb_secret_your_key_here
     ```
   - *(If `SUPABASE_SECRET_KEY` is left empty, the app automatically falls back to local `daalcheck.db` SQLite so it still works offline.)*
   - Check `http://127.0.0.1:5000/api/health` (or `5050`) — `"database": "supabase"` confirms live Supabase connectivity.
3. **Add your trained YOLOv8 model**:
   - Place your trained weights file at `model/best.pt`.
   - The app reads `model.names` dynamically at runtime (it expects one class starting with `Good`, e.g. `Good`, `Broken`, `Discoloured`, `Fungal Infected`, `Infested`, `Live Infestation`).
4. **(Optional) Add a sample image**:
   - Place a sample photo at `static/sample.jpg` to enable the **Use Sample Image** button on the Upload page.
5. **Start the Flask server**:
   ```powershell
   python app.py
   ```
6. Open `http://127.0.0.1:5000` in your browser (or `$env:PORT=5050; python app.py` if port 5000 is reserved on Windows).

---

## API Endpoints

- `POST /api/analyse` — Accepts a JPG/PNG image (up to 15 MB) + optional batch metadata, runs YOLOv8 (`conf=0.25`, `imgsz=960`, `max_det=1000`), saves to SQLite `batches`, and returns `{ "id": <new_id>, "batch": ... }`.
- `GET /api/batches` — Lists batches with `search`, `grade`, `supplier`, `period`, `page`, and `per_page=10`.
- `GET /api/batches/<id>` — Returns one batch result with computed plain-English reasons.
- `GET /api/stats` — Returns dashboard KPIs, score trend, grade distribution, supplier comparison, top defects, and repeat-issue alerts (`supplier`, `period`).
- `GET /api/export.csv` — Downloads the filtered inspection history as a formula-safe CSV file.

---

## Demo Scoring Rules

- **Score**: `round(good_detections / all_detections * 100)`
- **Grades**:
  - **Premium**: `90` or more
  - **Standard**: `70` to `89`
  - **Low**: below `70`
- **Defect %**: `100 - Score`
- **Foreign Matter & Adulteration**: Not included in this version (always shown as `Not tested`).
- **Repeat Issue Alert**: Triggered only when a supplier's latest 3 batches each have `> 20%` defects.
