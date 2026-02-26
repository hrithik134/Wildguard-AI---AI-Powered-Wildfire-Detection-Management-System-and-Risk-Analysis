"""
Phase C: Motion gating. Lightweight proxy-based motion detection with
illumination filter and adaptive background. Zero mutation of FrameContext.image; O(1) memory.
"""
import logging
import cv2

from wildguard_ai.core.contracts import FrameContext

# Safe defaults when config keys missing (do not hardcode in logic; load or default here)
DEFAULT_PROXY_WIDTH = 320
DEFAULT_PROXY_HEIGHT = 240
DEFAULT_MOTION_THRESHOLD = 0.02
DEFAULT_BRIGHTNESS_THRESHOLD = 30.0
DEFAULT_GLOBAL_MOTION_THRESHOLD = 0.5
DEFAULT_DIFF_THRESHOLD = 25


class MotionGater:
    """
    Compute gate: returns should_infer(frame) -> bool. Uses proxy resolution,
    OpenCV absdiff/countNonZero, global illumination filter, and adaptive
    background update every frame. Does not modify frame.image.
    """

    def __init__(self, config: dict) -> None:
        self.logger = logging.getLogger(__name__)
        motion = config.get("motion") or {}

        self._threshold = motion.get("threshold")
        if self._threshold is None:
            self._threshold = DEFAULT_MOTION_THRESHOLD
            self.logger.warning("motion.threshold missing; using default %s", DEFAULT_MOTION_THRESHOLD)

        self._proxy_width = motion.get("proxy_width")
        self._proxy_height = motion.get("proxy_height")
        if self._proxy_width is None or self._proxy_height is None:
            self._proxy_width = DEFAULT_PROXY_WIDTH
            self._proxy_height = DEFAULT_PROXY_HEIGHT
            self.logger.warning(
                "motion.proxy_width/height missing; using default %sx%s",
                DEFAULT_PROXY_WIDTH,
                DEFAULT_PROXY_HEIGHT,
            )

        self._brightness_threshold = motion.get("brightness_threshold")
        if self._brightness_threshold is None:
            self._brightness_threshold = DEFAULT_BRIGHTNESS_THRESHOLD
            self.logger.warning(
                "motion.brightness_threshold missing; using default %s",
                DEFAULT_BRIGHTNESS_THRESHOLD,
            )

        self._global_motion_threshold = motion.get("global_motion_threshold")
        if self._global_motion_threshold is None:
            self._global_motion_threshold = DEFAULT_GLOBAL_MOTION_THRESHOLD
            self.logger.warning(
                "motion.global_motion_threshold missing; using default %s",
                DEFAULT_GLOBAL_MOTION_THRESHOLD,
            )

        self._diff_threshold = motion.get("diff_threshold")
        if self._diff_threshold is None:
            self._diff_threshold = DEFAULT_DIFF_THRESHOLD

        self._previous_proxy_frame = None  # small proxy array (H, W)
        self._previous_proxy_shape: tuple[int, int] | None = None
        self._frames_seen = 0
        self._frames_passed = 0
        self._frames_skipped = 0
        self._illumination_filter_count = 0

        self.logger.info(
            "MotionGater initialized: proxy=%sx%s threshold=%s brightness_threshold=%s global_motion_threshold=%s",
            self._proxy_width,
            self._proxy_height,
            self._threshold,
            self._brightness_threshold,
            self._global_motion_threshold,
        )

    def _build_proxy(self, frame: FrameContext) -> cv2.Mat | None:
        """Build grayscale proxy at proxy resolution. Does not modify frame.image."""
        try:
            # Zero-copy preserved: full-resolution frame not modified; we only read from it.
            gray = cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY)
            # Fixed proxy size; aspect may differ from source.
            proxy = cv2.resize(gray, (self._proxy_width, self._proxy_height))
            return proxy
        except Exception as e:
            self.logger.error("Proxy creation failed: %s", e)
            return None

    def should_infer(self, frame: FrameContext) -> bool:
        print("MOTION IMAGE ID:", id(frame.image))
        print("--------------------------------------------------")
        # First frame or resolution change: store proxy, return False.
        current_proxy = self._build_proxy(frame)
        if current_proxy is None:
            return False

        h, w = frame.image.shape[:2]
        current_shape = (w, h)
        if self._previous_proxy_frame is not None and self._previous_proxy_shape != current_shape:
            self.logger.warning("Frame resolution change detected; resetting baseline")
            self._previous_proxy_frame = None
            self._previous_proxy_shape = None

        if self._previous_proxy_frame is None:
            self._previous_proxy_frame = current_proxy.copy()
            self._previous_proxy_shape = current_shape
            self._frames_seen += 1
            self._frames_skipped += 1
            return False

        # OpenCV C++ path only: absdiff, threshold, countNonZero.
        diff = cv2.absdiff(self._previous_proxy_frame, current_proxy)
        _, mask = cv2.threshold(
            diff, self._diff_threshold, 255, cv2.THRESH_BINARY
        )
        changed_pixels = cv2.countNonZero(mask)
        total_proxy_pixels = self._proxy_width * self._proxy_height
        motion_ratio = changed_pixels / total_proxy_pixels

        # Global illumination filter (cloud guard).
        mean_prev = cv2.mean(self._previous_proxy_frame)[0]
        mean_curr = cv2.mean(current_proxy)[0]
        brightness_delta = abs(mean_curr - mean_prev)

        # Adaptive background update every frame (ghost prevention).
        self._previous_proxy_frame = current_proxy.copy()
        self._previous_proxy_shape = current_shape

        if motion_ratio > self._global_motion_threshold and brightness_delta > self._brightness_threshold:
            self._illumination_filter_count += 1
            self._frames_seen += 1
            self._frames_skipped += 1
            return False

        self._frames_seen += 1
        if motion_ratio >= self._threshold:
            self._frames_passed += 1
            return True
        self._frames_skipped += 1
        return False


# ---------------------------------------------------------------------------
# Phase C verification comments:
# - No modification of FrameContext.image; read-only access to frame.image
# - No .copy() on full-resolution frame; only small proxy is copied for storage
# - Only one previous_proxy stored (_previous_proxy_frame)
# - No frame history lists; only scalar counters
# - OpenCV absdiff and countNonZero used for motion
# - Illumination filter applied when motion_ratio > global_motion_threshold and brightness_delta > brightness_threshold
# - Background updated every frame (previous_proxy = current_proxy at end of each call)
# - CPU-only; no GPU
# - O(1) memory
# - No AI inference; no temporal logic
# ---------------------------------------------------------------------------
