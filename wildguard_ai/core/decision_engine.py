"""
Phase H: Decision engine. Deterministic severity classification with hysteresis,
sticky CRITICAL de-escalation, elevated consecutive trigger, and DeltaGas
force-alert override. O(1) memory; no system clock.
"""
from __future__ import annotations

import logging
from pydantic import BaseModel

from wildguard_ai.core.sensor_fusion import FinalRiskResult

DEFAULT_LOW_THRESHOLD = 0.3
DEFAULT_ELEVATED_THRESHOLD = 0.6
DEFAULT_CRITICAL_THRESHOLD = 0.8
DEFAULT_HYSTERESIS_MARGIN = 0.05
DEFAULT_ELEVATED_FRAMES_REQUIRED = 3
DEFAULT_CRITICAL_DECAY_FRAMES = 30


class DecisionResult(BaseModel):
    """Decision output: severity, alert_trigger, no image. Does not mutate FinalRiskResult."""
    frame_id: int
    timestamp: float
    final_score: float
    severity_level: str
    alert_trigger: bool
    vision_conf: float
    sensor_risk: float


class DecisionEngine:
    """
    Maps FinalRiskResult.final_score to severity with hysteresis and
    persistence-based de-escalation. DeltaGas (sensor_risk==1.0) forces
    CRITICAL and alert immediately, bypassing elevated counter and hysteresis.
    """

    def __init__(self, config: dict) -> None:
        self.logger = logging.getLogger(__name__)
        decision = config.get("decision") or {}

        self._low = float(decision.get("low_threshold", DEFAULT_LOW_THRESHOLD))
        self._elevated = float(decision.get("elevated_threshold", DEFAULT_ELEVATED_THRESHOLD))
        self._critical = float(decision.get("critical_threshold", DEFAULT_CRITICAL_THRESHOLD))
        self._margin = float(decision.get("hysteresis_margin", DEFAULT_HYSTERESIS_MARGIN))
        self._elevated_frames = int(decision.get("elevated_frames_required", DEFAULT_ELEVATED_FRAMES_REQUIRED))
        self._critical_decay_frames = int(decision.get("critical_decay_frames", DEFAULT_CRITICAL_DECAY_FRAMES))

        if self._low >= self._elevated or self._elevated >= self._critical:
            self.logger.warning("Decision thresholds misconfigured; using safe order")
            self._low = min(self._low, 0.4)
            self._elevated = max(self._low + 0.01, min(self._elevated, 0.7))
            self._critical = max(self._elevated + 0.01, min(self._critical, 1.0))

        self.previous_state: str = "SAFE"
        self.elevated_counter: int = 0
        self.deescalation_counter: int = 0

        self.logger.info(
            "DecisionEngine initialized: low=%.2f elevated=%.2f critical=%.2f hysteresis_margin=%.2f",
            self._low,
            self._elevated,
            self._critical,
            self._margin,
        )

    def evaluate(self, risk: FinalRiskResult) -> DecisionResult:
        """
        Evaluate risk into severity and alert_trigger. Always returns DecisionResult.
        DeltaGas override: sensor_risk==1.0 forces CRITICAL + alert, bypasses counters and hysteresis.
        """
        score = max(0.0, min(1.0, risk.final_score))

        # DeltaGas force-alert override: Phase G sets sensor_risk=1.0 for rapid gas drop.
        # Bypasses elevated counter and hysteresis delay for immediate CRITICAL + alert.
        if risk.sensor_risk >= 1.0:
            self.previous_state = "CRITICAL"
            self.elevated_counter = 0
            self.deescalation_counter = 0
            self.logger.info("Force-alert override: DeltaGas spike -> CRITICAL + alert_trigger")
            return DecisionResult(
                frame_id=risk.frame_id,
                timestamp=risk.timestamp,
                final_score=risk.final_score,
                severity_level="CRITICAL",
                alert_trigger=True,
                vision_conf=risk.vision_conf,
                sensor_risk=risk.sensor_risk,
            )

        low_bound = self._low - self._margin
        elevated_bound = self._elevated - self._margin
        critical_bound = self._critical - self._margin

        # State transition: escalation immediate; de-escalation with hysteresis and sticky CRITICAL.
        if self.previous_state == "CRITICAL":
            if score >= critical_bound:
                self.deescalation_counter = 0
                new_state = "CRITICAL"
            else:
                self.deescalation_counter += 1
                if self.deescalation_counter >= self._critical_decay_frames:
                    new_state = "ELEVATED"
                    self.deescalation_counter = 0
                    self.logger.info("De-escalation: CRITICAL -> ELEVATED after %s consecutive low frames", self._critical_decay_frames)
                else:
                    new_state = "CRITICAL"
        elif self.previous_state == "ELEVATED":
            self.deescalation_counter = 0
            if score >= self._critical:
                new_state = "CRITICAL"
            elif score < elevated_bound:
                new_state = "LOW_RISK"
                self.elevated_counter = 0
            else:
                new_state = "ELEVATED"
        elif self.previous_state == "LOW_RISK":
            self.deescalation_counter = 0
            if score >= self._critical:
                new_state = "CRITICAL"
            elif score >= self._elevated:
                new_state = "ELEVATED"
            elif score < low_bound:
                new_state = "SAFE"
                self.elevated_counter = 0
            else:
                new_state = "LOW_RISK"
        else:
            self.deescalation_counter = 0
            if score >= self._critical:
                new_state = "CRITICAL"
            elif score >= self._elevated:
                new_state = "ELEVATED"
            elif score >= self._low:
                new_state = "LOW_RISK"
            else:
                new_state = "SAFE"
            self.elevated_counter = 0

        # Elevated consecutive trigger: alert only after sustained ELEVATED.
        if new_state == "ELEVATED":
            self.elevated_counter += 1
            alert_trigger = self.elevated_counter >= self._elevated_frames
            if alert_trigger and self.elevated_counter == self._elevated_frames:
                self.logger.info("Alert trigger: ELEVATED for %s consecutive frames", self._elevated_frames)
        else:
            if new_state != "ELEVATED":
                self.elevated_counter = 0
            alert_trigger = new_state == "CRITICAL"

        if self.previous_state != new_state:
            self.logger.info("State transition: %s -> %s", self.previous_state, new_state)

        self.previous_state = new_state

        return DecisionResult(
            frame_id=risk.frame_id,
            timestamp=risk.timestamp,
            final_score=risk.final_score,
            severity_level=new_state,
            alert_trigger=alert_trigger,
            vision_conf=risk.vision_conf,
            sensor_risk=risk.sensor_risk,
        )


# ---------------------------------------------------------------------------
# Phase H verification comments:
# - O(1) memory: only previous_state, elevated_counter, deescalation_counter
# - No history arrays
# - Hysteresis (dead-band) for de-escalation
# - Sticky CRITICAL (critical_decay_frames consecutive below bound)
# - Elevated consecutive trigger (elevated_frames_required)
# - DeltaGas override (sensor_risk==1.0 -> CRITICAL + alert)
# - No system clock
# - No smoothing filters
# - Deterministic
# - CPU negligible
# ---------------------------------------------------------------------------
