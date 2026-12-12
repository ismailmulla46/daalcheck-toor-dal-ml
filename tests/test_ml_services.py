"""Tests for independent YOLOv8 and CNN model services."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from backend.config import Settings
from backend.services.cnn_service import CNNConfigurationError, CNNService
from backend.services.yolo_service import YOLOService, YoloUnavailableError
from tests.conftest import export_tiny_torchscript_cnn


def test_yolo_reports_missing_requirements_honestly(test_settings: Settings) -> None:
    svc = YOLOService(test_settings)
    status = svc.get_status()
    assert status["ready"] is False
    assert status["file_exists"] is False
    assert any("best.pt" in msg for msg in status["missing_requirements"])

    with pytest.raises(YoloUnavailableError):
        svc.predict(Image.new("RGB", (64, 64)))


def test_cnn_refuses_to_guess_missing_specs(test_settings: Settings) -> None:
    svc = CNNService(test_settings)
    status = svc.get_status()
    assert status["ready"] is False
    missing_text = " ".join(status["missing_requirements"])
    assert "CNN_MODEL_PATH" in missing_text
    assert "CNN_FRAMEWORK" in missing_text
    assert "CNN_INPUT_WIDTH" in missing_text
    assert "CNN_CLASSES" in missing_text
    assert "CNN_PREPROCESSING" in missing_text

    with pytest.raises(CNNConfigurationError):
        svc.predict(Image.new("RGB", (64, 64)))


def test_cnn_real_pytorch_single_label_and_multilabel(tmp_path: Path, test_settings: Settings) -> None:
    model_file = export_tiny_torchscript_cnn(tmp_path / "cnn_ts.pt", num_classes=3)

    # Single-label softmax mode
    cfg_single = Settings(
        **{
            **test_settings.__dict__,
            "cnn_model_path": model_file,
            "cnn_framework": "pytorch",
            "cnn_architecture": "torchscript",
            "cnn_input_width": 64,
            "cnn_input_height": 64,
            "cnn_classes": ["Healthy", "Broken", "Fungal"],
            "cnn_threshold": 0.5,
            "cnn_multilabel": False,
            "cnn_preprocessing": "rescale_0_1",
            "cnn_color_mode": "RGB",
        }
    )
    svc_single = CNNService(cfg_single)
    assert svc_single.get_status()["ready"] is True
    out_single = svc_single.predict(Image.new("RGB", (128, 96), color=(200, 160, 50)))
    assert out_single["status"] == "completed"
    assert out_single["is_multilabel"] is False
    assert out_single["predicted_classes"] == ["Healthy"]
    assert abs(sum(out_single["probabilities"].values()) - 1.0) < 0.01

    # Multi-label sigmoid mode (logits [2.5, 0.2, -1.0] -> sigmoids ~[0.924, 0.550, 0.269])
    cfg_multi = Settings(**{**cfg_single.__dict__, "cnn_multilabel": True, "cnn_threshold": 0.5})
    svc_multi = CNNService(cfg_multi)
    out_multi = svc_multi.predict(Image.new("RGB", (128, 96), color=(200, 160, 50)))
    assert out_multi["is_multilabel"] is True
    assert out_multi["predicted_classes"] == ["Healthy", "Broken"]
