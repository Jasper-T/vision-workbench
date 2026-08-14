from __future__ import annotations

import argparse
import os
from pathlib import Path

from .config import get_settings
from .domain.training.models import TrainingTaskRecord
from .infrastructure.filesystem.workspace import read_json


def resolve_model(model_id: str) -> str:
    settings = get_settings()
    for metadata in (settings.home / "models").glob("*/versions/*.json"):
        try:
            version = read_json(metadata)
        except (OSError, ValueError):
            continue
        if isinstance(version, dict) and version.get("id") == model_id:
            weight = Path(str(version.get("weight_path", ""))).resolve()
            if weight.is_file():
                return str(weight)
            raise FileNotFoundError(f"模型版本权重不存在：{model_id}")
    value = Path(model_id)
    if value.is_absolute() or ".." in value.parts:
        raise ValueError("模型必须通过后端模型根目录中的相对路径选择")
    candidate = (settings.model_root / value).resolve()
    if not candidate.is_relative_to(settings.model_root.resolve()) or not candidate.is_file():
        raise FileNotFoundError(f"模型文件不存在：{model_id}")
    return str(candidate)


def train(task_dir: Path) -> None:
    from ultralytics import YOLO

    task = TrainingTaskRecord.model_validate(read_json(task_dir / "task.json"))
    visible = [value for value in os.getenv("CUDA_VISIBLE_DEVICES", "").split(",") if value]
    device: str | list[int] = list(range(len(visible))) if visible else "cpu"
    model = YOLO(resolve_model(task.model_id))
    model.train(
        data=str((task_dir / "input" / "data.yaml").resolve()),
        project=str(task_dir.parent.resolve()),
        name=task.folder_name,
        exist_ok=True,
        device=device,
        **task.parameters,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["train"])
    parser.add_argument("task_dir", type=Path)
    return parser.parse_args()


def main() -> None:
    options = parse_args()
    if options.kind == "train":
        train(options.task_dir.resolve())


if __name__ == "__main__":
    main()
