"""Pydantic schemas for request validation and structured API responses."""

from __future__ import annotations

from datetime import date, datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class DetectionBoxOut(BaseModel):
    """Single YOLOv8 bounding box detection."""

    class_id: int
    class_name: str
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: List[float] = Field(min_length=4, max_length=4)


class YoloResultOut(BaseModel):
    """Independent YOLOv8 object detection output."""

    model_name: str
    total_detections: int
    good_count: int
    defect_count: int
    avg_confidence: Optional[float] = None
    counts: Dict[str, int]
    class_avg_confidence: Dict[str, float]
    detections: List[DetectionBoxOut]
    annotated_image_url: Optional[str] = None


class CnnClassScoreOut(BaseModel):
    """Probability for a single CNN output class."""

    class_name: str
    probability: float = Field(ge=0.0, le=1.0)
    is_positive: bool


class CnnResultOut(BaseModel):
    """Independent CNN classification output."""

    status: str
    model_name: Optional[str] = None
    is_multilabel: bool = False
    threshold: Optional[float] = None
    predicted_classes: List[str] = Field(default_factory=list)
    probabilities: Dict[str, float] = Field(default_factory=dict)
    scores: List[CnnClassScoreOut] = Field(default_factory=list)
    error_detail: Optional[str] = None


class QualityAssessmentOut(BaseModel):
    """Explicitly defined quality assessment derived from detection counts."""

    score: Optional[int] = None
    good_percentage: Optional[float] = None
    defect_percentage: Optional[float] = None
    grade: str
    basis: str


class PredictionOut(BaseModel):
    """Full combined prediction record returned by REST endpoints."""

    id: int
    prediction_uuid: str
    batch: str
    supplier: str
    weight: Optional[float] = None
    date: date
    created_at: datetime
    original_filename: str
    image: str
    annotated_image: Optional[str] = None
    width: int
    height: int

    # Legacy-friendly top-level fields + structured dual-model sections
    score: Optional[int] = None
    grade: str
    total: int
    counts: Dict[str, int]
    boxes: List[Dict[str, object]]

    assessment: QualityAssessmentOut
    yolov8: YoloResultOut
    cnn: CnnResultOut


class DashboardSummaryOut(BaseModel):
    """Real database-backed analytics summary."""

    total_samples: int
    avg_quality_score: Optional[float] = None
    premium_count: int
    standard_count: int
    low_count: int
    premium_percentage: float
    standard_percentage: float
    low_percentage: float
    trend: List[Dict[str, object]]
    suppliers: List[Dict[str, object]]
    top_defects: List[Dict[str, object]]
    repeat_issue_alerts: List[Dict[str, object]]


class ModelStatusOut(BaseModel):
    """Runtime readiness details for YOLOv8 and CNN models."""

    ready: bool
    model_path: Optional[str] = None
    file_exists: bool
    runtime_available: bool
    missing_requirements: List[str] = Field(default_factory=list)
    details: Dict[str, object] = Field(default_factory=dict)


class HealthOut(BaseModel):
    """System health check response."""

    status: str
    database_connected: bool
    yolov8: ModelStatusOut
    cnn: ModelStatusOut
