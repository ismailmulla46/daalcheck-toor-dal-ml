"""Shared pytest fixtures for DaalCheck backend, ML services, and API tests."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Tuple

import pytest
import torch
import torch.nn as nn
from fastapi.testclient import TestClient
from PIL import Image

from app import create_app
from backend.config import BASE_DIR, Settings


def make_image_bytes(fmt: str = "JPEG", size: Tuple[int, int] = (160, 120), mode: str = "RGB") -> bytes:
    """Create valid in-memory image bytes for tests."""
    img = Image.new(mode, size, color=(212, 165, 62))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class _TinyTorchCNN(nn.Module):
    """Minimal deterministic TorchScript-compatible CNN used strictly in unit tests."""

    def __init__(self, num_classes: int = 3) -> None:
        super().__init__()
        self.pool = nn.AdaptiveAvgPool2d((1, 1))
        self.fc = nn.Linear(3, num_classes)
        with torch.no_grad():
            self.fc.weight.zero_()
            self.fc.bias.copy_(torch.tensor([2.5, 0.2, -1.0][:num_classes]))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        pooled = self.pool(x).flatten(1)
        return self.fc(pooled)


def export_tiny_torchscript_cnn(target_path: Path, num_classes: int = 3) -> Path:
    """Save a small scripted PyTorch CNN to disk for real PyTorch inference tests."""
    model = _TinyTorchCNN(num_classes=num_classes)
    model.eval()
    scripted = torch.jit.script(model)
    scripted.save(str(target_path))
    return target_path


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Isolated settings pointing DB, uploads, and logs to a temporary directory."""
    uploads = tmp_path / "uploads"
    settings = Settings(
        base_dir=BASE_DIR,
        database_url=f"sqlite:///{(tmp_path / 'test_daal.db').as_posix()}",
        uploads_dir=uploads,
        originals_dir=uploads / "originals",
        annotated_dir=uploads / "annotated",
        logs_dir=tmp_path / "logs",
        yolo_model_path=tmp_path / "model" / "best.pt",
        max_upload_mb=1,
    )
    settings.ensure_directories()
    return settings


@pytest.fixture()
def client(test_settings: Settings) -> TestClient:
    """FastAPI TestClient backed by an isolated test database and upload directory."""
    application = create_app(test_settings)
    with TestClient(application) as tc:
        yield tc
