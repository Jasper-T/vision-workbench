from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..domain.datasets.models import DatasetRecord, DatasetSplitCreate
from ..models import DatasetImportRequest, DatasetScanOptions, DatasetUpdateRequest
from .ports import DatasetEngine, DatasetReferencePort, DatasetRepository, DatasetSplitPort


class DatasetApplicationService:
    def __init__(
        self,
        settings: Settings,
        registry: DatasetRepository,
        engine: DatasetEngine,
        splits: DatasetSplitPort,
        logical_datasets: DatasetReferencePort,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.engine = engine
        self.splits = splits
        self.logical_datasets = logical_datasets

    def resolve_source_path(self, value: str) -> Path:
        root = self.settings.data_root.resolve()
        relative = Path(value or ".")
        selected = root / relative if not relative.is_absolute() else relative
        for path in (selected, *selected.parents):
            if path == root:
                break
            if path.is_symlink():
                raise ValueError("数据集路径不能包含符号链接")
        candidate = selected.resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("只能选择后端数据根目录内的数据集")
        return candidate

    def list(self):
        return self.engine.list_datasets()

    def import_dataset(self, request: DatasetImportRequest):
        path = self.resolve_source_path(request.path)
        return self.engine.import_dataset(request.model_copy(update={"path": str(path)}))

    def get(self, dataset_id: str):
        return self.engine.summarize(self.engine.require_record(dataset_id), include_preview=True)

    def update(self, dataset_id: str, request: DatasetUpdateRequest):
        record = self.engine.require_record(dataset_id)
        values = request.model_dump()
        status = values["annotation_status"] or record.annotation_status
        if (status == "unannotated") != (record.source_format is None):
            raise ValueError("标注状态与标注格式不一致")
        values["annotation_status"] = status
        updated = DatasetRecord.model_validate({**record.model_dump(), **values, "display_name": request.name})
        self.registry.upsert(updated)
        return self.engine.summarize(updated, include_preview=True)

    def refresh(self, dataset_id: str, options: DatasetScanOptions | None = None):
        return self.engine.refresh(self.engine.require_record(dataset_id), options)

    def check_images(self, dataset_id: str):
        return self.engine.check_images(self.engine.require_record(dataset_id))

    def remove(self, dataset_id: str) -> bool:
        if self.logical_datasets.references_dataset(dataset_id):
            raise RuntimeError("数据集已被逻辑数据集版本引用，不能删除")
        return self.registry.remove(dataset_id)

    def sample(self, dataset_id: str, index: int):
        return self.engine.sample(dataset_id, index)

    def sample_image(self, dataset_id: str, index: int) -> Path:
        return self.engine.image_path(dataset_id, index)

    def snapshots(self, dataset_id: str):
        self.engine.require_record(dataset_id)
        return [
            {
                **snapshot.model_dump(exclude={"content_hashes", "scan"}),
                "content_fingerprints": bool(snapshot.content_hashes),
            }
            for snapshot in self.registry.snapshots(dataset_id)
        ]

    def snapshot_file(self, dataset_id: str, snapshot_id: str, name: str):
        snapshot = self.registry.snapshot(dataset_id, snapshot_id)
        if name not in snapshot.files:
            raise KeyError("快照集合不存在")
        return self.settings.home / "physical-datasets" / dataset_id / "snapshots" / snapshot_id / snapshot.files[name]

    def list_splits(self, dataset_id: str):
        return self.splits.list(dataset_id)

    def create_split(self, dataset_id: str, request: DatasetSplitCreate):
        return self.splits.create(dataset_id, request)

    def get_split(self, dataset_id: str, split_id: str):
        return self.splits.get(dataset_id, split_id)
