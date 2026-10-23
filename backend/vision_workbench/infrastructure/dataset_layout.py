"""Workbench layout boundary; read-only implementation belongs to dsetkit."""

from pathlib import Path

from dsetkit.discovery import SPLITS, DatasetPart, UnsupportedDatasetLayoutError
from dsetkit.discovery import discover_parts as discover_dataset_parts


def discover_parts(root: Path) -> tuple[bool, list[DatasetPart]]:
    try:
        return discover_dataset_parts(root)
    except UnsupportedDatasetLayoutError as error:
        raise ValueError(
            "未发现支持的数据集结构：图片必须放在 images 目录或 images 下的 train/val/test 目录中"
        ) from error


__all__ = ["SPLITS", "DatasetPart", "discover_parts"]
