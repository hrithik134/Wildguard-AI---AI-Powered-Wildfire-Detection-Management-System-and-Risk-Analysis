"""
Phase I: Alert packaging and LoRa. DecisionResult to AlertPayload; compact binary
serialization (little-endian); transmission rules; duplicate suppression; bounded retry.
Uses decision.timestamp only (no system clock). O(1) memory.
"""
from __future__ import annotations

import logging
import struct
from typing import Any

from wildguard_ai.core.contracts import AlertPayload
from wildguard_ai.core.decision_engine import DecisionResult

# Little-endian for struct.pack: cross-device decode (e.g. Pi 5, gateways).
ENDIAN = "<"
DEFAULT_RESEND_INTERVAL = 600.0
DEFAULT_MAX_RETRIES = 3
SEVERITY_MAP = {"SAFE": 0, "LOW_RISK": 1, "ELEVATED": 2, "CRITICAL": 3}


class AlertManager:
    """
    Converts DecisionResult to AlertPayload, serializes to binary, sends via
    transmitter.send(bytes). Duplicate suppression and resend interval; bounded retries.
    """

    def __init__(self, config: dict, transmitter: Any) -> None:
        self.logger = logging.getLogger(__name__)
        self._transmitter = transmitter
        alert_cfg = config.get("alert") or config.get("lora") or config
        self._node_id = str(alert_cfg.get("node_id", "node_0"))
        self._latitude = float(alert_cfg.get("latitude", 0.0))
        self._longitude = float(alert_cfg.get("longitude", 0.0))
        self._resend_interval = float(alert_cfg.get("resend_interval", DEFAULT_RESEND_INTERVAL))
        self._max_retries = int(alert_cfg.get("max_retries", DEFAULT_MAX_RETRIES))

        self.last_sent_state: str = ""
        self.last_sent_timestamp: float = 0.0
        self.retry_counter: int = 0
        self._payload_size_logged = False
        self._suppress_count = 0

        self.logger.info(
            "AlertManager initialized: node_id=%s endianness=little (%s)",
            self._node_id,
            ENDIAN,
        )

    def serialize_to_binary(self, payload: AlertPayload, decision: DecisionResult) -> bytes:
        """
        Pack to fixed binary format. Little-endian (<). Size < 50 bytes.
        Order: severity uint8, final_score*100 uint16, vision_conf*100 uint16,
        sensor_risk*100 uint16, lat*1e6 int32, lon*1e6 int32, battery*100 uint16,
        timestamp (int seconds) uint32.
        """
        sev = SEVERITY_MAP.get(decision.severity_level, 0)
        sev = max(0, min(3, sev))
        fs = max(0, min(1.0, decision.final_score))
        vc = max(0, min(1.0, decision.vision_conf))
        sr = max(0, min(1.0, decision.sensor_risk))
        ts_sec = int(max(0, payload.timestamp))
        lat_int = int(payload.lat * 1e6)
        lon_int = int(payload.lon * 1e6)
        bat = max(0, min(1.0, payload.battery))
        data = struct.pack(
            ENDIAN + "B H H H i i H I",
            sev,
            int(fs * 100),
            int(vc * 100),
            int(sr * 100),
            lat_int,
            lon_int,
            int(bat * 100),
            ts_sec,
        )
        if not self._payload_size_logged:
            self.logger.info("Alert payload size: %s bytes", len(data))
            self._payload_size_logged = True
        return data

    def process(self, decision: DecisionResult, battery_level: float) -> None:
        """
        Decide whether to send; build payload; serialize; send. Uses decision.timestamp
        only (no system clock). Never blocks indefinitely; never returns payload.
        """
        current_time = decision.timestamp
        state = decision.severity_level
        # Would send: (1) CRITICAL state transition, (2) ELEVATED with alert_trigger, (3) CRITICAL ongoing and resend time
        would_send = (
            (state == "CRITICAL" and (self.last_sent_state != "CRITICAL" or (current_time - self.last_sent_timestamp) >= self._resend_interval))
            or (state == "ELEVATED" and decision.alert_trigger)
        )
        if not would_send:
            return
        # Duplicate suppression: same state and within resend interval
        if self.last_sent_state == state and (current_time - self.last_sent_timestamp) < self._resend_interval:
            self._suppress_count += 1
            if self._suppress_count == 1 or self._suppress_count % 10 == 0:
                self.logger.info("Duplicate suppression: same state within resend interval (count=%s)", self._suppress_count)
            return

        severity_int = SEVERITY_MAP.get(decision.severity_level, 0)
        payload = AlertPayload(
            node_id=self._node_id,
            event="wildfire_alert",
            confidence=max(0.0, min(1.0, decision.final_score)),
            severity=severity_int,
            lat=self._latitude,
            lon=self._longitude,
            battery=max(0.0, min(1.0, battery_level)),
            timestamp=decision.timestamp,
        )

        try:
            binary = self.serialize_to_binary(payload, decision)
        except Exception as e:
            self.logger.error("Alert serialization failed: %s", e)
            return

        for attempt in range(self._max_retries + 1):
            try:
                ok = self._transmitter.send(binary)
            except Exception as e:
                self.logger.error("Transmitter send error: %s", e)
                ok = False
            if ok:
                self.retry_counter = 0
                self.last_sent_state = state
                self.last_sent_timestamp = current_time
                self.logger.info("Transmission success")
                return
            self.retry_counter += 1
            self.logger.warning("Transmission failure (attempt %s)", self.retry_counter)
            if self.retry_counter >= self._max_retries:
                self.logger.critical("Max retries exceeded; resetting retry counter")
                self.retry_counter = 0
                return


# ---------------------------------------------------------------------------
# Phase I verification: explicit endianness (<); struct.pack format fixed;
# payload < 50 bytes; quantization applied; duplicate suppression; resend
# interval; retry bounded; no JSON; no system clock; constant memory;
# no history arrays; CPU negligible
# ---------------------------------------------------------------------------
