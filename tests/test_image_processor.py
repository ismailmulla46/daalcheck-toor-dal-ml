"""Unit tests for image validation, preservation, annotation, and CNN preprocessing."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.services.image_processor import (
    ImageValidationError,
    preprocess_for_cnn,
    render_and_save_annotated_image,
    save_original_image,
    validate_and_load_image,
)
from tests.conftest import make_image_bytes


def test_validate_valid_jpeg_and_png() -> None:
    jpg_bytes = make_image_bytes("JPEG", (200, 150))
    res_jpg = validate_and_load_image(jpg_bytes, "sample.jpg", max_bytes=1024 * 1024)
    assert res_jpg.width == 200
    assert res_jpg.height == 150
    assert res_jpg.image.mode == "RGB"

    png_bytes = make_image_bytes("PNG", (120, 90), mode="RGBA")
    res_png = validate_and_load_image(png_bytes, "sample.PNG", max_bytes=1024 * 1024)
    assert res_png.extension == ".png"
    assert res_png.image.mode == "RGB"


def test_reject_invalid_empty_oversized_corrupted_and_spoofed() -> None:
    with pytest.raises(ImageValidationError, match="empty"):
        validate_and_load_image(b"", "empty.jpg", max_bytes=1024)

    with pytest.raises(ImageValidationError, match="maximum allowed size"):
        validate_and_load_image(make_image_bytes("JPEG"), "big.jpg", max_bytes=10)

    with pytest.raises(ImageValidationError, match="Unsupported file extension"):
        validate_and_load_image(make_image_bytes("JPEG"), "doc.txt", max_bytes=1024 * 1024)

    with pytest.raises(ImageValidationError, match="extension does not match"):
        validate_and_load_image(make_image_bytes("PNG"), "wrong.jpg", max_bytes=1024 * 1024)

    with pytest.raises(ImageValidationError, match="corrupted"):
        validate_and_load_image(b"\xff\xd8\xff\xe0corrupted-bytes", "broken.jpg", max_bytes=1024 * 1024)


def test_save_original_and_annotated_separately(tmp_path: Path) -> None:
    raw = make_image_bytes("PNG", (240, 180))
    validated = validate_and_load_image(raw, "dal.png", max_bytes=1024 * 1024)

    orig_rel = save_original_image(validated, tmp_path / "originals", "abc123")
    ann_rel = render_and_save_annotated_image(
        validated.image,
        [
            {"class_name": "Good Toor Dal", "confidence": 0.94, "bbox": [10, 10, 80, 70]},
            {"class_name": "Broken Toor Dal", "confidence": 0.81, "bbox": [100, 30, 160, 90]},
        ],
        tmp_path / "annotated",
        "abc123",
    )

    assert orig_rel == "originals/abc123.png"
    assert ann_rel == "annotated/abc123.jpg"
    assert (tmp_path / orig_rel).read_bytes() == raw
    with Image.open(tmp_path / ann_rel) as ann_img:
        assert ann_img.size == (240, 180)


def test_preprocess_for_cnn_modes() -> None:
    img = Image.new("RGB", (100, 80), color=(255, 128, 0))
    arr_01 = preprocess_for_cnn(img, 64, 64, "rescale_0_1", "RGB")
    assert arr_01.shape == (64, 64, 3)
    assert np.isclose(arr_01[0, 0, 0], 1.0)
    assert np.isclose(arr_01[0, 0, 2], 0.0)

    arr_bgr = preprocess_for_cnn(img, 32, 32, "raw_0_255", "BGR")
    assert arr_bgr[0, 0, 0] == 0.0
    assert arr_bgr[0, 0, 2] == 255.0

    arr_m1 = preprocess_for_cnn(img, 32, 32, "minus1_to_1", "RGB")
    assert np.isclose(arr_m1[0, 0, 0], 1.0)
    assert np.isclose(arr_m1[0, 0, 2], -1.0)

    arr_imgnet = preprocess_for_cnn(img, 32, 32, "imagenet", "RGB")
    assert arr_imgnet.dtype == np.float32
