"""
Phase E: Temporal verification. Bounded deque, timestamp-anchored logic,
time-floor persistence, decay logic. Converts frame-level detections into
time-validated wildfire events.
"""
from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from wildguard_ai.core.detector import DetectionResult

# Safe defaults when config keys missing
DEFAULT_WINDOW_SIZE = 30
DEFAULT_TIME_WINDOW_SECONDS = 3.0
DEFAULT_MIN_PERSISTENCE_SECONDS = 2.0
DEFAULT_DECAY_FRAMES = 15
DEFAULT_IOU_THRESHOLD = 0.3
DEFAULT_CENTER_THRESHOLD_RATIO = 0.1
DEFAULT_FRAME_WIDTH = 1920  # Reference for center distance ratio


class VerifiedResult(BaseModel):
    """Verified detection output: global boxes, aggregated confidence, persistence score."""
    frame_id: int
    timestamp: float
    boxes: list[tuple[int, int, int, int]]  # (x1, y1, x2, y2) global
    confidence: float
    class_label: str
    persistence_score: float


@dataclass
class _BufferEntry:
    """Lightweight deque entry: no images, no NumPy arrays."""
    frame_id: int
    timestamp: float
    boxes: list[tuple[int, int, int, int]]
    confidences: list[float]
    class_labels: list[str]


@dataclass
class _VerifiedState:
    """Active verified detection state."""
    boxes: list[tuple[int, int, int, int]]
    confidence: float
    class_label: str
    persistence_score: float
    decay_counter: int


class TemporalVerifier:
    """
    Temporal verification: enforces minimum persistence time, tracks drifting smoke,
    maintains verified state with decay. Timestamp-anchored: uses detection.timestamp
    only (no system clock) to ensure no drift and CPU slowdown immunity.
    """

    def __init__(self, config: dict) -> None:
        self.logger = logging.getLogger(__name__)
        temporal = config.get("temporal") or {}
        spatial = config.get("spatial") or {}

        window_size = temporal.get("window_size")
        if window_size is None:
            window_size = DEFAULT_WINDOW_SIZE
            self.logger.warning("temporal.window_size missing; using default %s", DEFAULT_WINDOW_SIZE)
        self._window_size = int(window_size)

        time_window = temporal.get("time_window_seconds")
        if time_window is None:
            time_window = DEFAULT_TIME_WINDOW_SECONDS
            self.logger.warning(
                "temporal.time_window_seconds missing; using default %s",
                DEFAULT_TIME_WINDOW_SECONDS,
            )
        self._time_window_seconds = float(time_window)

        min_persistence = temporal.get("min_persistence_seconds")
        if min_persistence is None:
            min_persistence = DEFAULT_MIN_PERSISTENCE_SECONDS
            self.logger.warning(
                "temporal.min_persistence_seconds missing; using default %s",
                DEFAULT_MIN_PERSISTENCE_SECONDS,
            )
        self._min_persistence_seconds = float(min_persistence)

        decay_frames = temporal.get("decay_frames")
        if decay_frames is None:
            decay_frames = DEFAULT_DECAY_FRAMES
            self.logger.warning("temporal.decay_frames missing; using default %s", DEFAULT_DECAY_FRAMES)
        self._decay_frames = int(decay_frames)

        iou_threshold = spatial.get("iou_threshold")
        if iou_threshold is None:
            iou_threshold = DEFAULT_IOU_THRESHOLD
            self.logger.warning("spatial.iou_threshold missing; using default %s", DEFAULT_IOU_THRESHOLD)
        self._iou_threshold = float(iou_threshold)

        center_threshold_ratio = spatial.get("center_threshold_ratio")
        if center_threshold_ratio is None:
            center_threshold_ratio = DEFAULT_CENTER_THRESHOLD_RATIO
            self.logger.warning(
                "spatial.center_threshold_ratio missing; using default %s",
                DEFAULT_CENTER_THRESHOLD_RATIO,
            )
        self._center_threshold_ratio = float(center_threshold_ratio)

        self._buffer: deque[_BufferEntry] = deque(maxlen=self._window_size)
        self._verified_state: _VerifiedState | None = None
        self._frame_width = DEFAULT_FRAME_WIDTH

        self.logger.info(
            "TemporalVerifier initialized: window_size=%s time_window=%.2fs min_persistence=%.2fs decay_frames=%s",
            self._window_size,
            self._time_window_seconds,
            self._min_persistence_seconds,
            self._decay_frames,
        )

    def _compute_iou(self, boxA: tuple[int, int, int, int], boxB: tuple[int, int, int, int]) -> float:
        """Compute Intersection over Union for two boxes."""
        x1A, y1A, x2A, y2A = boxA
        x1B, y1B, x2B, y2B = boxB
        inter_x1 = max(x1A, x1B)
        inter_y1 = max(y1A, y1B)
        inter_x2 = min(x2A, x2B)
        inter_y2 = min(y2A, y2B)
        if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
            return 0.0
        inter_area = (inter_x2 - inter_x1) * (inter_y2 - inter_y1)
        boxA_area = (x2A - x1A) * (y2A - y1A)
        boxB_area = (x2B - x1B) * (y2B - y1B)
        union_area = boxA_area + boxB_area - inter_area
        if union_area <= 0:
            return 0.0
        return inter_area / union_area

    def _compute_center_distance(self, boxA: tuple[int, int, int, int], boxB: tuple[int, int, int, int]) -> float:
        """Compute center point distance between two boxes."""
        x1A, y1A, x2A, y2A = boxA
        x1B, y1B, x2B, y2B = boxB
        centerA_x = (x1A + x2A) / 2.0
        centerA_y = (y1A + y2A) / 2.0
        centerB_x = (x1B + x2B) / 2.0
        centerB_y = (y1B + y2B) / 2.0
        dx = centerA_x - centerB_x
        dy = centerA_y - centerB_y
        return (dx * dx + dy * dy) ** 0.5

    def _boxes_match(self, boxA: tuple[int, int, int, int], boxB: tuple[int, int, int, int]) -> bool:
        """Match condition: IoU >= threshold OR center_distance <= ratio * frame_width."""
        iou = self._compute_iou(boxA, boxB)
        if iou >= self._iou_threshold:
            return True
        center_dist = self._compute_center_distance(boxA, boxB)
        threshold_dist = self._center_threshold_ratio * self._frame_width
        return center_dist <= threshold_dist

    def update(self, detection: DetectionResult) -> VerifiedResult:
        """
        Update with detection. Must be called every frame (including empty).
        Timestamp anchor: current_time = detection.timestamp (no system clock).
        """
        # Timestamp anchor: all temporal logic uses detection.timestamp.
        # This ensures no drift, correct time-floor, CPU slowdown immunity.
        current_time = detection.timestamp

        # Stale buffer flush: remove entries older than time_window_seconds.
        while self._buffer and (current_time - self._buffer[0].timestamp) > self._time_window_seconds:
            self._buffer.popleft()

        # Append current detection (even if empty) to ensure time progression.
        entry = _BufferEntry(
            frame_id=detection.frame_id,
            timestamp=detection.timestamp,
            boxes=detection.boxes.copy() if detection.boxes else [],
            confidences=detection.confidences.copy() if detection.confidences else [],
            class_labels=detection.class_labels.copy() if detection.class_labels else [],
        )
        self._buffer.append(entry)

        # Decay update: advance decay counter if no match this frame.
        if self._verified_state is not None:
            has_match = False
            if detection.boxes:
                for box in detection.boxes:
                    for verified_box in self._verified_state.boxes:
                        if self._boxes_match(box, verified_box):
                            has_match = True
                            break
                    if has_match:
                        break
            if has_match:
                # Match found: reset decay counter; will update verified state below.
                self._verified_state.decay_counter = 0
            else:
                # No match: advance decay.
                self._verified_state.decay_counter += 1
                if self._verified_state.decay_counter >= self._decay_frames:
                    self.logger.info("Verified state reset: decay threshold reached")
                    self._verified_state = None
                else:
                    # Return last verified state during decay.
                    return VerifiedResult(
                        frame_id=detection.frame_id,
                        timestamp=detection.timestamp,
                        boxes=self._verified_state.boxes.copy(),
                        confidence=self._verified_state.confidence,
                        class_label=self._verified_state.class_label,
                        persistence_score=self._verified_state.persistence_score,
                    )

        # Early exit: if detection empty, buffer empty, no verified state.
        if not detection.boxes and not self._buffer and self._verified_state is None:
            return VerifiedResult(
                frame_id=detection.frame_id,
                timestamp=detection.timestamp,
                boxes=[],
                confidence=0.0,
                class_label="",
                persistence_score=0.0,
            )

        # Persistence logic: find matches across buffer, enforce frame count and time-floor.
        if not detection.boxes:
            return VerifiedResult(
                frame_id=detection.frame_id,
                timestamp=detection.timestamp,
                boxes=[],
                confidence=0.0,
                class_label="",
                persistence_score=0.0,
            )

        # Match current boxes to buffer entries.
        matched_entries: list[_BufferEntry] = []
        for box in detection.boxes:
            for entry in self._buffer:
                if not entry.boxes:
                    continue
                for entry_box in entry.boxes:
                    if self._boxes_match(box, entry_box):
                        if entry not in matched_entries:
                            matched_entries.append(entry)
                        break

        if len(matched_entries) < 2:
            return VerifiedResult(
                frame_id=detection.frame_id,
                timestamp=detection.timestamp,
                boxes=[],
                confidence=0.0,
                class_label="",
                persistence_score=0.0,
            )

        # Time-floor: persistence_duration >= min_persistence_seconds.
        timestamps = [e.timestamp for e in matched_entries]
        earliest = min(timestamps)
        latest = max(timestamps)
        persistence_duration = latest - earliest
        if persistence_duration < self._min_persistence_seconds:
            return VerifiedResult(
                frame_id=detection.frame_id,
                timestamp=detection.timestamp,
                boxes=[],
                confidence=0.0,
                class_label="",
                persistence_score=0.0,
            )

        # Aggregate confidence: mean across matched frames.
        all_confidences: list[float] = []
        all_boxes: list[tuple[int, int, int, int]] = []
        all_labels: list[str] = []
        for entry in matched_entries:
            all_confidences.extend(entry.confidences)
            all_boxes.extend(entry.boxes)
            all_labels.extend(entry.class_labels)

        if not all_confidences:
            return VerifiedResult(
                frame_id=detection.frame_id,
                timestamp=detection.timestamp,
                boxes=[],
                confidence=0.0,
                class_label="",
                persistence_score=0.0,
            )

        aggregated_confidence = sum(all_confidences) / len(all_confidences)
        aggregated_confidence = max(0.0, min(1.0, aggregated_confidence))
        class_label = all_labels[0] if all_labels else "smoke"

        # Update verified state.
        self._verified_state = _VerifiedState(
            boxes=all_boxes.copy(),
            confidence=aggregated_confidence,
            class_label=class_label,
            persistence_score=persistence_duration,
            decay_counter=0,
        )

        return VerifiedResult(
            frame_id=detection.frame_id,
            timestamp=detection.timestamp,
            boxes=all_boxes.copy(),
            confidence=aggregated_confidence,
            class_label=class_label,
            persistence_score=persistence_duration,
        )


# ---------------------------------------------------------------------------
# Phase E verification comments:
# - Deque maxlen used (bounded memory)
# - No image stored in buffer entries
# - Timestamp from DetectionResult only (detection.timestamp)
# - No system clock (time.time/perf_counter) used
# - Stale flush runs every frame (first step in update)
# - update() called even on empty DetectionResult
# - Time-floor enforced (persistence_duration >= min_persistence_seconds)
# - IoU and center-distance matching implemented
# - Decay logic functional (decay_counter advances, resets at threshold)
# - Early exit safe (after stale flush and decay update)
# - Memory bounded (deque maxlen, lightweight entries)
# - CPU minimal (simple math, no heavy operations)
# ---------------------------------------------------------------------------
