"""
Phase I: LoRa transmitter. Sends raw binary bytes; stub when hardware absent.
No JSON; no string encoding. Does not raise.
"""
from __future__ import annotations

import logging
from typing import Any


class LoRaTransmitter:
    """
    Sends raw bytes over LoRa. Returns True/False; does not raise.
    Stub: when hardware not present, returns configurable success or failure.
    """

    def __init__(self, config: dict) -> None:
        self.logger = logging.getLogger(__name__)
        lora = config.get("lora") or {}
        self.spreading_factor = int(lora.get("spreading_factor", 10))
        self._frequency = lora.get("frequency")
        self._bandwidth = lora.get("bandwidth")
        self._stub_success = lora.get("stub_success", True)
        self.logger.info("LoRaTransmitter initialized: spreading_factor=%s", self.spreading_factor)

    def send(self, data: bytes) -> bool:
        """
        Send raw binary data. Returns True on success, False on failure.
        Does not raise. Stub: no hardware implemented; returns stub result.
        """
        try:
            if not isinstance(data, bytes):
                self.logger.error("LoRa send: data must be bytes")
                return False
            # Stub: no hardware driver; log and return configured stub result.
            if self._stub_success:
                self.logger.info("LoRa transmission success (stub): %s bytes", len(data))
                return True
            self.logger.warning("LoRa transmission failure (stub)")
            return False
        except Exception as e:
            self.logger.error("LoRa send error: %s", e)
            return False
