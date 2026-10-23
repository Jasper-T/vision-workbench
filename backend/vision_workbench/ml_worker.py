from __future__ import annotations

import argparse
import os
from pathlib import Path

from .config import get_settings
from .domain.training.models import TrainingTaskRecord
from .infrastructure.filesystem.workspace import read_json
from .infrastructure.model_files import resolve_model as resolve_model_file


def resolve_model(model_id: str) -> str:
    return resolve_model_file(get_settings(), model_id)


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
