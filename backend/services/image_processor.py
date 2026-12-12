"""Image validation, preprocessing, preservation, and bounding-box annotation."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

JPEG_MAGIC = b"\xff\xd8\xff"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

CLASS_COLOR_MAP: Dict[str, Tuple[int, int, int]] = {
    "good toor dal": (46, 125, 50),
    "broken toor dal": (249, 168, 37),
    "discoloured toor dal": (180, 83, 9),
    "fungal infected toor dal": (106, 27, 154),
    "infested toor dal": (198, 40, 40),
    "live infestation": (147, 0, 10),
}
DEFAULT_BOX_COLOR = (21, 101, 192)


class ImageValidationError(ValueError):
    """Raised when an uploaded image fails format, size, or integrity validation."""


@dataclass
class ValidatedImage:
    """Validated RGB image paired with original file metadata."""

    image: Image.Image
    raw_bytes: bytes
    original_filename: str
    extension: str
    width: int
    height: int
    mime_type: str


def _detect_magic_format(raw_bytes: bytes) -> str:
    if raw_bytes.startswith(JPEG_MAGIC):
        return "jpeg"
    if raw_bytes.startswith(PNG_MAGIC):
        return "png"
    raise ImageValidationError("Unsupported image content. Only valid JPG/JPEG or PNG files are accepted.")


def validate_and_load_image(
    file_bytes: bytes,
    filename: str,
    max_bytes: int,
    allowed_extensions: Iterable[str] = (".jpg", ".jpeg", ".png"),
) -> ValidatedImage:
    """Validate uploaded bytes and decode into an EXIF-corrected RGB PIL image."""
    if not file_bytes:
        raise ImageValidationError("Uploaded file is empty. Please select a JPG or PNG image.")

    if len(file_bytes) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise ImageValidationError(f"Image exceeds maximum allowed size of {limit_mb} MB.")

    safe_name = Path(filename or "upload.jpg").name
    ext = Path(safe_name).suffix.lower()
    allowed = {e.lower() for e in allowed_extensions}
    if ext not in allowed:
        raise ImageValidationError("Unsupported file extension. Please upload a JPG, JPEG, or PNG image.")

    magic_fmt = _detect_magic_format(file_bytes)
    if magic_fmt == "jpeg" and ext not in {".jpg", ".jpeg"}:
        raise ImageValidationError("File extension does not match JPEG image content.")
    if magic_fmt == "png" and ext != ".png":
        raise ImageValidationError("File extension does not match PNG image content.")

    try:
        with Image.open(io.BytesIO(file_bytes)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(file_bytes)) as raw_img:
            transposed = ImageOps.exif_transpose(raw_img)
            rgb_img = transposed.convert("RGB")
            rgb_img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageValidationError("Uploaded image appears corrupted or unreadable.") from exc

    if rgb_img.width <= 0 or rgb_img.height <= 0:
        raise ImageValidationError("Image dimensions must be greater than zero.")

    mime_type = "image/png" if magic_fmt == "png" else "image/jpeg"
    return ValidatedImage(
        image=rgb_img,
        raw_bytes=file_bytes,
        original_filename=safe_name,
        extension=ext,
        width=rgb_img.width,
        height=rgb_img.height,
        mime_type=mime_type,
    )


def save_original_image(validated: ValidatedImage, originals_dir: Path, file_uuid: str) -> str:
    """Persist the untouched original uploaded bytes to disk and return its relative storage path."""
    originals_dir.mkdir(parents=True, exist_ok=True)
    target_name = f"{file_uuid}{validated.extension}"
    target_path = originals_dir / target_name
    target_path.write_bytes(validated.raw_bytes)
    return f"originals/{target_name}"


def _color_for_class(class_name: str) -> Tuple[int, int, int]:
    key = class_name.strip().lower()
    if key in CLASS_COLOR_MAP:
        return CLASS_COLOR_MAP[key]
    if key.startswith("good"):
        return CLASS_COLOR_MAP["good toor dal"]
    return DEFAULT_BOX_COLOR


def render_and_save_annotated_image(
    image: Image.Image,
    detections: List[Dict[str, object]],
    annotated_dir: Path,
    file_uuid: str,
) -> str:
    """Draw color-coded detection boxes and labels onto a copy of the image and save it."""
    annotated_dir.mkdir(parents=True, exist_ok=True)
    canvas = image.copy()
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    stroke_w = max(2, round(max(canvas.width, canvas.height) / 350))

    for det in detections:
        bbox = det["bbox"]
        class_name = str(det["class_name"])
        confidence = float(det["confidence"])
        x1, y1, x2, y2 = [float(v) for v in bbox]
        color = _color_for_class(class_name)

        draw.rectangle([x1, y1, x2, y2], outline=color, width=stroke_w)
        label = f"{class_name} {confidence * 100:.0f}%"
        text_box = draw.textbbox((x1, max(0.0, y1 - 16)), label, font=font)
        pad = 2
        bg_rect = [
            max(0.0, text_box[0] - pad),
            max(0.0, text_box[1] - pad),
            min(float(canvas.width), text_box[2] + pad),
            min(float(canvas.height), text_box[3] + pad),
        ]
        draw.rectangle(bg_rect, fill=color)
        draw.text((bg_rect[0] + pad, bg_rect[1] + pad), label, fill=(255, 255, 255), font=font)

    target_name = f"{file_uuid}.jpg"
    target_path = annotated_dir / target_name
    canvas.save(target_path, format="JPEG", quality=92)
    return f"annotated/{target_name}"


def preprocess_for_cnn(
    image: Image.Image,
    width: int,
    height: int,
    preprocessing: str,
    color_mode: str = "RGB",
) -> np.ndarray:
    """Resize and normalize an image explicitly according to the configured CNN spec."""
    resized = image.convert("RGB").resize((width, height), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32)

    if color_mode.upper() == "BGR":
        arr = arr[:, :, ::-1]

    mode = preprocessing.strip().lower()
    if mode == "rescale_0_1":
        arr = arr / 255.0
    elif mode == "minus1_to_1":
        arr = (arr / 127.5) - 1.0
    elif mode == "imagenet":
        arr = arr / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        if color_mode.upper() == "BGR":
            mean = mean[::-1]
            std = std[::-1]
        arr = (arr - mean) / std
    elif mode == "raw_0_255":
        pass
    else:
        raise ValueError(
            f"Unsupported CNN_PREPROCESSING mode '{preprocessing}'. "
            "Supported modes: rescale_0_1, minus1_to_1, imagenet, raw_0_255."
        )

    return arr
