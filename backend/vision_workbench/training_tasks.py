from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from threading import RLock

import yaml

from .domain.logical_datasets.models import LogicalDatasetRevisionRecord
from .domain.partitions import class_schemas_compatible, combine_partitions
from .domain.training.models import (
    TrainingDatasetSource,
    TrainingParameterValues,
    TrainingTaskCreate,
    TrainingTaskRecord,
)
from .infrastructure.filesystem.workspace import (
    BackendWorkspace,
    atomic_write_json,
    atomic_write_text,
    read_json,
    safe_resource_name,
)
from .infrastructure.model_files import model_choices
from .logical_datasets import LogicalDatasetService


class TrainingTaskService:
    def __init__(
        self,
        workspace: BackendWorkspace,
        logical_datasets: LogicalDatasetService,
    ) -> None:
        self.workspace = workspace
        self.logical_datasets = logical_datasets
        self._lock = RLock()
        self._subscribers: dict[asyncio.Queue[str], asyncio.AbstractEventLoop] = {}

    def model_choices(self) -> list[dict[str, str]]:
        return model_choices(self.workspace.settings)

    def create(self, request: TrainingTaskCreate) -> TrainingTaskRecord:
        self._validate_parameters(request.parameters)
        revisions = [self.logical_datasets.find_revision(revision_id) for revision_id in request.logical_revision_ids]
        classes = revisions[0].classes
        if any(name is None for name in classes) or revisions[0].class_ids != list(range(len(classes))):
            raise ValueError("训练需要连续类别 ID 和完整类别名称，请先转换数据集")
        if not classes:
            raise ValueError("虚拟数据集版本没有类别")
        members = []
        sources = []
        for revision in revisions:
            self.logical_datasets.verify_revision(revision)
            if not class_schemas_compatible(classes, revision.classes):
                raise ValueError("所选虚拟数据集的类别 ID、名称或顺序不一致")
            logical = self.logical_datasets.get(revision.combination_id)
            sources.append(
                TrainingDatasetSource(
                    logical_dataset_id=logical.id,
                    name=logical.display_name,
                    version=logical.version,
                    revision_id=revision.id,
                    revision_number=revision.revision_number,
                    snapshot_ids=revision.snapshot_ids,
                )
            )
            members.append(
                {name: self.logical_datasets.member_paths(revision, name) for name in ("train", "val", "test")}
            )
        partitions = combine_partitions(members)
        if not partitions["train"] or not partitions["val"]:
            raise ValueError("合并后的训练集和验证集必须非空")
        all_paths = sorted({path for values in partitions.values() for path in values}, key=str)
        counts = {"all": len(all_paths), **{name: len(values) for name, values in partitions.items()}}
        task_id = f"task_{uuid.uuid4().hex}"
        folder_name = f"{safe_resource_name(request.name, 'train')}--{task_id[-8:]}"
        task_dir = self.workspace.task_dir("train", folder_name)
        staging = self.workspace.temp / task_id
        input_dir = staging / "input"
        task = TrainingTaskRecord(
            id=task_id,
            name=request.name,
            folder_name=folder_name,
            logical_dataset_ids=list(dict.fromkeys(source.logical_dataset_id for source in sources)),
            logical_revision_ids=request.logical_revision_ids,
            data_sources=sources,
            dataset_ids=list(dict.fromkeys(dataset for revision in revisions for dataset in revision.dataset_ids)),
            classes=classes,
            input_counts=counts,
            model_id=request.model_id,
            parameters=request.parameters,
            resource_request=request.resource_request,
        )
        try:
            for name, values in {"all": all_paths, **partitions}.items():
                atomic_write_text(input_dir / f"{name}.txt", "".join(f"{path}\n" for path in values))
            config = {
                "train": str(task_dir / "input" / "train.txt"),
                "val": str(task_dir / "input" / "val.txt"),
                "names": dict(enumerate(classes)),
            }
            if partitions["test"]:
                config["test"] = str(task_dir / "input" / "test.txt")
            atomic_write_text(input_dir / "data.yaml", yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
            atomic_write_json(
                input_dir / "data-sources.json",
                {
                    "datasets": [
                        {**source.model_dump(mode="json"), "revision": revision.model_dump(mode="json")}
                        for source, revision in zip(sources, revisions)
                    ],
                    "classes": classes,
                    "counts": counts,
                },
            )
            atomic_write_json(staging / "task.json", task.model_dump(mode="json"))
            staging.replace(task_dir)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        self._publish(task)
        return task

    def verify_sources(self, task: TrainingTaskRecord) -> None:
        # Read the task's frozen selections, never a logical dataset's latest revision.
        provenance = read_json(self.task_dir(task) / "input" / "data-sources.json")
        revisions = [
            LogicalDatasetRevisionRecord.model_validate(source["revision"]) for source in provenance["datasets"]
        ]
        if [revision.id for revision in revisions] != task.logical_revision_ids:
            raise ValueError("训练输入来源与任务记录不一致")
        for revision in revisions:
            self.logical_datasets.verify_revision(revision)

    def input_file(self, task_id: str, name: str) -> Path:
        if name not in {"all.txt", "train.txt", "val.txt", "test.txt", "data.yaml", "data-sources.json"}:
            raise FileNotFoundError("任务输入文件不存在")
        return self.task_dir(self.get(task_id)) / "input" / name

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
        TrainingParameterValues.model_validate(parameters)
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
