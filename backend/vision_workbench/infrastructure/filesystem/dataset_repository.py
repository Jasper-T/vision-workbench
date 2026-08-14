from __future__ import annotations

import json
import shutil
import threading
from dataclasses import asdict
from pathlib import Path

from ...config import default_state_dir, get_settings
from ...domain.datasets.models import DatasetRecord, utc_text
from .workspace import atomic_write_json, read_json


class DatasetRegistry:
    """JSON filesystem repository for physical dataset metadata."""

    def __init__(self, state_dir: Path | None = None) -> None:
        self.state_dir = (state_dir or get_settings().home or default_state_dir()).resolve()
        self.datasets_dir = self.state_dir / "datasets"
        self._lock = threading.RLock()

    def list(self) -> list[DatasetRecord]:
        with self._lock:
            records: dict[str, DatasetRecord] = {}
            if self.datasets_dir.is_dir():
                for metadata in sorted(self.datasets_dir.glob("*/dataset.json")):
                    try:
                        value = read_json(metadata)
                        if isinstance(value, dict):
                            record = self._record(value)
                            records[record.id] = record
                    except (OSError, json.JSONDecodeError, TypeError, ValueError):
                        continue
            return sorted(records.values(), key=lambda item: item.updated_at, reverse=True)

    def get(self, dataset_id: str) -> DatasetRecord | None:
        return next((item for item in self.list() if item.id == dataset_id), None)

    def upsert(self, record: DatasetRecord) -> None:
        with self._lock:
            previous = self.get(record.id)
            if previous is not None:
                record.created_at = previous.created_at
            record.updated_at = utc_text()
            target = self._dataset_dir(record.id) / "dataset.json"
            atomic_write_json(target, asdict(record))

    def remove(self, dataset_id: str) -> bool:
        with self._lock:
            record = self.get(dataset_id)
            if record is None:
                return False
            target = self._dataset_dir(dataset_id)
            if target.is_dir():
                shutil.rmtree(target)
            return True

    def add_split(self, dataset_id: str, split_id: str) -> DatasetRecord:
        with self._lock:
            record = self.get(dataset_id)
            if record is None:
                raise KeyError("数据集不存在")
            if split_id not in record.split_ids:
                record.split_ids.append(split_id)
                self.upsert(record)
            return record

    def _dataset_dir(self, dataset_id: str) -> Path:
        if not dataset_id or "/" in dataset_id or "\\" in dataset_id or dataset_id in {".", ".."}:
            raise ValueError("数据集 ID 包含非法路径字符")
        target = (self.datasets_dir / dataset_id).resolve()
        if not target.is_relative_to(self.datasets_dir.resolve()):
            raise ValueError("数据集元数据路径越界")
        return target

    @staticmethod
    def _record(value: dict) -> DatasetRecord:
        allowed = {field.name for field in DatasetRecord.__dataclass_fields__.values()}
        return DatasetRecord(**{key: item for key, item in value.items() if key in allowed})
