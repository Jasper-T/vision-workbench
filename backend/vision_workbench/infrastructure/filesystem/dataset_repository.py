from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from pathlib import Path

from ...config import default_state_dir, get_settings
from ...domain.datasets.models import DatasetConflictError, DatasetRecord, PhysicalSnapshot, utc_text
from .metadata_store import MetadataStore


class DatasetRegistry:
    def __init__(self, state_dir: Path | None = None, *, content_fingerprints: bool = False) -> None:
        self.content_fingerprints = content_fingerprints
        self.state_dir = (state_dir or get_settings().home or default_state_dir()).resolve()
        self.datasets_dir = self.state_dir / "physical-datasets"
        self.store = MetadataStore(self.state_dir)
        self._lock = threading.RLock()

    def list(self) -> list[DatasetRecord]:
        with self.store.connect() as db:
            return [
                DatasetRecord.model_validate_json(row[0])
                for row in db.execute("SELECT payload FROM physical_datasets ORDER BY updated_at DESC, id")
            ]

    def get(self, dataset_id: str) -> DatasetRecord | None:
        with self.store.connect() as db:
            row = db.execute("SELECT payload FROM physical_datasets WHERE id=?", (dataset_id,)).fetchone()
            return DatasetRecord.model_validate_json(row[0]) if row else None

    def upsert(self, record: DatasetRecord) -> None:
        with self._lock, self.store.connect() as db:
            previous = db.execute("SELECT payload FROM physical_datasets WHERE id=?", (record.id,)).fetchone()
            if previous:
                record.created_at = json.loads(previous[0])["created_at"]
            record.updated_at = utc_text()
            db.execute(
                """INSERT INTO physical_datasets VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at, payload=excluded.payload""",
                (
                    record.id,
                    record.root,
                    record.updated_at,
                    self.store.encode(record),
                ),
            )

    def remove(self, dataset_id: str) -> bool:
        with self._lock, self.store.connect() as db:
            try:
                deleted = db.execute("DELETE FROM physical_datasets WHERE id=?", (dataset_id,)).rowcount
            except sqlite3.IntegrityError as error:
                raise RuntimeError("数据集快照已被逻辑数据集版本引用，不能删除") from error
        if deleted:
            for target in (self.datasets_dir / dataset_id, self.state_dir / "logical-splits" / dataset_id):
                if target.is_dir():
                    shutil.rmtree(target)
        return bool(deleted)

    def publish_snapshot(self, record: DatasetRecord, snapshot: PhysicalSnapshot) -> None:
        with self._lock, self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT id FROM physical_datasets WHERE id=?", (record.id,)).fetchone()
            existing = db.execute(
                "SELECT id FROM physical_snapshots WHERE dataset_id=? AND fingerprint=?",
                (
                    record.id,
                    snapshot.fingerprint,
                ),
            ).fetchone()
            if existing:
                record.snapshot_id = existing[0]
            record.updated_at = utc_text()
            try:
                if not previous:
                    db.execute(
                        "INSERT INTO physical_datasets VALUES (?, ?, ?, ?)",
                        (
                            record.id,
                            record.root,
                            record.updated_at,
                            self.store.encode(record),
                        ),
                    )
                else:
                    db.execute(
                        "UPDATE physical_datasets SET updated_at=?, payload=? WHERE id=?",
                        (
                            record.updated_at,
                            self.store.encode(record),
                            record.id,
                        ),
                    )
                db.execute(
                    "INSERT OR IGNORE INTO physical_snapshots VALUES (?, ?, ?, ?)",
                    (
                        snapshot.id,
                        snapshot.dataset_id,
                        snapshot.fingerprint,
                        self.store.encode(snapshot),
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise DatasetConflictError("此路径已经登记，请编辑已有记录；新版本应使用独立目录") from error

    def snapshots(self, dataset_id: str) -> list[PhysicalSnapshot]:
        with self.store.connect() as db:
            return [
                PhysicalSnapshot.model_validate_json(row[0])
                for row in db.execute(
                    "SELECT payload FROM physical_snapshots WHERE dataset_id=? ORDER BY rowid DESC",
                    (dataset_id,),
                )
            ]

    def snapshot(self, dataset_id: str, snapshot_id: str) -> PhysicalSnapshot:
        with self.store.connect() as db:
            row = db.execute(
                "SELECT payload FROM physical_snapshots WHERE dataset_id=? AND id=?",
                (
                    dataset_id,
                    snapshot_id,
                ),
            ).fetchone()
            if not row:
                raise KeyError("物理数据集快照不存在")
            return PhysicalSnapshot.model_validate_json(row[0])
