from __future__ import annotations

import csv
import shutil
from pathlib import Path
from typing import Any

import yaml

from .infrastructure.filesystem import BackendWorkspace
from .training_tasks import TrainingTaskService


class TrainingResultService:
    def __init__(self, workspace: BackendWorkspace, tasks: TrainingTaskService) -> None:
        self.workspace = workspace
        self.tasks = tasks

    def args(self, task_id: str) -> dict[str, Any]:
        path = self._task_file(task_id, "args.yaml")
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}

    def metrics(self, task_id: str) -> dict[str, Any]:
        path = self._task_file(task_id, "results.csv")
        with path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        columns: dict[str, list[float | str | None]] = {}
        for row in rows:
            for raw_name, raw_value in row.items():
                name = raw_name.strip()
                value = (raw_value or "").strip()
                try:
                    parsed: float | str | None = float(value)
                except ValueError:
                    parsed = value or None
                columns.setdefault(name, []).append(parsed)
        return {"rows": len(rows), "series": columns}

    def artifacts(self, task_id: str) -> list[dict[str, Any]]:
        task = self.tasks.get(task_id)
        root = self.tasks.task_dir(task)
        values: list[dict[str, Any]] = []
        if not root.is_dir():
            return values
        for path in sorted(value for value in root.rglob("*") if value.is_file()):
            relative = path.relative_to(root).as_posix()
            if relative.startswith("input/") or path.name in {"task.json", "task.log"}:
                continue
            values.append(
                {
                    "path": relative,
                    "name": path.name,
                    "kind": self._kind(path),
                    "size": path.stat().st_size,
                }
            )
        return values

    def logs(self, task_id: str, tail: int = 500) -> list[str]:
        task = self.tasks.get(task_id)
        path = self.tasks.task_dir(task) / "task.log"
        if not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-max(1, min(tail, 5000)) :]

    def artifact_path(self, task_id: str, artifact_path: str) -> Path:
        task = self.tasks.get(task_id)
        root = self.tasks.task_dir(task).resolve()
        candidate = (root / artifact_path).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise FileNotFoundError("训练结果文件不存在")
        if candidate.name in {"task.json", "task.log"} or candidate.is_relative_to(root / "input"):
            raise PermissionError("该任务内部文件不作为训练结果公开")
        return candidate

    def archive(self, task_id: str) -> Path:
        task = self.tasks.get(task_id)
        root = self.tasks.task_dir(task)
        downloads = self.workspace.temp / "downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        target = downloads / f"{task.id}.zip"
        temporary = downloads / f".{task.id}"
        generated = Path(shutil.make_archive(str(temporary), "zip", root_dir=root))
        generated.replace(target)
        return target

    def _task_file(self, task_id: str, filename: str) -> Path:
        task = self.tasks.get(task_id)
        path = self.tasks.task_dir(task) / filename
        if not path.is_file():
            raise FileNotFoundError(f"训练任务尚未生成 {filename}")
        return path

    @staticmethod
    def _kind(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            return "image"
        if suffix in {".pt", ".onnx", ".engine"}:
            return "model"
        if suffix == ".csv":
            return "metrics"
        if suffix in {".yaml", ".yml", ".json"}:
            return "config"
        return "file"
