from __future__ import annotations

import uuid

from .domain.common import utc_now
from .domain.model_versions import (
    ModelCreate,
    ModelRecord,
    ModelVersionCreate,
    ModelVersionRecord,
)
from .infrastructure.filesystem.workspace import BackendWorkspace, atomic_write_json, read_json, safe_resource_name
from .training_tasks import TrainingTaskService


class ModelRegistry:
    def __init__(self, workspace: BackendWorkspace, tasks: TrainingTaskService) -> None:
        self.workspace = workspace
        self.tasks = tasks

    def create(self, request: ModelCreate) -> ModelRecord:
        model_id = f"model_{uuid.uuid4().hex[:12]}"
        model = ModelRecord(
            id=model_id,
            name=safe_resource_name(request.name, "model"),
            display_name=request.display_name.strip() or request.name.strip(),
        )
        atomic_write_json(
            self.workspace._child(self.workspace.models, model_id) / "model.json", model.model_dump(mode="json")
        )
        return model

    def list(self) -> list[ModelRecord]:
        values: list[ModelRecord] = []
        for path in self.workspace.models.glob("*/model.json"):
            try:
                values.append(ModelRecord.model_validate(read_json(path)))
            except (OSError, ValueError):
                continue
        return sorted(values, key=lambda item: item.updated_at, reverse=True)

    def get(self, model_id: str) -> ModelRecord:
        path = self.workspace._child(self.workspace.models, model_id) / "model.json"
        if not path.is_file():
            raise KeyError("模型不存在")
        return ModelRecord.model_validate(read_json(path))

    def publish(self, model_id: str, request: ModelVersionCreate) -> ModelVersionRecord:
        model = self.get(model_id)
        task = self.tasks.get(request.source_task_id)
        if task.status != "completed":
            raise ValueError("只有已完成训练任务的权重可以发布为模型版本")
        weight_path = self.tasks.task_dir(task) / "weights" / f"{request.weight_kind}.pt"
        if not weight_path.is_file():
            raise ValueError(f"训练任务没有生成 {request.weight_kind}.pt")
        existing = self.versions(model_id)
        if any(item.version == request.version for item in existing):
            raise ValueError(f"模型版本已存在：{request.version}")
        version_id = f"version_{uuid.uuid4().hex[:12]}"
        version = ModelVersionRecord(
            id=version_id,
            model_id=model_id,
            version=request.version,
            display_name=request.display_name.strip() or f"{model.display_name} {request.version}",
            source_task_id=task.id,
            weight_kind=request.weight_kind,
            weight_path=str(weight_path.resolve()),
            dataset_ids=task.dataset_ids,
            logical_revision_ids=task.logical_revision_ids,
            snapshot_ids=list(
                dict.fromkeys(snapshot for source in task.data_sources for snapshot in source.snapshot_ids)
            ),
        )
        versions_dir = self.workspace._child(self.workspace.models, model_id) / "versions"
        atomic_write_json(versions_dir / f"{version_id}.json", version.model_dump(mode="json"))
        model.version_ids.append(version_id)
        model.updated_at = utc_now()
        atomic_write_json(
            self.workspace._child(self.workspace.models, model_id) / "model.json", model.model_dump(mode="json")
        )
        return version

    def versions(self, model_id: str) -> list[ModelVersionRecord]:
        self.get(model_id)
        root = self.workspace._child(self.workspace.models, model_id) / "versions"
        values: list[ModelVersionRecord] = []
        if root.is_dir():
            for path in root.glob("*.json"):
                try:
                    values.append(ModelVersionRecord.model_validate(read_json(path)))
                except (OSError, ValueError):
                    continue
        return sorted(values, key=lambda item: item.created_at, reverse=True)

    def get_version(self, model_id: str, version_id: str) -> ModelVersionRecord:
        path = self.workspace._child(self.workspace.models, model_id) / "versions" / f"{version_id}.json"
        if not path.is_file():
            raise KeyError("模型版本不存在")
        return ModelVersionRecord.model_validate(read_json(path))

    def find_version(self, version_id: str) -> ModelVersionRecord | None:
        for model in self.list():
            try:
                return self.get_version(model.id, version_id)
            except KeyError:
                continue
        return None
