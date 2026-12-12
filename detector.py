"""
detector.py — YOLOv8 model loader, image preprocessing, grain prediction, and demo scoring.
Never hardcodes class names; always reads model.names from model/best.pt at runtime.
"""

import io
import os
from PIL import Image, ImageOps, UnidentifiedImageError

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODEL_PATH = os.path.join(BASE_DIR, "model", "best.pt")
DEFAULT_CLASSIFIER_PATH = os.path.join(BASE_DIR, "model", "sample_classifier.pt")

# Cached model instances so weights are loaded only once
_model = None
_model_path_loaded = None
_classifier_bundle = None
_classifier_path_loaded = None


class ModelMissingError(Exception):
    """Raised when model/best.pt is not found or ultralytics is unavailable."""


class ModelConfigError(Exception):
    """Raised when the loaded model has no class name starting with 'Good'."""


class InvalidImageError(Exception):
    """Raised when an uploaded file is unreadable or not a valid JPG/PNG image."""


class NoGrainsDetectedError(Exception):
    """Raised when the model finds 0 grains in the image."""


def get_model(model_path=None):
    """Load and cache the Ultralytics YOLOv8 model once."""
    global _model, _model_path_loaded

    target_path = model_path or DEFAULT_MODEL_PATH
    if _model is not None and _model_path_loaded == target_path:
        return _model

    if not os.path.isfile(target_path):
        raise ModelMissingError(
            "Model file model/best.pt is missing. Please place your trained best.pt inside the model/ folder."
        )

    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise ModelMissingError(
            "The 'ultralytics' package is not installed. Run: pip install ultralytics"
        ) from exc

    loaded = YOLO(target_path)
    class_names = _extract_class_names(loaded)
    if not any(name.strip().lower().startswith("good") for name in class_names):
        raise ModelConfigError(
            f"Loaded model classes {class_names} do not contain any class starting with 'Good'."
        )

    _model = loaded
    _model_path_loaded = target_path
    return _model


def _extract_class_names(model):
    """Extract ordered class names from model.names (supports dict or list)."""
    names = getattr(model, "names", None)
    if isinstance(names, dict):
        return [str(names[k]) for k in sorted(names.keys())]
    if isinstance(names, (list, tuple)):
        return [str(n) for n in names]
    return []


def preprocess_image(image_bytes):
    """
    Validate image bytes, fix EXIF orientation, and convert to RGB.
    Returns (pil_image, width, height).
    """
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(image_bytes)) as img:
            img_format = (img.format or "").upper()
            if img_format not in ("JPEG", "PNG"):
                raise InvalidImageError("Only JPG and PNG images are allowed.")
            fixed = ImageOps.exif_transpose(img)
            rgb_img = fixed.convert("RGB")
            width, height = rgb_img.size
            return rgb_img, width, height
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError("The uploaded file is not a valid JPG or PNG image.") from exc


def _resolve_class_name(raw_names, idx):
    if isinstance(raw_names, dict):
        return str(raw_names.get(idx, f"Class {idx}"))
    if isinstance(raw_names, (list, tuple)) and 0 <= idx < len(raw_names):
        return str(raw_names[idx])
    return f"Class {idx}"


def _run_single_predict(model, pil_img, conf=0.25, imgsz=960, offset_x=0, offset_y=0, scale_x=1.0, scale_y=1.0):
    """Run YOLO.predict on one image/crop and map box coords back to original image space."""
    results = model.predict(
        source=pil_img,
        conf=conf,
        imgsz=imgsz,
        max_det=1000,
        verbose=False,
    )
    boxes = []
    if results:
        result = results[0]
        raw_names = getattr(model, "names", {})
        if result.boxes is not None and len(result.boxes) > 0:
            xyxy_list = result.boxes.xyxy.tolist()
            cls_list = result.boxes.cls.tolist()
            conf_list = result.boxes.conf.tolist()
            for coords, cls_idx, cnf in zip(xyxy_list, cls_list, conf_list):
                cls_name = _resolve_class_name(raw_names, int(cls_idx))
                x1, y1, x2, y2 = [float(v) for v in coords]
                boxes.append(
                    {
                        "class": cls_name,
                        "confidence": round(float(cnf), 4),
                        "x1": round((x1 + offset_x) * scale_x, 1),
                        "y1": round((y1 + offset_y) * scale_y, 1),
                        "x2": round((x2 + offset_x) * scale_x, 1),
                        "y2": round((y2 + offset_y) * scale_y, 1),
                    }
                )
    return boxes


def _box_iou(a, b):
    """Compute Intersection-over-Union between two bounding-box dicts."""
    ix1 = max(a["x1"], b["x1"])
    iy1 = max(a["y1"], b["y1"])
    ix2 = min(a["x2"], b["x2"])
    iy2 = min(a["y2"], b["y2"])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, a["x2"] - a["x1"]) * max(0.0, a["y2"] - a["y1"])
    area_b = max(0.0, b["x2"] - b["x1"]) * max(0.0, b["y2"] - b["y1"])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def _nms_boxes(boxes, iou_threshold=0.45):
    """Deduplicate overlapping detections across tiles, keeping highest confidence first."""
    ordered = sorted(boxes, key=lambda b: b["confidence"], reverse=True)
    kept = []
    for candidate in ordered:
        if all(_box_iou(candidate, existing) < iou_threshold for existing in kept):
            kept.append(candidate)
    return kept[:1000]


def _run_tiled_predict(model, pil_image, conf=0.25, imgsz=960, scale_x=1.0, scale_y=1.0):
    """Run 5 overlapping zoomed crops (4 corners + center) for wide/zoomed-out photos."""
    w, h = pil_image.size
    tw = max(1, int(w * 0.6))
    th = max(1, int(h * 0.6))
    cx1 = max(0, int(w * 0.2))
    cy1 = max(0, int(h * 0.2))
    cx2 = min(w, int(w * 0.8))
    cy2 = min(h, int(h * 0.8))

    regions = [
        (0, 0, tw, th),
        (max(0, w - tw), 0, w, th),
        (0, max(0, h - th), tw, h),
        (max(0, w - tw), max(0, h - th), w, h),
        (cx1, cy1, cx2, cy2),
    ]
    all_boxes = []
    for (x0, y0, x1, y1) in regions:
        crop = pil_image.crop((x0, y0, x1, y1))
        all_boxes.extend(
            _run_single_predict(
                model,
                crop,
                conf=conf,
                imgsz=imgsz,
                offset_x=x0,
                offset_y=y0,
                scale_x=scale_x,
                scale_y=scale_y,
            )
        )
    return _nms_boxes(all_boxes, iou_threshold=0.45)


def _predict_downscaled(model, pil_image, max_dim, conf=0.05, imgsz=960):
    """Downscale high-res images smoothly with LANCZOS and map box coords back to original."""
    orig_w, orig_h = pil_image.size
    if max(orig_w, orig_h) <= max_dim:
        return _run_single_predict(model, pil_image, conf=conf, imgsz=imgsz)

    resized = pil_image.copy()
    resized.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    rw, rh = resized.size
    scale_x = orig_w / rw
    scale_y = orig_h / rh
    return _run_single_predict(model, resized, conf=conf, imgsz=imgsz, scale_x=scale_x, scale_y=scale_y)


def predict_grains(pil_image, model_path=None):
    """
    Run YOLOv8 inference on an RGB Pillow image.
    Starts with the standard pass (conf=0.25, imgsz=960, max_det=1000).
    Automatically recovers missed grains on wide, zoomed-out, or shadowed phone photos
    using overlapping zoomed tiles, LANCZOS scaling, and lower confidence passes + NMS.
    """
    model = get_model(model_path=model_path)
    class_names = _extract_class_names(model)
    counts = {name: 0 for name in class_names}
    orig_w, orig_h = pil_image.size

    # Pass 1: standard full-frame detection (conf=0.25, imgsz=960)
    boxes_out = _run_single_predict(model, pil_image, conf=0.25, imgsz=960)
    p1_n = len(boxes_out)

    # Pass 2: if < 12 grains found at conf=0.25, merge 5 overlapping zoomed crops
    if len(boxes_out) < 12:
        tiled_25 = _run_tiled_predict(model, pil_image, conf=0.25, imgsz=960)
        boxes_out = _nms_boxes(boxes_out + tiled_25, iou_threshold=0.45)
    p2_n = len(boxes_out)

    # Pass 3: if < 20 grains found, run conf=0.10 (full-frame + zoomed crops if needed)
    if len(boxes_out) < 20:
        full_10 = _run_single_predict(model, pil_image, conf=0.10, imgsz=960)
        if len(full_10) < 15:
            tiled_10 = _run_tiled_predict(model, pil_image, conf=0.10, imgsz=960)
            full_10 = _nms_boxes(full_10 + tiled_10, iou_threshold=0.45)
        boxes_out = _nms_boxes(boxes_out + full_10, iou_threshold=0.45)
    p3_n = len(boxes_out)

    # Pass 4: deep recovery for high-res/shadowed phone photos (conf=0.05 + LANCZOS/640)
    if len(boxes_out) < 10:
        candidates = list(boxes_out)
        candidates.extend(_predict_downscaled(model, pil_image, 960, conf=0.05, imgsz=960))
        candidates.extend(_predict_downscaled(model, pil_image, 640, conf=0.05, imgsz=640))
        if len(candidates) < 10:
            candidates.extend(_run_tiled_predict(model, pil_image, conf=0.06, imgsz=960))
        boxes_out = _nms_boxes(candidates, iou_threshold=0.45)
    p4_n = len(boxes_out)

    for box in boxes_out:
        cls_name = box["class"]
        counts[cls_name] = counts.get(cls_name, 0) + 1

    total = len(boxes_out)
    print(
        f"[detector] size={orig_w}x{orig_h} p1={p1_n} p2={p2_n} p3={p3_n} p4={p4_n} final={total}",
        flush=True,
    )
    return {
        "boxes": boxes_out,
        "counts": counts,
        "total": total,
        "width": orig_w,
        "height": orig_h,
        "classes": class_names,
    }


def compute_quality_metrics(counts, total):
    """
    Calculate demo quality score, grade, defect %, and plain-English reasons.
    - Score = round(good_detections / all_detections * 100)
    - Premium >= 90, Standard 70..89, Low < 70
    - Defect % = 100 - score
    """
    if total <= 0:
        raise NoGrainsDetectedError(
            "No grains were detected in this photo. Try cropping closer to the grains using the Crop button, or take a brighter photo on a plain background."
        )

    good_class = next(
        (name for name in counts.keys() if name.strip().lower().startswith("good")),
        None,
    )
    if good_class is None:
        raise ModelConfigError("No class starting with 'Good' found in model counts.")

    good_count = int(counts.get(good_class, 0))
    score = max(0, min(100, round((good_count / total) * 100)))
    defect_pct = 100 - score

    if score >= 90:
        grade = "Premium"
    elif score >= 70:
        grade = "Standard"
    else:
        grade = "Low"

    good_pct = round((good_count / total) * 100, 1)
    reasons = []
    if grade == "Premium":
        reasons.append(
            f"{good_pct}% {good_class} detected ({score}/100 meets the 90+ Premium threshold)."
        )
    elif grade == "Standard":
        diff = 90 - score
        reasons.append(
            f"{good_pct}% {good_class} detected ({diff} point{'s' if diff != 1 else ''} below the 90+ Premium threshold)."
        )
    else:
        reasons.append(
            f"Only {good_pct}% {good_class} detected (below the 70 Standard threshold)."
        )

    # Sort defect classes largest first
    defects = [
        (cls_name, int(cnt))
        for cls_name, cnt in counts.items()
        if cls_name != good_class and int(cnt) > 0
    ]
    defects.sort(key=lambda item: item[1], reverse=True)

    for cls_name, cnt in defects:
        pct = round((cnt / total) * 100, 1)
        reasons.append(f"{cls_name} makes up {pct}% of the sample ({cnt} of {total} grains).")

    reasons.append("Foreign matter and adulteration checks are not tested in this version.")

    return {
        "good_class": good_class,
        "good_count": good_count,
        "good_pct": good_pct,
        "score": score,
        "defect_pct": defect_pct,
        "grade": grade,
        "reasons": reasons,
    }


def get_classifier(classifier_path=None):
    """Load and cache the multi-label CSV condition classifier (MobileNetV3-Small) if present."""
    global _classifier_bundle, _classifier_path_loaded

    target_path = classifier_path or DEFAULT_CLASSIFIER_PATH
    if _classifier_bundle is not None and _classifier_path_loaded == target_path:
        return _classifier_bundle
    if not os.path.isfile(target_path):
        return None

    import torch
    import torch.nn as nn
    from torchvision import models, transforms

    ckpt = torch.load(target_path, map_location="cpu", weights_only=False)
    classes = list(ckpt["classes"])
    img_size = int(ckpt.get("img_size", 224))

    net = models.mobilenet_v3_small(weights=None)
    in_features = net.classifier[3].in_features
    net.classifier[3] = nn.Linear(in_features, len(classes))
    net.load_state_dict(ckpt["state_dict"])
    net.eval()

    tfm = transforms.Compose(
        [
            transforms.Resize((img_size, img_size)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ]
    )

    _classifier_bundle = {
        "model": net,
        "classes": classes,
        "transform": tfm,
        "arch": ckpt.get("arch", "mobilenet_v3_small"),
    }
    _classifier_path_loaded = target_path
    return _classifier_bundle


def predict_sample_conditions(pil_image, classifier_path=None):
    """
    Run image-level multi-label condition prediction from the CSV-trained model.
    Returns {} if sample_classifier.pt is not present.
    """
    bundle = get_classifier(classifier_path=classifier_path)
    if bundle is None:
        return {}

    import torch

    tensor = bundle["transform"](pil_image).unsqueeze(0)
    with torch.no_grad():
        probs = torch.sigmoid(bundle["model"](tensor))[0].tolist()

    probabilities = {
        cls_name: round(float(p) * 100.0, 1)
        for cls_name, p in zip(bundle["classes"], probs)
    }
    detected = [
        cls_name
        for cls_name, pct in probabilities.items()
        if pct >= 50.0
    ]
    return {
        "arch": bundle["arch"],
        "classes": bundle["classes"],
        "probabilities": probabilities,
        "detected": detected,
    }
