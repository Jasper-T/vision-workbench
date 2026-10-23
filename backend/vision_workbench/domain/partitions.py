"""Product messages over dsetkit's stateless collection policies."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from dsetkit import compare_class_schemas
from dsetkit.partitions import PartitionError
from dsetkit.partitions import combine_partitions as merge_members
from dsetkit.partitions import partition_paths as split_members
from dsetkit.partitions import validate_partition_members as validate_members


def class_schemas_compatible(left: Sequence[str], right: Sequence[str]) -> bool:
    return compare_class_schemas(left, right, mode="strict").compatible


def _product_error(error: PartitionError) -> ValueError:
    if error.kind == "duplicate":
        return ValueError(f"{error.left} 集合包含重复图片，请检查数据集组合")
    return ValueError(f"{error.left} 和 {error.right} 存在 {error.count} 张重复图片")


def validate_partition_members(partitions: dict[str, list[Path]]) -> None:
    try:
        validate_members(partitions)
    except PartitionError as error:
        raise _product_error(error) from error


def combine_partitions(sources: Iterable[Mapping[str, Sequence[Path]]]) -> dict[str, list[Path]]:
    try:
        return merge_members(sources)
    except PartitionError as error:
        raise _product_error(error) from error


def partition_paths(paths: list[Path], rates: Sequence[float], seed: int) -> dict[str, list[Path]]:
    try:
        return split_members(paths, rates, seed)
    except ValueError as error:
        raise ValueError("训练集为空，请调整划分比例或增加图片") from error
