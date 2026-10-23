from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ...config import Settings

SAFE_NAME_PATTERN = re.compile(r"[^\w\-\u3400-\u9fff]+", re.UNICODE)


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def safe_resource_name(value: str, fallback: str = "task") -> str:
    normalized = SAFE_NAME_PATTERN.sub("-", value.strip()).strip("-_")
    return (normalized or fallback)[:80]


class BackendWorkspace:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.home
        self.datasets = self.root / "physical-datasets"
        self.logical_datasets = self.root / "logical-datasets"
        self.tasks = self.root / "tasks"
        self.train_tasks = self.tasks / "train"
        self.val_tasks = self.tasks / "val"
        self.predict_tasks = self.tasks / "predict"
        self.models = self.root / "models"
        self.cache = self.root / "cache"
        self.temp = self.root / "temp"

    def initialize(self) -> None:
        for path in (
            self.root,
            self.datasets,
            self.logical_datasets,
            self.train_tasks,
            self.val_tasks,
            self.predict_tasks,
            self.models,
            self.cache,
            self.temp,
        ):
            path.mkdir(parents=True, exist_ok=True)
        if self.settings.data_root == self.root / "source-datasets":
            self.settings.data_root.mkdir(parents=True, exist_ok=True)
        if self.settings.model_root == self.root / "source-models":
            self.settings.model_root.mkdir(parents=True, exist_ok=True)

    def dataset_dir(self, dataset_id: str) -> Path:
        return self._child(self.datasets, dataset_id)

    def split_dir(self, dataset_id: str, split_id: str) -> Path:
        return self._child(self.root / "logical-splits" / dataset_id, split_id)

    def snapshot_dir(self, dataset_id: str, snapshot_id: str) -> Path:
        return self._child(self.dataset_dir(dataset_id) / "snapshots", snapshot_id)

    def logical_dataset_dir(self, logical_dataset_id: str) -> Path:
        return self._child(self.logical_datasets, logical_dataset_id)

    def logical_revision_dir(self, logical_dataset_id: str, revision_id: str) -> Path:
        return self._child(self.logical_dataset_dir(logical_dataset_id) / "revisions", revision_id)

    def task_dir(self, kind: str, folder_name: str) -> Path:
        roots = {"train": self.train_tasks, "val": self.val_tasks, "predict": self.predict_tasks}
        if kind not in roots:
            raise ValueError(f"未知任务类型：{kind}")
        return self._child(roots[kind], folder_name)

    @staticmethod
    def _child(root: Path, name: str) -> Path:
        if not name or name in {".", ".."} or "/" in name or "\\" in name:
            raise ValueError("资源标识包含非法路径字符")
        candidate = (root / name).resolve()
        resolved_root = root.resolve()
        if not candidate.is_relative_to(resolved_root):
            raise ValueError("资源路径超出后端工作目录")
        return candidate
