"""
Phase A: Pydantic v2 data contracts. No frame creation or processing logic.
"""
from __future__ import annotations

import numpy as np
from pydantic import BaseModel, ConfigDict, field_validator


# ---------------------------------------------------------------------------
# FrameContext: zero-copy enforcement.
# Image is stored by reference; no .tolist(), no coercion, no copy.
# Downstream must not mutate the array. Use model_construct() when building
# to skip validation and avoid hidden NumPy copies.
# ---------------------------------------------------------------------------
class FrameContext(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    frame_id: int
    timestamp: float
    image: np.ndarray


class SensorData(BaseModel):
    temperature: float
    humidity: float
    gas: float
    wind: float | None = None

    @field_validator("temperature", "humidity", "gas", "wind", mode="before")
    @classmethod
    def reject_strings(cls, v):
        if v is None:
            return v
        if isinstance(v, str):
            raise ValueError("String input not allowed")
        return v


class AlertPayload(BaseModel):
    node_id: str
    event: str
    confidence: float
    severity: int
    lat: float
    lon: float
    battery: float
    timestamp: float

    @field_validator("confidence")
    @classmethod
    def confidence_in_range(cls, v: float) -> float:
        if not 0 <= v <= 1:
            raise ValueError("confidence must be in [0, 1]")
        return v

    @field_validator("severity")
    @classmethod
    def severity_int(cls, v) -> int:
        if not isinstance(v, int):
            raise ValueError("severity must be int")
        return v
