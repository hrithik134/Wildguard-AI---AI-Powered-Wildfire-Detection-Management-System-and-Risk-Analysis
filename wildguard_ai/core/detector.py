"""
Phase D: YOLO-based smoke/fire detection. CPU-only, motion-gate compatible,
zero-copy input, DetectionResult with global coords and frame timestamp.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np
from pydantic import BaseModel

from wildguard_ai.core.contracts import FrameContext


class DetectionResult(BaseModel):
    """Detection output: global boxes, normalized confidences, smoke/fire only. No image."""
    frame_id: int
    timestamp: float
    boxes: list[tuple[int, int, int, int]]  # (x1, y1, x2, y2) global
    confidences: list[float]
    class_labels: list[str]


def _empty_detection(frame: FrameContext) -> DetectionResult:
    return DetectionResult(
        frame_id=frame.frame_id,
        timestamp=frame.timestamp,
        boxes=[],
        confidences=[],
        class_labels=[],
    )


class YoloDetector:
    """
    CPU-only YOLO detector. Loads from config model.yolo_path; on failure
    sets is_active=False and returns empty DetectionResult. Timestamp always
    from frame (acquisition time). ROI supported with global remapping.
    """

    ALLOWED_CLASSES = ("smoke", "fire")

    def __init__(self, config: dict) -> None:
        self.logger = logging.getLogger(__name__)
        self.allowed_classes = list(self.ALLOWED_CLASSES)
        self.model = None
        self.is_active = False

        model_cfg = config.get("model") or {}
        yolo_path = model_cfg.get("yolo_path")
        if not yolo_path:
            self.logger.critical("config model.yolo_path missing; detector inactive")
            return

        path = Path(yolo_path).resolve()
        if not path.exists():
            self.logger.critical("YOLO model file not found: %s; detector inactive", path)
            return

        try:
            from ultralytics import YOLO
            self.model = YOLO(str(path))
            self.is_active = True
            self.logger.info("YOLO model loaded: path=%s (CPU-only)", path)
        except Exception as e:
            self.logger.critical("YOLO model load failed: %s; detector inactive", e)
            return

        self._warm_up()

    def _warm_up(self) -> None:
        """One dummy inference to initialize CPU kernels and avoid first-frame freeze."""
        if not self.model or not self.is_active:
            return
        try:
            # Common YOLO input size; model may resize internally.
            dummy = np.zeros((640, 640, 3), dtype=np.uint8)
            self.model.predict(dummy, device="cpu", verbose=False)
            self.logger.info("YOLO warm-up completed")
        except Exception as e:
            self.logger.error("YOLO warm-up failed: %s", e)
            self.is_active = False

    def detect(
        self,
        frame: FrameContext,
        roi: Optional[tuple[int, int, int, int]] = None,
    ) -> DetectionResult:
        """
        Run detection on frame (optionally on ROI). Always returns DetectionResult.
        Timestamp is frame.timestamp (acquisition time); TemporalVerifier depends on it.
        """
        if not self.is_active:
            return _empty_detection(frame)

        # Zero-copy preserved: original FrameContext.image not mutated; we use slice or full reference.
        try:
            if roi is None:
                image = frame.image
                x_off, y_off = 0, 0
            else:
                x1, y1, x2, y2 = roi
                image = frame.image[y1:y2, x1:x2]
                x_off, y_off = x1, y1

            results = self.model.predict(image, device="cpu", verbose=False)
        except Exception as e:
            self.logger.error("YOLO inference failed: %s", e)
            return _empty_detection(frame)

        boxes_list: list[tuple[int, int, int, int]] = []
        confidences_list: list[float] = []
        class_labels_list: list[str] = []

        for result in results:
            if result.boxes is None:
                continue
            names = result.names or {}
            xyxy = result.boxes.xyxy
            conf = result.boxes.conf
            cls_ids = result.boxes.cls
            if xyxy is None:
                continue
            xyxy_np = xyxy.cpu().numpy() if hasattr(xyxy, "cpu") else np.asarray(xyxy)
            conf_np = conf.cpu().numpy() if hasattr(conf, "cpu") else np.asarray(conf)
            cls_np = cls_ids.cpu().numpy() if hasattr(cls_ids, "cpu") else np.asarray(cls_ids)

            for i in range(len(xyxy_np)):
                cls_id = int(cls_np[i])
                label = names.get(cls_id, "")
                if label.lower() not in ("smoke", "fire"):
                    continue
                conf_val = float(conf_np[i])
                if conf_val > 1.0:
                    conf_val = conf_val / 100.0
                elif conf_val < 0:
                    conf_val = 0.0
                x1, y1, x2, y2 = xyxy_np[i]
                gx1 = int(x1) + x_off
                gy1 = int(y1) + y_off
                gx2 = int(x2) + x_off
                gy2 = int(y2) + y_off
                boxes_list.append((gx1, gy1, gx2, gy2))
                confidences_list.append(conf_val)
                class_labels_list.append(label)

        return DetectionResult(
            frame_id=frame.frame_id,
            timestamp=frame.timestamp,
            boxes=boxes_list,
            confidences=confidences_list,
            class_labels=class_labels_list,
        )


# ---------------------------------------------------------------------------
# Phase D verification comments:
# - CPU-only enforced via device="cpu" in predict
# - No CUDA
# - Absolute model path from config, resolved with pathlib
# - Warm-up executed after load
# - NMS: Ultralytics default (not disabled)
# - Only smoke/fire passed via ALLOWED_CLASSES filter
# - ROI remapping: global_* = local_* + offset
# - Timestamp copied from FrameContext (frame.timestamp)
# - Zero-copy: frame.image not mutated; slice used for ROI
# - Empty DetectionResult when inactive or on error
# - No image caching; no persistent tensor storage
# - No memory growth
# ---------------------------------------------------------------------------
