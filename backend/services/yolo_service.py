"""Independent YOLOv8 object detection service for Toor Dal defects."""

from __future__ import annotations

import importlib.util
import logging
import threading
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image

from backend.config import EXPECTED_YOLO_CLASSES, Settings

logger = logging.getLogger("daalcheck.yolo")


class YoloUnavailableError(RuntimeError):
    """Raised when YOLOv8 weights or ultralytics runtime are unavailable."""


class YOLOService:
    """Loads and executes the trained YOLOv8 (best.pt) detector independently."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._model: Any = None
        self._loaded_path: Path | None = None

    def get_status(self) -> Dict[str, object]:
        """Inspect readiness of YOLOv8 weights and ultralytics runtime without fabricating success."""
        model_path = self.settings.yolo_model_path
        file_exists = model_path.is_file()
        runtime_available = importlib.util.find_spec("ultralytics") is not None

        missing: List[str] = []
        if not file_exists:
            missing.append(f"YOLOv8 weights file missing at '{model_path}'")
        if not runtime_available:
            missing.append("Python package 'ultralytics' is not installed")

        return {
            "ready": file_exists and runtime_available,
            "model_path": str(model_path),
            "file_exists": file_exists,
            "runtime_available": runtime_available,
            "missing_requirements": missing,
            "details": {
                "expected_categories": EXPECTED_YOLO_CLASSES,
                "confidence_threshold": self.settings.yolo_confidence,
                "imgsz": self.settings.yolo_imgsz,
                "max_det": self.settings.yolo_max_det,
            },
        }

    def _ensure_loaded(self) -> Any:
        status = self.get_status()
        if not status["ready"]:
            raise YoloUnavailableError("; ".join(status["missing_requirements"]))

        with self._lock:
            if self._model is None or self._loaded_path != self.settings.yolo_model_path:
                from ultralytics import YOLO

                logger.info("Loading YOLOv8 weights from %s", self.settings.yolo_model_path)
                self._model = YOLO(str(self.settings.yolo_model_path))
                self._loaded_path = self.settings.yolo_model_path
        return self._model

    def predict(self, image: Image.Image) -> Dict[str, object]:
        """Run YOLOv8 object detection on an RGB PIL image and return structured results."""
        model = self._ensure_loaded()
        result = model(
            image,
            conf=self.settings.yolo_confidence,
            imgsz=self.settings.yolo_imgsz,
            max_det=self.settings.yolo_max_det,
            verbose=False,
        )[0]

        names = result.names
        cls_list = result.boxes.cls.tolist() if result.boxes is not None else []
        conf_list = result.boxes.conf.tolist() if result.boxes is not None else []
        xyxy_list = result.boxes.xyxy.tolist() if result.boxes is not None else []

        detections: List[Dict[str, object]] = []
        conf_by_class: Dict[str, List[float]] = {}

        for cls_raw, conf_raw, xyxy in zip(cls_list, conf_list, xyxy_list):
            class_id = int(cls_raw)
            class_name = str(names[class_id]) if isinstance(names, dict) else str(names[class_id])
            confidence = round(float(conf_raw), 4)
            bbox = [round(float(coord), 2) for coord in xyxy]
            detections.append(
                {
                    "class_id": class_id,
                    "class_name": class_name,
                    "confidence": confidence,
                    "bbox": bbox,
                }
            )
            conf_by_class.setdefault(class_name, []).append(confidence)

        counts = dict(Counter(str(d["class_name"]) for d in detections))
        class_avg_confidence = {
            cls_name: round(sum(scores) / len(scores), 4)
            for cls_name, scores in conf_by_class.items()
        }
        good_count = sum(
            count for cls_name, count in counts.items() if cls_name.strip().lower().startswith("good")
        )
        total = len(detections)
        defect_count = total - good_count
        avg_confidence = (
            round(sum(float(d["confidence"]) for d in detections) / total, 4) if total > 0 else None
        )

        return {
            "model_name": self.settings.yolo_model_path.name,
            "total_detections": total,
            "good_count": good_count,
            "defect_count": defect_count,
            "avg_confidence": avg_confidence,
            "counts": counts,
            "class_avg_confidence": class_avg_confidence,
            "detections": detections,
        }
