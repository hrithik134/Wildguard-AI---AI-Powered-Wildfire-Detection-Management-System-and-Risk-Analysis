"""
Phase B: Video input engine. Simulation-based camera producing FrameContext
with zero-copy NumPy references and drift-free mock-clock pacing.
"""
import logging
import time
from pathlib import Path

import cv2  # type: ignore[import-untyped]

from wildguard_ai.core.contracts import FrameContext
from wildguard_ai.core.interfaces import BaseCamera


class VideoFileCamera(BaseCamera):
    """
    Reads frames from a video file with deterministic frame_id, acquisition
    timestamp, and accumulated-wait timing. Zero-copy FrameContext via
    model_construct(); no validation overhead, no image copy.
    """

    def __init__(self, video_path: str, config: dict) -> None:
        self._video_path = video_path
        self._config = config
        self.logger = logging.getLogger(__name__)

        path = Path(video_path)
        if not path.exists():
            raise FileNotFoundError(f"Video file not found: {video_path}")

        self.cap = cv2.VideoCapture(video_path)
        if not self.cap.isOpened():
            self.cap.release()
            raise RuntimeError(f"Failed to open video: {video_path}")

        metadata_fps = self.cap.get(cv2.CAP_PROP_FPS)
        if metadata_fps and metadata_fps > 0:
            effective_fps = float(metadata_fps)
            fps_source = "metadata"
        elif config.get("camera") and "target_fps" in config["camera"]:
            effective_fps = float(config["camera"]["target_fps"])
            fps_source = "config"
        else:
            effective_fps = 10.0
            fps_source = "fallback (10 FPS)"

        self._effective_fps = effective_fps
        self._frame_interval = 1.0 / effective_fps
        self.frame_id = 0
        self._start_time: float | None = None

        self.logger.info(
            "VideoFileCamera initialized: path=%s metadata_fps=%.2f effective_fps=%.2f source=%s",
            video_path,
            metadata_fps if metadata_fps else 0,
            effective_fps,
            fps_source,
        )

    def read(self) -> FrameContext:
        ret, frame = self.cap.read()
        if not ret:
            self.logger.error("Frame read failed or end-of-video reached")
            raise RuntimeError("Frame read failed or end-of-video reached")

        # Acquisition timestamp immediately after cap.read(); represents capture time.
        timestamp = time.time()

        if self._start_time is None:
            self._start_time = time.perf_counter()

        self.frame_id += 1
        # Deterministic frame_id: monotonic, no skips, no resets. TemporalVerifier depends on this.

        # Zero-copy guarantee: id(frame) must equal id(FrameContext.image) downstream.
        ctx = FrameContext.model_construct(
            frame_id=self.frame_id,
            timestamp=timestamp,
            image=frame,
        )

        # High-precision mock-clock: accumulated wait, no cumulative drift.
        ideal_next_time = self._start_time + (self.frame_id * self._frame_interval)
        now = time.perf_counter()
        sleep_time = ideal_next_time - now
        if sleep_time > 0:
            time.sleep(sleep_time)
        # If sleep_time <= 0: do not sleep (catch-up behavior when processing is slow).
#Validation 2 (Phase A — Step A3: Zero-Copy Frame Identity Test)
        print("CAMERA FRAME ID:", id(ctx))
        print("CAMERA IMAGE ID:", id(ctx.image))
        return ctx
#Validation 2 (Phase A — Step A3: Zero-Copy Frame Identity Test)

# ---------------------------------------------------------------------------
# Phase B verification comments:
# - Zero-copy preserved: model_construct() used; image passed by reference; no .copy()/.tolist()
# - Timestamp captured immediately after cap.read(); acquisition time only
# - Accumulated wait logic: ideal_next_time = start_time + (frame_id * frame_interval)
# - Negative sleep_time: no sleep, immediate return (catch-up behavior)
# - No GPU usage; CPU-only (cv2 default)
# - No image mutation; frame passed through unchanged
# - No frame caching or preloading
# - No per-frame verbose logging
# ---------------------------------------------------------------------------
