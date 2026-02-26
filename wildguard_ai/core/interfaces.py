"""
Phase A: Abstract base interfaces only. No implementation or hardware code.
"""
from abc import ABC, abstractmethod

from .contracts import AlertPayload, FrameContext, SensorData


class BaseCamera(ABC):
    @abstractmethod
    def read(self) -> FrameContext:
        pass


class BaseSensor(ABC):
    @abstractmethod
    def read(self) -> SensorData:
        pass


class BaseCommunicator(ABC):
    @abstractmethod
    def send(self, alert: AlertPayload) -> None:
        pass
