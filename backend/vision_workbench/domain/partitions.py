from __future__ import annotations

from pathlib import Path


def validate_partition_members(partitions: dict[str, list[Path]]) -> None:
    """Reject duplicates inside a split and leakage between splits."""
    values_by_name: dict[str, set[Path]] = {}
    for name, paths in partitions.items():
        values = set(paths)
        if len(values) != len(paths):
            raise ValueError(f"{name} 集合包含重复图片，请检查数据集组合")
        values_by_name[name] = values
    for left, right in (("train", "val"), ("train", "test"), ("val", "test")):
        overlap = values_by_name.get(left, set()) & values_by_name.get(right, set())
        if overlap:
            raise ValueError(f"{left} 和 {right} 存在 {len(overlap)} 张重复图片")
