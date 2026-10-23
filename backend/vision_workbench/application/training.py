from __future__ import annotations

from pathlib import Path

from ..domain.training.models import TrainingTaskCreate
from .ports import SchedulerPort, TrainingResultPort, TrainingTaskStore


class TrainingApplicationService:
    def __init__(
        self,
        tasks: TrainingTaskStore,
        results: TrainingResultPort,
        scheduler: SchedulerPort,
    ) -> None:
        self.tasks = tasks
        self.results = results
        self.scheduler = scheduler

    def start(self) -> None:
        self.scheduler.start()

    def stop(self) -> None:
        self.scheduler.stop()

    def options(self):
        return {"models": self.tasks.model_choices(), "resources": self.scheduler.snapshot()}

    def submit(self, request: TrainingTaskCreate):
        task = self.tasks.create(request)
        self.scheduler.notify()
        return task

    def list(self):
        return self.tasks.list()

    def get(self, task_id: str):
        return self.tasks.get(task_id)

    def cancel(self, task_id: str):
        return self.scheduler.cancel(task_id)

    def events(self):
        return self.tasks.events()

    def input_file(self, task_id: str, name: str):
        return self.tasks.input_file(task_id, name)

    def args(self, task_id: str):
        return self.results.args(task_id)

    def metrics(self, task_id: str):
        return self.results.metrics(task_id)

    def logs(self, task_id: str, tail: int = 500):
        return self.results.logs(task_id, tail=tail)

    def artifacts(self, task_id: str):
        return self.results.artifacts(task_id)

    def artifact_path(self, task_id: str, artifact_path: str) -> Path:
        return self.results.artifact_path(task_id, artifact_path)

    def archive(self, task_id: str) -> Path:
        return self.results.archive(task_id)
