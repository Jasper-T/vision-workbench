from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from .domain.datasets.models import DatasetSplitCreate, DatasetSplitRecord
from .domain.partitions import partition_paths
from .infrastructure.filesystem import BackendWorkspace, DatasetRegistry
from .infrastructure.filesystem.workspace import atomic_write_text
from .physical_snapshots import snapshot_paths, verify_snapshot


class DatasetSplitService:
    """Explicit logical partitions; never write into a physical snapshot."""

    def __init__(self, workspace: BackendWorkspace, registry: DatasetRegistry) -> None:
        self.workspace = workspace
        self.registry = registry

    def create(self, dataset_id: str, request: DatasetSplitCreate) -> DatasetSplitRecord:
        record = self.registry.get(dataset_id)
        if record is None or record.snapshot_id is None:
            raise KeyError("数据集或扫描快照不存在")
        snapshot = self.registry.snapshot(dataset_id, record.snapshot_id)
        verify_snapshot(self.registry, snapshot)
        paths = snapshot_paths(self.registry, snapshot, "all")
        groups = partition_paths(paths, (request.rates.train, request.rates.val, request.rates.test), request.seed)
        split_id = f"split_{uuid4().hex}"
        directory = self.workspace.split_dir(dataset_id, split_id)
        for name, values in {"all": sorted(paths), **groups}.items():
            atomic_write_text(directory / f"{name}.txt", "".join(f"{path}\n" for path in values))
        split = DatasetSplitRecord(
            id=split_id,
            dataset_id=dataset_id,
            snapshot_id=snapshot.id,
            name=request.name.strip() or f"{record.name}-{split_id[-6:]}",
            rates=request.rates,
            seed=request.seed,
            counts={name: len(values) for name, values in groups.items()},
            files={name: f"{name}.txt" for name in ("all", "train", "val", "test")},
        )
        with self.registry.store.connect() as db:
            db.execute(
                "INSERT INTO dataset_splits VALUES (?, ?, ?, ?)",
                (
                    split.id,
                    dataset_id,
                    snapshot.id,
                    self.registry.store.encode(split),
                ),
            )
        return split

    def list(self, dataset_id: str) -> list[DatasetSplitRecord]:
        if self.registry.get(dataset_id) is None:
            raise KeyError("数据集不存在")
        with self.registry.store.connect() as db:
            return [
                DatasetSplitRecord.model_validate_json(row[0])
                for row in db.execute(
                    "SELECT payload FROM dataset_splits WHERE dataset_id=? ORDER BY rowid DESC",
                    (dataset_id,),
                )
            ]

    def get(self, dataset_id: str, split_id: str) -> DatasetSplitRecord:
        with self.registry.store.connect() as db:
            row = db.execute(
                "SELECT payload FROM dataset_splits WHERE id=? AND dataset_id=?",
                (
                    split_id,
                    dataset_id,
                ),
            ).fetchone()
        if not row:
            raise KeyError("数据集划分不存在")
        return DatasetSplitRecord.model_validate_json(row[0])

    def paths(self, dataset_id: str, split_id: str, split_name: str) -> list[Path]:
        split = self.get(dataset_id, split_id)
        if split_name not in split.files:
            raise ValueError("未知图片集合")
        path = self.workspace.split_dir(dataset_id, split_id) / split.files[split_name]
        return [Path(value) for value in path.read_text().splitlines() if value]
