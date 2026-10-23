from __future__ import annotations

import shutil
from pathlib import Path
from uuid import uuid4

from dsetkit import DatasetCollectionProfile
from dsetkit.inventory import compare_file_hashes, file_hashes, fingerprint_identity

from .domain.datasets.models import DatasetRecord, PhysicalSnapshot
from .infrastructure.dataset_layout import SPLITS
from .infrastructure.filesystem.workspace import atomic_write_text


def inventory(
    record: DatasetRecord, dataset=None, *, content_fingerprints: bool = False
) -> tuple[bool, dict[str, list[Path]], dict[str, str]]:
    dataset = dataset if dataset is not None else DatasetCollectionProfile.from_json(record.scan)
    members = {name: [] for name in ("all", *SPLITS)}
    members["all"] = sorted(dataset.image_paths, key=str)
    for sample, split in dataset.members.items():
        if split is not None:
            members[split].append(sample.image_path)
    for paths in members.values():
        paths.sort(key=str)
    files = [path for sample in dataset for path in (sample.image_path, sample.label_path) if path is not None]
    hashes = file_hashes(files) if content_fingerprints else {}
    return any(split is not None for split in dataset.partition_stats), members, hashes


def prepare_snapshot(record: DatasetRecord, registry, dataset=None) -> tuple[PhysicalSnapshot, Path | None]:
    native, members, hashes = inventory(record, dataset, content_fingerprints=registry.content_fingerprints)

    identity = {
        "members": {k: [str(p) for p in v] for k, v in members.items()},
        "hashes": hashes,
        "native": native,
        "classes": record.names,
        "class_ids": record.class_ids,
        "scan": record.scan,
        "format": record.source_format,
    }
    fingerprint = fingerprint_identity(identity)
    for existing in registry.snapshots(record.id):
        if existing.fingerprint == fingerprint:
            return existing, None
    snapshot_id = f"snapshot_{uuid4().hex}"
    directory = registry.datasets_dir / record.id / "snapshots" / snapshot_id
    try:
        for name, values in members.items():
            atomic_write_text(directory / f"{name}.txt", "".join(f"{path}\n" for path in values))
        return PhysicalSnapshot(
            id=snapshot_id,
            dataset_id=record.id,
            fingerprint=fingerprint,
            is_native_split=native,
            counts={name: len(values) for name, values in members.items()},
            files={name: f"{name}.txt" for name in members},
            classes=record.names,
            class_ids=record.class_ids,
            scan=record.scan,
            source_format=record.source_format,
            content_hashes=hashes,
            annotation_status=record.annotation_status,
        ), directory
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def snapshot_paths(registry, snapshot: PhysicalSnapshot, name: str) -> list[Path]:
    if name not in {"all", *SPLITS}:
        raise ValueError("未知图片集合")
    path = registry.datasets_dir / snapshot.dataset_id / "snapshots" / snapshot.id / snapshot.files[name]
    return [Path(line) for line in path.read_text().splitlines() if line]


def verify_snapshot(registry, snapshot: PhysicalSnapshot) -> None:
    record = registry.get(snapshot.dataset_id)
    if record is None:
        raise ValueError("来源物理数据集不存在")
    if not snapshot.content_hashes:
        return
    try:
        hashes = file_hashes([Path(path) for path in snapshot.content_hashes])
    except OSError as error:
        raise ValueError(f"来源目录或文件无法访问，请检查挂载：{error}") from error
    if not compare_file_hashes(snapshot.content_hashes, hashes).unchanged:
        raise ValueError("来源已启用指纹的文件内容已变化，与引用的物理快照不一致；请重新扫描并创建新的逻辑版本")
