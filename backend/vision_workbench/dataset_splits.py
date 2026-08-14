from __future__ import annotations

import random
import uuid
from pathlib import Path

from .domain.datasets.models import DatasetSplitCreate, DatasetSplitRecord
from .dsetkit_adapter import DsetkitAdapter
from .infrastructure.filesystem import BackendWorkspace, DatasetRegistry
from .infrastructure.filesystem.workspace import atomic_write_json, atomic_write_text, read_json, safe_resource_name


class DatasetSplitService:
    def __init__(
        self,
        workspace: BackendWorkspace,
        registry: DatasetRegistry,
        adapter: DsetkitAdapter,
    ) -> None:
        self.workspace = workspace
        self.registry = registry
        self.adapter = adapter

    def create(self, dataset_id: str, request: DatasetSplitCreate) -> DatasetSplitRecord:
        record = self.registry.get(dataset_id)
        if record is None:
            raise KeyError("数据集不存在")
        paths = [path.resolve() for path in self.adapter.image_paths(dataset_id)]
        if not paths:
            raise ValueError("数据集没有可划分的图片")

        random.Random(request.seed).shuffle(paths)
        train_end = int(len(paths) * request.rates.train)
        val_end = train_end + int(len(paths) * request.rates.val)
        splits = {
            "train": paths[:train_end],
            "val": paths[train_end:val_end],
            "test": paths[val_end:],
        }
        if request.rates.test == 0:
            splits["val"].extend(splits.pop("test"))
        elif request.rates.val == 0:
            splits["test"] = splits.pop("val") + splits["test"]
        if not splits["train"]:
            raise ValueError("训练集为空，请调整划分比例或增加图片")

        split_id = f"split_{uuid.uuid4().hex[:12]}"
        split_dir = self.workspace.split_dir(dataset_id, split_id)
        files: dict[str, str | None] = {"train": None, "val": None, "test": None}
        for split_name, values in splits.items():
            target = split_dir / f"{split_name}.txt"
            atomic_write_text(target, "".join(f"{path}\n" for path in values))
            files[split_name] = target.name

        split = DatasetSplitRecord(
            id=split_id,
            dataset_id=dataset_id,
            name=request.name.strip() or f"{safe_resource_name(record.name, 'dataset')}-{split_id[-6:]}",
            rates=request.rates,
            seed=request.seed,
            counts={name: len(values) for name, values in splits.items()},
            files=files,
        )
        atomic_write_json(split_dir / "split.json", split.model_dump(mode="json"))
        self.registry.add_split(dataset_id, split_id)
        return split

    def list(self, dataset_id: str) -> list[DatasetSplitRecord]:
        record = self.registry.get(dataset_id)
        if record is None:
            raise KeyError("数据集不存在")
        values: list[DatasetSplitRecord] = []
        root = self.workspace.dataset_dir(dataset_id) / "splits"
        if root.is_dir():
            for path in root.glob("*/split.json"):
                try:
                    values.append(DatasetSplitRecord.model_validate(read_json(path)))
                except (OSError, ValueError):
                    continue
        return sorted(values, key=lambda item: item.created_at, reverse=True)

    def get(self, dataset_id: str, split_id: str) -> DatasetSplitRecord:
        path = self.workspace.split_dir(dataset_id, split_id) / "split.json"
        if not path.is_file():
            raise KeyError("数据集划分不存在")
        return DatasetSplitRecord.model_validate(read_json(path))

    def paths(self, dataset_id: str, split_id: str, split_name: str) -> list[Path]:
        split = self.get(dataset_id, split_id)
        filename = split.files.get(split_name)
        if not filename:
            return []
        path = self.workspace.split_dir(dataset_id, split_id) / filename
        return [Path(value).resolve() for value in path.read_text(encoding="utf-8").splitlines() if value.strip()]
