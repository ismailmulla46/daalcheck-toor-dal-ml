"""Combined dual-model inspection pipeline orchestrator."""

from __future__ import annotations

import logging
import uuid
from datetime import date
from typing import Dict, Optional, Tuple

from sqlalchemy.orm import Session

from backend.config import Settings
from backend.schemas import PredictionOut
from backend.services.cnn_service import CNNConfigurationError, CNNService
from backend.services.image_processor import (
    render_and_save_annotated_image,
    save_original_image,
    validate_and_load_image,
)
from backend.services.repository import create_prediction, serialize_prediction
from backend.services.yolo_service import YOLOService, YoloUnavailableError

logger = logging.getLogger("daalcheck.pipeline")

ASSESSMENT_BASIS = (
    "Percentage of Good Toor Dal grains detected by YOLOv8 "
    "(Premium >= 90%, Standard 70-89%, Low < 70%). "
    "CNN classification is executed and reported independently."
)


class NoDetectionsError(ValueError):
    """Raised when YOLOv8 detects zero Toor Dal grains in the uploaded image."""


def compute_quality_assessment(good_count: int, total_detections: int) -> Tuple[Optional[float], str]:
    """Compute transparent quality score and grade from YOLOv8 grain counts."""
    if total_detections <= 0:
        return None, "Undetermined"
    score = round(100.0 * good_count / total_detections, 2)
    if score >= 90.0:
        grade = "Premium"
    elif score >= 70.0:
        grade = "Standard"
    else:
        grade = "Low"
    return score, grade


class PredictionPipeline:
    """Executes validation, independent YOLOv8 & CNN models, persistence, and response assembly."""

    def __init__(self, settings: Settings, yolo_service: YOLOService, cnn_service: CNNService) -> None:
        self.settings = settings
        self.yolo_service = yolo_service
        self.cnn_service = cnn_service

    def ensure_models_ready(self) -> None:
        """Verify required ML models are loaded/configured before processing uploads."""
        yolo_status = self.yolo_service.get_status()
        cnn_status = self.cnn_service.get_status()

        if not yolo_status["ready"]:
            raise YoloUnavailableError("; ".join(yolo_status["missing_requirements"]))

        if self.settings.require_both_models and not cnn_status["ready"]:
            raise CNNConfigurationError("; ".join(cnn_status["missing_requirements"]))

    def run_combined_prediction(
        self,
        session: Session,
        *,
        file_bytes: bytes,
        filename: str,
        supplier: Optional[str] = None,
        batch: Optional[str] = None,
        weight: Optional[float] = None,
        inspection_date: Optional[date] = None,
    ) -> PredictionOut:
        """Validate image, run YOLOv8 and CNN independently, store results, and return combined output."""
        validated = validate_and_load_image(
            file_bytes=file_bytes,
            filename=filename,
            max_bytes=self.settings.max_upload_bytes,
            allowed_extensions=self.settings.allowed_extensions,
        )

        self.ensure_models_ready()

        # Execute YOLOv8 independently
        yolo_result: Dict[str, object] = self.yolo_service.predict(validated.image)
        if int(yolo_result["total_detections"]) == 0:
            raise NoDetectionsError("No Toor Dal grains were detected. Please upload a clearer, closer top-down photo.")

        # Execute CNN independently on the exact same validated image
        cnn_status = self.cnn_service.get_status()
        if cnn_status["ready"]:
            cnn_result: Dict[str, object] = self.cnn_service.predict(validated.image)
        else:
            cnn_result = {
                "status": "not_configured",
                "model_name": None,
                "is_multilabel": self.settings.cnn_multilabel,
                "threshold": self.settings.cnn_threshold,
                "predicted_classes": [],
                "probabilities": {},
                "scores": [],
                "error_detail": "; ".join(cnn_status["missing_requirements"]),
            }

        pred_uuid = uuid.uuid4().hex
        original_rel = save_original_image(validated, self.settings.originals_dir, pred_uuid)
        annotated_rel = render_and_save_annotated_image(
            validated.image,
            list(yolo_result["detections"]),
            self.settings.annotated_dir,
            pred_uuid,
        )

        quality_score, quality_grade = compute_quality_assessment(
            good_count=int(yolo_result["good_count"]),
            total_detections=int(yolo_result["total_detections"]),
        )

        clean_supplier = (supplier or "").strip() or "Unknown"
        clean_batch = (batch or "").strip() or f"TD-{pred_uuid[:6].upper()}"
        clean_date = inspection_date or date.today()

        record = create_prediction(
            session,
            prediction_uuid=pred_uuid,
            batch_code=clean_batch,
            supplier_name=clean_supplier,
            sample_weight_g=weight,
            inspection_date=clean_date,
            original_filename=validated.original_filename,
            original_image_path=original_rel,
            annotated_image_path=annotated_rel,
            image_width=validated.width,
            image_height=validated.height,
            yolo_result=yolo_result,
            cnn_result=cnn_result,
            quality_score=quality_score,
            quality_grade=quality_grade,
            assessment_basis=ASSESSMENT_BASIS,
        )

        logger.info(
            "Saved prediction id=%s batch=%s detections=%s score=%s cnn_status=%s",
            record.id,
            record.batch_code,
            record.total_detections,
            record.quality_score,
            record.cnn_status,
        )
        return serialize_prediction(record)
