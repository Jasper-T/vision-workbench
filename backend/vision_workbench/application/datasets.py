from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..domain.datasets.models import DatasetSplitCreate
from ..models import DatasetImportRequest
from .ports import DatasetEngine, DatasetReferencePort, DatasetRepository, DatasetSplitPort


class DatasetApplicationService:
    def __init__(
        self,
        settings: Settings,
        registry: DatasetRepository,
        engine: DatasetEngine,
        splits: DatasetSplitPort,
        combinations: DatasetReferencePort,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.engine = engine
        self.splits = splits
        self.combinations = combinations

    def resolve_source_path(self, value: str) -> Path:
        root = self.settings.data_root.resolve()
        relative = Path(value or ".")
        candidate = (root / relative).resolve() if not relative.is_absolute() else relative.resolve()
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

    def remove(self, dataset_id: str) -> bool:
        if self.combinations.references_dataset(dataset_id):
            raise RuntimeError("数据集已被逻辑数据集版本引用，不能删除")
        return self.registry.remove(dataset_id)

    def sample(self, dataset_id: str, index: int):
        return self.engine.sample(dataset_id, index)

    def sample_image(self, dataset_id: str, index: int) -> Path:
        return self.engine.image_path(dataset_id, index)

    def list_splits(self, dataset_id: str):
        return self.splits.list(dataset_id)

    def create_split(self, dataset_id: str, request: DatasetSplitCreate):
        return self.splits.create(dataset_id, request)

    def get_split(self, dataset_id: str, split_id: str):
        return self.splits.get(dataset_id, split_id)
