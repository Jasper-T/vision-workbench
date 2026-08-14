from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from threading import RLock

import yaml

from .dataset_combinations import DatasetCombinationService
from .domain.training.models import TrainingTaskCreate, TrainingTaskRecord
from .infrastructure.filesystem.workspace import (
    BackendWorkspace,
    atomic_write_json,
    atomic_write_text,
    read_json,
    safe_resource_name,
)


class TrainingTaskService:
    def __init__(
        self,
        workspace: BackendWorkspace,
        combinations: DatasetCombinationService,
    ) -> None:
        self.workspace = workspace
        self.combinations = combinations
        self._lock = RLock()
        self._subscribers: dict[asyncio.Queue[str], asyncio.AbstractEventLoop] = {}

    def create(self, request: TrainingTaskCreate) -> TrainingTaskRecord:
        self._validate_parameters(request.parameters)
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        folder_name = f"{safe_resource_name(request.name, 'train')}--{task_id[-8:]}"
        task_dir = self.workspace.task_dir("train", folder_name)
        input_dir = task_dir / "input"

        revision = self.combinations.find_revision(request.combination_revision_id)

        generated_files: dict[str, str | None] = {"train": None, "val": None, "test": None}
        for split_name in ("train", "val", "test"):
            values = self.combinations.member_paths(revision, split_name)
            if not values:
                continue
            target = input_dir / f"{split_name}.txt"
            atomic_write_text(target, "".join(f"{path}\n" for path in values))
            generated_files[split_name] = str(target.resolve())

        data_yaml = {
            "train": generated_files["train"],
            "val": generated_files["val"],
            "names": {index: name for index, name in enumerate(revision.classes)},
        }
        if generated_files["test"]:
            data_yaml["test"] = generated_files["test"]
        atomic_write_text(
            input_dir / "data.yaml",
            yaml.safe_dump(data_yaml, allow_unicode=True, sort_keys=False),
        )
        atomic_write_json(
            input_dir / "combination-revision.json",
            revision.model_dump(mode="json"),
        )

        task = TrainingTaskRecord(
            id=task_id,
            name=request.name,
            folder_name=folder_name,
            combination_id=revision.combination_id,
            combination_revision_id=revision.id,
            dataset_ids=revision.dataset_ids,
            model_id=request.model_id,
            parameters=request.parameters,
            resource_request=request.resource_request,
        )
        atomic_write_json(task_dir / "task.json", task.model_dump(mode="json"))
        self._publish(task)
        return task

    def list(self) -> list[TrainingTaskRecord]:
        tasks: list[TrainingTaskRecord] = []
        if not self.workspace.train_tasks.is_dir():
            return tasks
        for path in self.workspace.train_tasks.glob("*/task.json"):
            try:
                tasks.append(TrainingTaskRecord.model_validate(read_json(path)))
            except (OSError, ValueError):
                continue
        return sorted(tasks, key=lambda item: item.created_at, reverse=True)

    def get(self, task_id: str) -> TrainingTaskRecord:
        task = next((item for item in self.list() if item.id == task_id), None)
        if task is None:
            raise KeyError("训练任务不存在")
        return task

    def save(self, task: TrainingTaskRecord) -> None:
        with self._lock:
            task_dir = self.workspace.task_dir("train", task.folder_name)
            atomic_write_json(task_dir / "task.json", task.model_dump(mode="json"))
        self._publish(task)

    def task_dir(self, task: TrainingTaskRecord) -> Path:
        return self.workspace.task_dir("train", task.folder_name)

    async def events(self) -> AsyncIterator[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._subscribers[queue] = asyncio.get_running_loop()
        try:
            snapshot = json.dumps(
                {"type": "snapshot", "tasks": [task.model_dump(mode="json") for task in self.list()]},
                ensure_ascii=False,
            )
            yield f"event: snapshot\ndata: {snapshot}\n\n"
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"event: task\ndata: {message}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            self._subscribers.pop(queue, None)

    def _publish(self, task: TrainingTaskRecord) -> None:
        payload = json.dumps(
            {"type": "task", "task": task.model_dump(mode="json")},
            ensure_ascii=False,
        )
        for queue, loop in tuple(self._subscribers.items()):
            loop.call_soon_threadsafe(self._enqueue, queue, payload)

    def _enqueue(self, queue: asyncio.Queue[str], payload: str) -> None:
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            self._subscribers.pop(queue, None)

    @staticmethod
    def _validate_parameters(parameters: dict) -> None:
        allowed = {
            "epochs",
            "batch",
            "imgsz",
            "workers",
            "patience",
            "optimizer",
            "cache",
            "amp",
            "seed",
            "deterministic",
            "save",
            "save_period",
            "verbose",
            "lr0",
            "lrf",
            "momentum",
            "weight_decay",
            "warmup_epochs",
            "warmup_momentum",
            "warmup_bias_lr",
            "box",
            "cls",
            "dfl",
            "hsv_h",
            "hsv_s",
            "hsv_v",
            "degrees",
            "translate",
            "scale",
            "shear",
            "perspective",
            "flipud",
            "fliplr",
            "bgr",
            "mosaic",
            "mixup",
            "cutmix",
            "close_mosaic",
            "fraction",
            "freeze",
            "multi_scale",
            "rect",
            "cos_lr",
        }
        unknown = sorted(set(parameters) - allowed)
        if unknown:
            raise ValueError(f"不支持或不允许由客户端设置的训练参数：{', '.join(unknown)}")
