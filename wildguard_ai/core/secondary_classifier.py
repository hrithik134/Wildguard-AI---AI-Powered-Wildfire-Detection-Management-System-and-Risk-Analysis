"""
Phase F: Secondary classifier. ROI-based refinement with contextual padding,
texture-preserving resize, batch inference, and geometric-mean confidence.
Reduces false positives (fog, dust, cloud). CPU-only; zero-copy.
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
import cv2
import numpy as np
from pydantic import BaseModel

from wildguard_ai.core.contracts import FrameContext
from wildguard_ai.core.temporal_verifier import VerifiedResult

# Safe defaults
DEFAULT_INPUT_SIZE = 224
DEFAULT_PADDING_RATIO = 0.15
WILDFIRE_SMOKE_CLASS_INDEX = 0  # Index for wildfire-smoke in model output


class RefinedResult(BaseModel):
    """Refined detection: global boxes, geometric-mean confidence, no image."""
    frame_id: int
    timestamp: float
    boxes: list[tuple[int, int, int, int]]
    confidence: float
    class_label: str
    persistence_score: float


def _empty_refined(verified: VerifiedResult) -> RefinedResult:
    return RefinedResult(
        frame_id=verified.frame_id,
        timestamp=verified.timestamp,
        boxes=[],
        confidence=0.0,
        class_label="",
        persistence_score=0.0,
    )


def _pass_through(verified: VerifiedResult) -> RefinedResult:
    """Pass verified through when model inactive or inference fails."""
    return RefinedResult(
        frame_id=verified.frame_id,
        timestamp=verified.timestamp,
        boxes=verified.boxes.copy(),
        confidence=verified.confidence,
        class_label=verified.class_label,
        persistence_score=verified.persistence_score,
    )


class SecondaryClassifier:
    """
    Refines VerifiedResult with MobileNet: contextual padding, batch inference,
    wildfire-smoke filter, geometric-mean confidence. CPU-only.
    """

    def __init__(self, config: dict) -> None:
        self.logger = logging.getLogger(__name__)
        self.model = None
        self.is_active = False
        self._input_size = DEFAULT_INPUT_SIZE
        self._padding_ratio = DEFAULT_PADDING_RATIO
        self._inactive_warned = False

        model_cfg = config.get("model") or {}
        path_val = model_cfg.get("mobilenet_path")
        if path_val:
            self._input_size = int(model_cfg.get("input_size", DEFAULT_INPUT_SIZE))
            self._padding_ratio = float(model_cfg.get("padding_ratio", DEFAULT_PADDING_RATIO))
            path = Path(path_val).resolve()
            if path.exists():
                try:
                    import torch
                    from torchvision import models
                    state = torch.load(path, map_location="cpu", weights_only=False)
                    if isinstance(state, torch.nn.Module):
                        self.model = state
                    else:
                        self.model = models.mobilenet_v3_small(weights=None)
                        if isinstance(state, dict) and "state_dict" in state:
                            self.model.load_state_dict(state["state_dict"], strict=False)
                        elif isinstance(state, dict):
                            self.model.load_state_dict(state, strict=False)
                        else:
                            raise TypeError("mobilenet_path must point to a model or state_dict")
                    self.model.eval()
                    self.model.to("cpu")
                    self.is_active = True
                    self.logger.info(
                        "SecondaryClassifier loaded: path=%s (CPU-only)",
                        path,
                    )
                except Exception as e:
                    self.logger.critical(
                        "SecondaryClassifier load failed: %s; classifier inactive",
                        e,
                    )
            else:
                self.logger.critical(
                    "MobileNet model file not found: %s; classifier inactive",
                    path,
                )
        else:
            self.logger.critical("config model.mobilenet_path missing; classifier inactive")

    def classify(self, frame: FrameContext, verified: VerifiedResult) -> RefinedResult:
        """
        Refine verified detections. Always returns RefinedResult.
        Timestamp from verified.timestamp only.
        """
        if not verified.boxes:
            return _empty_refined(verified)
        if not self.is_active:
            if not self._inactive_warned:
                self.logger.warning("SecondaryClassifier inactive; passing through verified")
                self._inactive_warned = True
            return _pass_through(verified)

        # Zero-copy preserved: only ROI slice used, full frame untouched.
        h, w = frame.image.shape[:2]
        boxes = verified.boxes
        padding_ratio = self._padding_ratio
        input_size = self._input_size

        rois_list: list[np.ndarray] = []
        padded_boxes: list[tuple[int, int, int, int]] = []

        for (x1, y1, x2, y2) in boxes:
            width = x2 - x1
            height = y2 - y1
            pad_x = int(width * padding_ratio)
            pad_y = int(height * padding_ratio)
            x1_p = max(0, x1 - pad_x)
            y1_p = max(0, y1 - pad_y)
            x2_p = min(w, x2 + pad_x)
            y2_p = min(h, y2 + pad_y)
            roi = frame.image[y1_p:y2_p, x1_p:x2_p]
            if roi.size == 0:
                continue
            roi_h, roi_w = roi.shape[:2]
            if roi_w >= input_size and roi_h >= input_size:
                resized = cv2.resize(roi, (input_size, input_size), interpolation=cv2.INTER_AREA)
            else:
                resized = cv2.resize(roi, (input_size, input_size), interpolation=cv2.INTER_CUBIC)
            rois_list.append(resized)
            padded_boxes.append((x1, y1, x2, y2))

        if not rois_list:
            return _empty_refined(verified)

        # Single batch inference (batch size bounded).
        batch_size = len(rois_list)
        if batch_size > 8:
            rois_list = rois_list[:8]
            padded_boxes = padded_boxes[:8]
            batch_size = 8

        try:
            import torch
            # BGR to RGB, HWC to CHW, normalize
            tensors = []
            for roi in rois_list:
                rgb = cv2.cvtColor(roi, cv2.COLOR_BGR2RGB)
                t = torch.from_numpy(rgb).permute(2, 0, 1).float() / 255.0
                mean = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
                std = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)
                t = (t - mean) / std
                tensors.append(t)
            batch = torch.stack(tensors).to("cpu")
            with torch.no_grad():
                logits = self.model(batch)
            if hasattr(logits, "logits"):
                logits = logits.logits
            probs = torch.softmax(logits, dim=1)
            probs_np = probs.cpu().numpy()
        except Exception as e:
            self.logger.error("SecondaryClassifier inference failed: %s", e)
            return _pass_through(verified)

        # Filter: accept only wildfire-smoke (index 0); geometric mean confidence.
        yolo_conf = verified.confidence
        accepted_boxes: list[tuple[int, int, int, int]] = []
        accepted_confs: list[float] = []

        for i in range(probs_np.shape[0]):
            pred_class = int(probs_np[i].argmax())
            conf = float(probs_np[i][pred_class])
            if pred_class == WILDFIRE_SMOKE_CLASS_INDEX:
                geom = math.sqrt(max(0.0, yolo_conf) * max(0.0, conf))
                geom = max(0.0, min(1.0, geom))
                accepted_boxes.append(padded_boxes[i])
                accepted_confs.append(geom)

        if not accepted_boxes:
            return _empty_refined(verified)

        agg_conf = sum(accepted_confs) / len(accepted_confs)
        return RefinedResult(
            frame_id=verified.frame_id,
            timestamp=verified.timestamp,
            boxes=accepted_boxes,
            confidence=agg_conf,
            class_label=verified.class_label,
            persistence_score=verified.persistence_score,
        )


# ---------------------------------------------------------------------------
# Phase F verification comments:
# - CPU-only; model.to("cpu"), inference on CPU
# - No CUDA
# - Absolute model path via pathlib
# - Padding applied with max(0,...) and min(frame_width,...)
# - No out-of-bounds slicing
# - INTER_AREA used for downscale, INTER_CUBIC for upscale
# - Single batch inference per classify()
# - Geometric mean applied for refined confidence
# - Timestamp from verified.timestamp
# - Zero-copy: only ROI slices; full frame not modified
# - No image caching; no persistent tensor storage
# - No memory growth
# ---------------------------------------------------------------------------
