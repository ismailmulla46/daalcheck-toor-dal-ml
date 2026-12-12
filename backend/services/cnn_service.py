"""Independent CNN classification service driven strictly by explicit model specifications."""

from __future__ import annotations

import importlib
import importlib.util
import logging
import threading
from typing import Any, Dict, List

import numpy as np
from PIL import Image

from backend.config import Settings
from backend.services.image_processor import preprocess_for_cnn

logger = logging.getLogger("daalcheck.cnn")

SUPPORTED_FRAMEWORKS = {"pytorch", "keras", "onnx"}


class CNNConfigurationError(RuntimeError):
    """Raised when the CNN model file, runtime dependency, or technical spec is missing."""


class CNNService:
    """Loads and executes the configured CNN classifier independently of YOLOv8."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._model: Any = None
        self._loaded_signature: tuple | None = None

    def _runtime_available(self, framework: str | None) -> tuple[bool, List[str]]:
        missing: List[str] = []
        if framework == "pytorch":
            if importlib.util.find_spec("torch") is None:
                missing.append("Python package 'torch' is not installed")
        elif framework == "keras":
            has_tf = importlib.util.find_spec("tensorflow") is not None
            has_keras = importlib.util.find_spec("keras") is not None
            if not (has_tf or has_keras):
                missing.append("Python package 'tensorflow' or 'keras' is not installed")
        elif framework == "onnx":
            if importlib.util.find_spec("onnxruntime") is None:
                missing.append("Python package 'onnxruntime' is not installed")
        return len(missing) == 0, missing

    def get_status(self) -> Dict[str, object]:
        """Validate that the CNN model file, technical specs, and runtime are all present."""
        s = self.settings
        missing: List[str] = []

        file_exists = bool(s.cnn_model_path and s.cnn_model_path.is_file())
        if not s.cnn_model_path:
            missing.append("CNN_MODEL_PATH is not configured")
        elif not file_exists:
            missing.append(f"CNN model file missing at '{s.cnn_model_path}'")

        if not s.cnn_framework:
            missing.append("CNN_FRAMEWORK is not configured (pytorch, keras, or onnx)")
        elif s.cnn_framework not in SUPPORTED_FRAMEWORKS:
            missing.append(
                f"Unsupported CNN_FRAMEWORK '{s.cnn_framework}' (expected pytorch, keras, or onnx)"
            )

        if s.cnn_framework == "pytorch" and not s.cnn_architecture:
            missing.append("CNN_ARCHITECTURE is required for PyTorch models (e.g. torchscript or custom:module:Class)")

        if not s.cnn_input_width or not s.cnn_input_height:
            missing.append("CNN_INPUT_WIDTH and CNN_INPUT_HEIGHT must be configured")

        if not s.cnn_classes:
            missing.append("CNN_CLASSES must list the ordered output class names")

        if s.cnn_threshold is None:
            missing.append("CNN_THRESHOLD must be configured (e.g. 0.5)")

        if not s.cnn_preprocessing:
            missing.append("CNN_PREPROCESSING must be configured (rescale_0_1, minus1_to_1, imagenet, raw_0_255)")

        runtime_ok, runtime_missing = self._runtime_available(s.cnn_framework)
        missing.extend(runtime_missing)

        return {
            "ready": len(missing) == 0,
            "model_path": str(s.cnn_model_path) if s.cnn_model_path else None,
            "file_exists": file_exists,
            "runtime_available": runtime_ok if s.cnn_framework in SUPPORTED_FRAMEWORKS else False,
            "missing_requirements": missing,
            "details": {
                "framework": s.cnn_framework,
                "architecture": s.cnn_architecture,
                "input_size": (
                    [s.cnn_input_width, s.cnn_input_height]
                    if s.cnn_input_width and s.cnn_input_height
                    else None
                ),
                "classes": s.cnn_classes,
                "threshold": s.cnn_threshold,
                "multilabel": s.cnn_multilabel,
                "preprocessing": s.cnn_preprocessing,
                "color_mode": s.cnn_color_mode,
            },
        }

    def _load_pytorch_model(self) -> Any:
        import torch

        arch = (self.settings.cnn_architecture or "").strip()
        model_path = str(self.settings.cnn_model_path)

        if arch.lower() == "torchscript":
            model = torch.jit.load(model_path, map_location="cpu")
            model.eval()
            return model

        if arch.startswith("custom:"):
            # Expected format: custom:package.module:ClassName
            spec = arch[len("custom:") :]
            if ":" not in spec:
                raise CNNConfigurationError(
                    "Invalid CNN_ARCHITECTURE for custom PyTorch model. Use 'custom:module.path:ClassName'."
                )
            mod_name, cls_name = spec.split(":", 1)
            module = importlib.import_module(mod_name)
            cls = getattr(module, cls_name)
            model = cls(num_classes=len(self.settings.cnn_classes))
            checkpoint = torch.load(model_path, map_location="cpu", weights_only=True)
            state_dict = checkpoint.get("state_dict", checkpoint) if isinstance(checkpoint, dict) else checkpoint
            model.load_state_dict(state_dict)
            model.eval()
            return model

        if arch.startswith("torchvision:"):
            import torchvision.models as tv_models

            model_fn_name = arch.split(":", 1)[1]
            model_fn = getattr(tv_models, model_fn_name)
            model = model_fn(weights=None, num_classes=len(self.settings.cnn_classes))
            checkpoint = torch.load(model_path, map_location="cpu", weights_only=True)
            state_dict = checkpoint.get("state_dict", checkpoint) if isinstance(checkpoint, dict) else checkpoint
            model.load_state_dict(state_dict)
            model.eval()
            return model

        raise CNNConfigurationError(
            f"Unsupported PyTorch CNN_ARCHITECTURE '{arch}'. Use 'torchscript', 'torchvision:<name>', or 'custom:<mod>:<Class>'."
        )

    def _ensure_loaded(self) -> Any:
        status = self.get_status()
        if not status["ready"]:
            raise CNNConfigurationError("; ".join(status["missing_requirements"]))

        sig = (
            str(self.settings.cnn_model_path),
            self.settings.cnn_framework,
            self.settings.cnn_architecture,
            tuple(self.settings.cnn_classes),
        )
        with self._lock:
            if self._model is None or self._loaded_signature != sig:
                fw = self.settings.cnn_framework
                logger.info("Loading %s CNN model from %s", fw, self.settings.cnn_model_path)
                if fw == "pytorch":
                    self._model = self._load_pytorch_model()
                elif fw == "keras":
                    try:
                        from tensorflow.keras.models import load_model
                    except ImportError:
                        from keras.models import load_model
                    self._model = load_model(str(self.settings.cnn_model_path), compile=False)
                elif fw == "onnx":
                    import onnxruntime as ort

                    self._model = ort.InferenceSession(
                        str(self.settings.cnn_model_path),
                        providers=["CPUExecutionProvider"],
                    )
                self._loaded_signature = sig
        return self._model

    @staticmethod
    def _to_probabilities(logits: np.ndarray, multilabel: bool) -> np.ndarray:
        vec = np.asarray(logits, dtype=np.float32).reshape(-1)
        if vec.size == 0:
            raise CNNConfigurationError("CNN model returned an empty output tensor.")

        # Already probabilities in [0, 1] summing near 1 for single-label, or bounded in [0, 1]
        in_unit_range = bool(np.all(vec >= 0.0) and np.all(vec <= 1.0))
        if multilabel:
            if in_unit_range:
                return vec
            return 1.0 / (1.0 + np.exp(-np.clip(vec, -60.0, 60.0)))

        if in_unit_range and abs(float(np.sum(vec)) - 1.0) <= 1e-3:
            return vec
        shifted = vec - np.max(vec)
        exps = np.exp(shifted)
        return exps / np.sum(exps)

    def predict(self, image: Image.Image) -> Dict[str, object]:
        """Run independent CNN classification on an RGB PIL image."""
        model = self._ensure_loaded()
        s = self.settings
        assert s.cnn_input_width and s.cnn_input_height and s.cnn_preprocessing and s.cnn_threshold is not None

        arr = preprocess_for_cnn(
            image=image,
            width=s.cnn_input_width,
            height=s.cnn_input_height,
            preprocessing=s.cnn_preprocessing,
            color_mode=s.cnn_color_mode,
        )

        if s.cnn_framework == "pytorch":
            import torch

            tensor = torch.from_numpy(np.transpose(arr, (2, 0, 1))).unsqueeze(0).float()
            with torch.no_grad():
                raw_out = model(tensor).detach().cpu().numpy()
        elif s.cnn_framework == "keras":
            batch = np.expand_dims(arr, axis=0)
            raw_out = np.asarray(model.predict(batch, verbose=0))
        else:
            input_meta = model.get_inputs()[0]
            shape = input_meta.shape
            if len(shape) == 4 and shape[1] == 3:
                batch = np.expand_dims(np.transpose(arr, (2, 0, 1)), axis=0).astype(np.float32)
            else:
                batch = np.expand_dims(arr, axis=0).astype(np.float32)
            raw_out = np.asarray(model.run(None, {input_meta.name: batch})[0])

        probs = self._to_probabilities(raw_out, multilabel=s.cnn_multilabel)
        if probs.size != len(s.cnn_classes):
            raise CNNConfigurationError(
                f"CNN output size ({probs.size}) does not match configured CNN_CLASSES ({len(s.cnn_classes)})."
            )

        probabilities = {cls: round(float(p), 4) for cls, p in zip(s.cnn_classes, probs)}
        threshold = float(s.cnn_threshold)

        if s.cnn_multilabel:
            predicted_classes = [cls for cls, p in probabilities.items() if p >= threshold]
        else:
            top_cls, top_prob = max(probabilities.items(), key=lambda kv: kv[1])
            predicted_classes = [top_cls] if top_prob >= threshold else []

        scores = [
            {
                "class_name": cls,
                "probability": prob,
                "is_positive": (prob >= threshold) if s.cnn_multilabel else (cls in predicted_classes),
            }
            for cls, prob in probabilities.items()
        ]

        return {
            "status": "completed",
            "model_name": s.cnn_model_path.name if s.cnn_model_path else None,
            "is_multilabel": s.cnn_multilabel,
            "threshold": threshold,
            "predicted_classes": predicted_classes,
            "probabilities": probabilities,
            "scores": scores,
            "error_detail": None,
        }
