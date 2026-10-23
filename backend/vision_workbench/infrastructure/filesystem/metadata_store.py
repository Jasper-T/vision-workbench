from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class MetadataStore:
    """One local SQLite database; manifests remain immutable files."""

    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "workbench.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS physical_datasets (
                    id TEXT PRIMARY KEY, root TEXT NOT NULL UNIQUE, updated_at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS physical_snapshots (
                    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES physical_datasets(id) ON DELETE CASCADE,
                    fingerprint TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(dataset_id, fingerprint)
                );
                CREATE INDEX IF NOT EXISTS snapshots_dataset ON physical_snapshots(dataset_id);
                CREATE TABLE IF NOT EXISTS dataset_splits (
                    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES physical_datasets(id) ON DELETE CASCADE,
                    snapshot_id TEXT NOT NULL REFERENCES physical_snapshots(id), payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS splits_dataset ON dataset_splits(dataset_id);
                CREATE TABLE IF NOT EXISTS logical_datasets (
                    id TEXT PRIMARY KEY, updated_at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS logical_revisions (
                    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES logical_datasets(id),
                    revision_number INTEGER NOT NULL, payload TEXT NOT NULL, UNIQUE(dataset_id, revision_number)
                );
                CREATE TABLE IF NOT EXISTS logical_sources (
                    revision_id TEXT NOT NULL REFERENCES logical_revisions(id),
                    snapshot_id TEXT NOT NULL REFERENCES physical_snapshots(id),
                    PRIMARY KEY(revision_id, snapshot_id)
                );
                CREATE INDEX IF NOT EXISTS sources_snapshot ON logical_sources(snapshot_id);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=30000")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def encode(model) -> str:
        return json.dumps(model.model_dump(mode="json"), ensure_ascii=False)
