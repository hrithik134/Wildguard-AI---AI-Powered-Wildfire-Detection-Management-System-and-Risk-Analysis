"""
Phase G: Sensor fusion. Deterministic weighted fusion of vision confidence
and environmental risk. Timestamp-anchored (refined.timestamp only);
logarithmic gas, DeltaGas spike, 30-30-30 calibration. O(1) memory.
"""
from __future__ import annotations

import logging
import math
from typing import Optional

from pydantic import BaseModel

from wildguard_ai.core.contracts import SensorData
from wildguard_ai.core.secondary_classifier import RefinedResult

# Defaults for normalization thresholds (30-30-30 aligned)
DEFAULT_TEMP_MIN = 0.0
DEFAULT_TEMP_MAX = 45.0
DEFAULT_HUM_MIN = 0.0
DEFAULT_HUM_MAX = 100.0
DEFAULT_WIND_MIN = 0.0
DEFAULT_WIND_MAX = 60.0
DEFAULT_GAS_MAX = 1000.0
STALENESS_SECONDS = 5.0
DELTAGAS_RATIO_THRESHOLD = 0.2
DELTAGAS_TIME_SECONDS = 10.0


class FinalRiskResult(BaseModel):
    """Fused risk output: final_score clamped [0,1], vision_conf, sensor_risk. No image."""
    frame_id: int
    timestamp: float
    boxes: list[tuple[int, int, int, int]]
    final_score: float
    vision_conf: float
    sensor_risk: float
    class_label: str


class SensorFusionEngine:
    """
    Fuses RefinedResult confidence with optional SensorData. All time logic
    uses refined.timestamp (no system clock) for vision-sensor consistency
    and CPU slowdown immunity.
    """

    def __init__(self, config: dict) -> None:
        self.logger = logging.getLogger(__name__)
        self._previous_gas_value: Optional[float] = None
        self._previous_timestamp: Optional[float] = None

        fusion = config.get("fusion") or {}
        w_vision = float(fusion.get("w_vision", 0.8))
        w_env = float(fusion.get("w_env", 0.2))
        total = w_vision + w_env
        if abs(total - 1.0) > 1e-6:
            self.logger.warning("fusion weights do not sum to 1.0 (%.4f); normalizing", total)
            w_vision /= total
            w_env /= total
        self.w_vision = w_vision
        self.w_env = w_env

        weights = fusion.get("sensor_weights") or {}
        w_t = float(weights.get("temperature", 0.25))
        w_h = float(weights.get("humidity", 0.25))
        w_w = float(weights.get("wind", 0.25))
        w_g = float(weights.get("gas", 0.25))
        w_sum = w_t + w_h + w_w + w_g
        if abs(w_sum - 1.0) > 1e-6 and w_sum > 0:
            w_t /= w_sum
            w_h /= w_sum
            w_w /= w_sum
            w_g /= w_sum
        self.sensor_weights = {"temperature": w_t, "humidity": w_h, "wind": w_w, "gas": w_g}

        env = fusion.get("normalization") or {}
        self._temp_min = float(env.get("temp_min", DEFAULT_TEMP_MIN))
        self._temp_max = float(env.get("temp_max", DEFAULT_TEMP_MAX))
        self._hum_min = float(env.get("hum_min", DEFAULT_HUM_MIN))
        self._hum_max = float(env.get("hum_max", DEFAULT_HUM_MAX))
        self._wind_min = float(env.get("wind_min", DEFAULT_WIND_MIN))
        self._wind_max = float(env.get("wind_max", DEFAULT_WIND_MAX))
        self._gas_max = float(env.get("gas_max", DEFAULT_GAS_MAX))

        self._log_303030_calibration()
        self.logger.info("SensorFusionEngine initialized: w_vision=%.2f w_env=%.2f", self.w_vision, self.w_env)
        self.logger.info("Logarithmic gas normalization enabled")

    def _log_303030_calibration(self) -> None:
        """At init: verify 30-30-30 yields sensor_risk >= 0.8. Log only."""
        temp_n = (30.0 - self._temp_min) / (self._temp_max - self._temp_min) if self._temp_max > self._temp_min else 0.0
        hum_n = 1.0 - (30.0 - self._hum_min) / (self._hum_max - self._hum_min) if self._hum_max > self._hum_min else 0.0
        wind_n = (30.0 - self._wind_min) / (self._wind_max - self._wind_min) if self._wind_max > self._wind_min else 0.0
        temp_n = max(0.0, min(1.0, temp_n))
        hum_n = max(0.0, min(1.0, hum_n))
        wind_n = max(0.0, min(1.0, wind_n))
        risk = (
            self.sensor_weights["temperature"] * temp_n
            + self.sensor_weights["humidity"] * hum_n
            + self.sensor_weights["wind"] * wind_n
            + self.sensor_weights["gas"] * 0.0
        )
        if risk >= 0.8:
            self.logger.info("30-30-30 Rule Calibration Verified: Temp>=30C + Hum<=30%% + Wind>=30 -> risk>=0.8")
        else:
            self.logger.warning("30-30-30 calibration: current thresholds yield risk=%.2f (target >= 0.8)", risk)

    def fuse(self, refined: RefinedResult, sensor: Optional[SensorData]) -> FinalRiskResult:
        """
        Fuse vision confidence with optional sensor. Always returns FinalRiskResult.
        Timestamp anchor: current_time = refined.timestamp (no system clock).
        """
        vision_conf = max(0.0, min(1.0, refined.confidence))
        current_time = refined.timestamp

        if sensor is None:
            self.logger.warning("Sensor fallback: sensor None; using vision-only")
            return FinalRiskResult(
                frame_id=refined.frame_id,
                timestamp=refined.timestamp,
                boxes=refined.boxes.copy(),
                final_score=vision_conf,
                vision_conf=vision_conf,
                sensor_risk=0.0,
                class_label=refined.class_label,
            )

        last_update = getattr(sensor, "last_update", None)
        if last_update is not None and (current_time - last_update) > STALENESS_SECONDS:
            self.logger.warning("Sensor stale (current_time - last_update > 5s); using vision-only")
            return FinalRiskResult(
                frame_id=refined.frame_id,
                timestamp=refined.timestamp,
                boxes=refined.boxes.copy(),
                final_score=vision_conf,
                vision_conf=vision_conf,
                sensor_risk=0.0,
                class_label=refined.class_label,
            )

        # DeltaGas rapid spike
        current_gas = float(sensor.gas)
        if self._previous_gas_value is not None and self._previous_timestamp is not None:
            if self._previous_gas_value > 0:
                delta_ratio = (self._previous_gas_value - current_gas) / self._previous_gas_value
            else:
                delta_ratio = 0.0
            delta_time = current_time - self._previous_timestamp
            if delta_ratio >= DELTAGAS_RATIO_THRESHOLD and delta_time <= DELTAGAS_TIME_SECONDS:
                self.logger.info("DeltaGas spike detected: rapid gas drop within 10s")
                self._previous_gas_value = current_gas
                self._previous_timestamp = current_time
                return FinalRiskResult(
                    frame_id=refined.frame_id,
                    timestamp=refined.timestamp,
                    boxes=refined.boxes.copy(),
                    final_score=max(0.0, min(1.0, self.w_vision * vision_conf + self.w_env * 1.0)),
                    vision_conf=vision_conf,
                    sensor_risk=1.0,
                    class_label=refined.class_label,
                )

        # Normalize env
        temp_range = self._temp_max - self._temp_min
        temp_n = (sensor.temperature - self._temp_min) / temp_range if temp_range > 0 else 0.0
        temp_n = max(0.0, min(1.0, temp_n))

        hum_range = self._hum_max - self._hum_min
        hum_n = 1.0 - (sensor.humidity - self._hum_min) / hum_range if hum_range > 0 else 0.0
        hum_n = max(0.0, min(1.0, hum_n))

        wind_val = sensor.wind if sensor.wind is not None else 0.0
        wind_range = self._wind_max - self._wind_min
        wind_n = (wind_val - self._wind_min) / wind_range if wind_range > 0 else 0.0
        wind_n = max(0.0, min(1.0, wind_n))

        if self._gas_max > 0:
            log_denom = math.log(1.0 + self._gas_max)
            gas_n = math.log(1.0 + max(0.0, current_gas)) / log_denom if log_denom > 0 else 0.0
        else:
            gas_n = 0.0
        gas_n = max(0.0, min(1.0, gas_n))

        sensor_risk = (
            self.sensor_weights["temperature"] * temp_n
            + self.sensor_weights["humidity"] * hum_n
            + self.sensor_weights["wind"] * wind_n
            + self.sensor_weights["gas"] * gas_n
        )
        sensor_risk = max(0.0, min(1.0, sensor_risk))

        final_score = self.w_vision * vision_conf + self.w_env * sensor_risk
        final_score = max(0.0, min(1.0, final_score))

        self._previous_gas_value = current_gas
        self._previous_timestamp = current_time

        return FinalRiskResult(
            frame_id=refined.frame_id,
            timestamp=refined.timestamp,
            boxes=refined.boxes.copy(),
            final_score=final_score,
            vision_conf=vision_conf,
            sensor_risk=sensor_risk,
            class_label=refined.class_label,
        )


# ---------------------------------------------------------------------------
# Phase G verification comments:
# - Timestamp from RefinedResult only (current_time = refined.timestamp)
# - No system clock used
# - Only previous_gas_value and previous_timestamp stored
# - No sensor history arrays
# - Logarithmic gas normalization used
# - DeltaGas override implemented (20% drop in <=10s -> sensor_risk=1.0)
# - 30-30-30 calibration logged at init
# - Fallback when sensor None or stale
# - final_score clamped to [0,1]
# - O(1) memory; CPU minimal
# ---------------------------------------------------------------------------
