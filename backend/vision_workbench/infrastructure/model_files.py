from __future__ import annotations

from pathlib import Path

from ..config import Settings
from .filesystem.workspace import read_json


def published_versions(settings: Settings) -> list[dict]:
    values = []
    for metadata in (settings.home / "models").glob("*/versions/*.json"):
        try:
            version = read_json(metadata)
            if isinstance(version, dict) and version.get("id"):
                values.append(version)
        except (OSError, ValueError):
            continue
    return values


def resolve_model(settings: Settings, model_id: str) -> str:
    for version in published_versions(settings):
        if version["id"] == model_id:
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


def model_choices(settings: Settings) -> list[dict[str, str]]:
    choices = []
    root = settings.model_root.resolve()
    if root.is_dir():
        for path in sorted(root.rglob("*.pt")):
            if path.is_file() and path.resolve().is_relative_to(root):
                relative = path.relative_to(root).as_posix()
                choices.append({"id": relative, "name": relative})
    for version in published_versions(settings):
        if Path(str(version.get("weight_path", ""))).is_file():
            choices.append({"id": version["id"], "name": version.get("display_name", version["id"])})
    return choices
