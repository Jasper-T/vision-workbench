from __future__ import annotations

import shutil
from pathlib import Path
from threading import RLock
from uuid import uuid4

from .dataset_splits import DatasetSplitService
from .domain.common import utc_now
from .domain.logical_datasets.models import (
    LogicalDatasetCreate,
    LogicalDatasetRecord,
    LogicalDatasetRevisionCreate,
    LogicalDatasetRevisionRecord,
    LogicalDatasetUpdate,
    LogicalDatasetView,
)
from .domain.partitions import combine_partitions, partition_paths
from .infrastructure.filesystem import BackendWorkspace, DatasetRegistry
from .infrastructure.filesystem.workspace import atomic_write_text
from .physical_snapshots import snapshot_paths, verify_snapshot


class LogicalDatasetService:
    """Logical datasets own immutable revisions, independent from physical manifests."""

    def __init__(self, workspace: BackendWorkspace, registry: DatasetRegistry, splits: DatasetSplitService) -> None:
        self.workspace = workspace
        self.registry = registry
        self.splits = splits
        self._lock = RLock()
        self.store = registry.store

    def create(self, request: LogicalDatasetCreate) -> LogicalDatasetView:
        # Publish the new logical record and its first revision together.
        record = LogicalDatasetRecord(
            id=f"logical_{uuid4().hex}",
            name=request.name,
            display_name=request.name,
            version=request.version,
        )
        revision = self._create_revision(record, request, new=True)
        return LogicalDatasetView(dataset=self.get(record.id), revision=revision)

    def list(self) -> list[LogicalDatasetRecord]:
        with self.store.connect() as db:
            return [
                LogicalDatasetRecord.model_validate_json(row[0])
                for row in db.execute("SELECT payload FROM logical_datasets ORDER BY updated_at DESC, id")
            ]

    def views(self) -> list[LogicalDatasetView]:
        return [
            LogicalDatasetView(dataset=record, revision=self.get_revision(record.id, record.revision_ids[-1]))
            for record in self.list()
            if record.revision_ids
        ]

    def get(self, logical_dataset_id: str) -> LogicalDatasetRecord:
        with self.store.connect() as db:
            row = db.execute("SELECT payload FROM logical_datasets WHERE id=?", (logical_dataset_id,)).fetchone()
        if not row:
            raise KeyError("逻辑数据集不存在")
        return LogicalDatasetRecord.model_validate_json(row[0])

    def update(self, logical_dataset_id: str, request: LogicalDatasetUpdate) -> LogicalDatasetRecord:
        with self._lock, self.store.connect() as db:
            record = self.get(logical_dataset_id)
            record.display_name = request.display_name
            record.updated_at = utc_now()
            db.execute(
                "UPDATE logical_datasets SET updated_at=?, payload=? WHERE id=?",
                (
                    record.updated_at.isoformat(),
                    self.store.encode(record),
                    record.id,
                ),
            )
            return record

    def create_revision(self, logical_dataset_id: str, request: LogicalDatasetRevisionCreate):
        with self._lock:
            return self._create_revision(self.get(logical_dataset_id), request)

    def _create_revision(self, record, request, new=False):
        classes = None
        class_ids = None
        dataset_ids = []
        snapshots = []
        sources = []
        combined = {"train": [], "val": [], "test": []}
        all_paths = []
        for selection in request.sources:
            split = None
            if request.mode == "from_splits":
                if not selection.split_id:
                    raise ValueError("必须选择划分版本")
                split = self.splits.get(selection.dataset_id, selection.split_id)
                snapshot_id = split.snapshot_id
            else:
                if not selection.snapshot_id:
                    raise ValueError("必须选择明确的物理快照，不能引用可变的最新状态")
                snapshot_id = selection.snapshot_id
            snapshot = self.registry.snapshot(selection.dataset_id, snapshot_id)
            verify_snapshot(self.registry, snapshot)
            if snapshot.source_format is None or not snapshot.classes:
                raise ValueError("未标注或没有类别的数据集不能创建训练用逻辑数据集")
            if classes is None:
                classes = snapshot.classes
                class_ids = snapshot.class_ids
            elif classes != snapshot.classes or class_ids != snapshot.class_ids:
                raise ValueError("数据集的类别 ID、名称或顺序不一致，不能混搭")
            snapshots.append(snapshot)
            dataset_ids.append(snapshot.dataset_id)
            sources.append(selection.model_copy(update={"snapshot_id": snapshot.id}))
            if request.mode == "random":
                all_paths.extend(snapshot_paths(self.registry, snapshot, "all"))
            elif request.mode == "native":
                if not snapshot.is_native_split:
                    raise ValueError("所选物理快照没有原生划分，请使用随机划分")
                for name in selection.include:
                    combined[name].extend(snapshot_paths(self.registry, snapshot, name))
            else:
                for name in selection.include:
                    combined[name].extend(self.splits.paths(selection.dataset_id, split.id, name))
        if request.mode == "random":
            combined = partition_paths(
                all_paths, (request.rates.train, request.rates.val, request.rates.test), request.seed
            )
        else:
            # Same-split duplicates are deduplicated; cross-split duplicates are errors.
            combined = combine_partitions([combined])
        if not combined["train"] or not combined["val"]:
            raise ValueError("最终训练集和验证集均不能为空，请增加图片、调整比例或重新划分")
        revision_id = f"revision_{uuid4().hex}"
        directory = self.workspace.logical_revision_dir(record.id, revision_id)
        files = {name: f"{name}.txt" for name in ("all", "train", "val", "test")}
        all_members = sorted({path for values in combined.values() for path in values}, key=str)
        try:
            for name, values in {"all": all_members, **combined}.items():
                atomic_write_text(directory / files[name], "".join(f"{path}\n" for path in values))
            revision = LogicalDatasetRevisionRecord(
                id=revision_id,
                combination_id=record.id,
                revision_number=len(record.revision_ids) + 1,
                description=request.description,
                sources=sources,
                dataset_ids=list(dict.fromkeys(dataset_ids)),
                snapshot_ids=list(dict.fromkeys(snapshot.id for snapshot in snapshots)),
                classes=classes,
                class_ids=class_ids,
                counts={name: len(values) for name, values in combined.items()},
                files=files,
                mode=request.mode,
                rates=request.rates if request.mode == "random" else None,
                seed=request.seed if request.mode == "random" else None,
            )
            with self._lock, self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if new:
                    db.execute(
                        "INSERT INTO logical_datasets VALUES (?, ?, ?)",
                        (
                            record.id,
                            record.updated_at.isoformat(),
                            self.store.encode(record),
                        ),
                    )
                else:
                    current = db.execute("SELECT payload FROM logical_datasets WHERE id=?", (record.id,)).fetchone()
                    record = LogicalDatasetRecord.model_validate_json(current[0])
                    revision.revision_number = len(record.revision_ids) + 1
                db.execute(
                    "INSERT INTO logical_revisions VALUES (?, ?, ?, ?)",
                    (
                        revision.id,
                        record.id,
                        revision.revision_number,
                        self.store.encode(revision),
                    ),
                )
                for snapshot_id in revision.snapshot_ids:
                    db.execute("INSERT INTO logical_sources VALUES (?, ?)", (revision.id, snapshot_id))
                record.revision_ids.append(revision.id)
                record.updated_at = utc_now()
                db.execute(
                    "UPDATE logical_datasets SET updated_at=?, payload=? WHERE id=?",
                    (
                        record.updated_at.isoformat(),
                        self.store.encode(record),
                        record.id,
                    ),
                )
            return revision
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def revisions(self, logical_dataset_id: str) -> list[LogicalDatasetRevisionRecord]:
        self.get(logical_dataset_id)
        with self.store.connect() as db:
            return [
                LogicalDatasetRevisionRecord.model_validate_json(row[0])
                for row in db.execute(
                    "SELECT payload FROM logical_revisions WHERE dataset_id=? ORDER BY revision_number DESC",
                    (logical_dataset_id,),
                )
            ]

    def get_revision(self, logical_dataset_id: str, revision_id: str) -> LogicalDatasetRevisionRecord:
        revision = self.find_revision(revision_id)
        if revision.combination_id != logical_dataset_id:
            raise KeyError("逻辑数据集版本不存在")
        return revision

    def find_revision(self, revision_id: str) -> LogicalDatasetRevisionRecord:
        with self.store.connect() as db:
            row = db.execute("SELECT payload FROM logical_revisions WHERE id=?", (revision_id,)).fetchone()
        if not row:
            raise KeyError("逻辑数据集版本不存在")
        return LogicalDatasetRevisionRecord.model_validate_json(row[0])

    def references_dataset(self, dataset_id: str) -> bool:
        with self.store.connect() as db:
            return (
                db.execute(
                    """SELECT 1 FROM logical_sources AS s JOIN physical_snapshots AS p
                ON s.snapshot_id=p.id WHERE p.dataset_id=? LIMIT 1""",
                    (dataset_id,),
                ).fetchone()
                is not None
            )

    def verify_revision(self, revision: LogicalDatasetRevisionRecord) -> None:
        for source in revision.sources:
            verify_snapshot(self.registry, self.registry.snapshot(source.dataset_id, source.snapshot_id))

    def member_paths(self, revision, split_name: str) -> list[Path]:
        path = self.member_file_path(revision, split_name)
        return [Path(value) for value in path.read_text().splitlines() if value]

    def member_file_path(self, revision, split_name: str) -> Path:
        if split_name not in revision.files:
            raise FileNotFoundError("未知图片集合")
        return self.workspace.logical_revision_dir(revision.combination_id, revision.id) / revision.files[split_name]
