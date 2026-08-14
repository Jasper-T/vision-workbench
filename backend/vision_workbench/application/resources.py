from __future__ import annotations

from ..config import Settings
from .ports import SchedulerPort


class ResourceApplicationService:
    def __init__(self, settings: Settings, scheduler: SchedulerPort) -> None:
        self.settings = settings
        self.scheduler = scheduler

    def snapshot(self) -> dict:
        snapshot = self.scheduler.snapshot().model_dump(mode="json")
        snapshot["storage"] = {
            "data_root": str(self.settings.data_root),
            "model_root": str(self.settings.model_root),
            "inference_root": str(self.settings.inference_root),
            "workspace": str(self.settings.home),
        }
        return snapshot
