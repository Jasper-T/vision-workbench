from __future__ import annotations

import uuid
from pathlib import Path
from threading import RLock

import yaml
from dsetkit import compare_class_schemas

from .dataset_splits import DatasetSplitService
from .domain.combinations.models import (
    DatasetCombinationCreate,
    DatasetCombinationRecord,
    DatasetCombinationRevisionCreate,
    DatasetCombinationRevisionRecord,
    DatasetCombinationUpdate,
)
from .domain.common import utc_now
from .domain.partitions import validate_partition_members
from .infrastructure.filesystem import BackendWorkspace, DatasetRegistry
from .infrastructure.filesystem.workspace import atomic_write_json, atomic_write_text, read_json, safe_resource_name


class DatasetCombinationService:
    """Builds immutable logical-dataset revisions without copying source data."""

    def __init__(
        self,
        workspace: BackendWorkspace,
        registry: DatasetRegistry,
        splits: DatasetSplitService,
    ) -> None:
        self.workspace = workspace
        self.registry = registry
        self.splits = splits
        self._lock = RLock()

    def create(self, request: DatasetCombinationCreate) -> DatasetCombinationRecord:
        combination_id = f"combination_{uuid.uuid4().hex[:12]}"
        record = DatasetCombinationRecord(
            id=combination_id,
            name=safe_resource_name(request.name, "combination"),
            display_name=request.display_name.strip() or request.name.strip(),
        )
        atomic_write_json(
            self.workspace.combination_dir(combination_id) / "combination.json",
            record.model_dump(mode="json"),
        )
        return record

    def list(self) -> list[DatasetCombinationRecord]:
        values: list[DatasetCombinationRecord] = []
        for path in self.workspace.combinations.glob("*/combination.json"):
            try:
                values.append(DatasetCombinationRecord.model_validate(read_json(path)))
            except (OSError, ValueError):
                continue
        return sorted(values, key=lambda item: item.updated_at, reverse=True)

    def get(self, combination_id: str) -> DatasetCombinationRecord:
        path = self.workspace.combination_dir(combination_id) / "combination.json"
        if not path.is_file():
            raise KeyError("逻辑数据集不存在")
        return DatasetCombinationRecord.model_validate(read_json(path))

    def update(
        self,
        combination_id: str,
        request: DatasetCombinationUpdate,
    ) -> DatasetCombinationRecord:
        with self._lock:
            record = self.get(combination_id)
            record.display_name = request.display_name
            record.updated_at = utc_now()
            atomic_write_json(
                self.workspace.combination_dir(combination_id) / "combination.json",
                record.model_dump(mode="json"),
            )
            return record

    def create_revision(
        self,
        combination_id: str,
        request: DatasetCombinationRevisionCreate,
    ) -> DatasetCombinationRevisionRecord:
        with self._lock:
            combination = self.get(combination_id)
            revision_number = len(combination.revision_ids) + 1
            revision_id = f"revision_{uuid.uuid4().hex[:12]}"
            revision_dir = self.workspace.combination_revision_dir(combination_id, revision_id)

            classes: list[str] | None = None
            dataset_ids: list[str] = []
            combined: dict[str, list[Path]] = {"train": [], "val": [], "test": []}
            for selection in request.sources:
                dataset = self.registry.get(selection.dataset_id)
                if dataset is None:
                    raise ValueError(f"数据集不存在：{selection.dataset_id}")
                if dataset.annotation_status != "annotated" or dataset.source_format == "unannotated":
                    raise ValueError(f"数据集 {dataset.display_name} 尚未标注，不能加入训练数据组合")
                self.splits.get(selection.dataset_id, selection.split_id)
                if classes is None:
                    classes = list(dataset.names)
                elif not compare_class_schemas(classes, dataset.names, mode="strict").compatible:
                    raise ValueError(f"数据集 {dataset.display_name} 的类别 ID、名称或顺序不一致，不能加入该组合")
                dataset_ids.append(dataset.id)
                for split_name in selection.include:
                    combined[split_name].extend(self.splits.paths(selection.dataset_id, selection.split_id, split_name))

            if not classes:
                raise ValueError("组合数据集必须包含类别标签")
            if not combined["train"]:
                raise ValueError("组合后的训练集为空")
            if not combined["val"]:
                raise ValueError("组合后的验证集为空")
            validate_partition_members(combined)

            files: dict[str, str | None] = {"train": None, "val": None, "test": None}
            absolute_files: dict[str, str | None] = {"train": None, "val": None, "test": None}
            for split_name, paths in combined.items():
                if not paths:
                    continue
                relative = Path("members") / f"{split_name}.txt"
                target = revision_dir / relative
                atomic_write_text(target, "".join(f"{path}\n" for path in paths))
                files[split_name] = relative.as_posix()
                absolute_files[split_name] = str(target.resolve())

            adapter_relative = Path("adapters") / "ultralytics" / "data.yaml"
            data_yaml = {
                "train": absolute_files["train"],
                "val": absolute_files["val"],
                "names": {index: name for index, name in enumerate(classes)},
            }
            if absolute_files["test"]:
                data_yaml["test"] = absolute_files["test"]
            atomic_write_text(
                revision_dir / adapter_relative,
                yaml.safe_dump(data_yaml, allow_unicode=True, sort_keys=False),
            )

            revision = DatasetCombinationRevisionRecord(
                id=revision_id,
                combination_id=combination_id,
                revision_number=revision_number,
                description=request.description.strip(),
                sources=request.sources,
                dataset_ids=list(dict.fromkeys(dataset_ids)),
                classes=classes,
                counts={name: len(paths) for name, paths in combined.items()},
                files=files,
                ultralytics_data_yaml=adapter_relative.as_posix(),
            )
            atomic_write_json(revision_dir / "revision.json", revision.model_dump(mode="json"))
            combination.revision_ids.append(revision_id)
            combination.updated_at = utc_now()
            atomic_write_json(
                self.workspace.combination_dir(combination_id) / "combination.json",
                combination.model_dump(mode="json"),
            )
            return revision

    def revisions(self, combination_id: str) -> list[DatasetCombinationRevisionRecord]:
        combination = self.get(combination_id)
        values: list[DatasetCombinationRevisionRecord] = []
        for revision_id in combination.revision_ids:
            try:
                values.append(self.get_revision(combination_id, revision_id))
            except KeyError:
                continue
        return sorted(values, key=lambda item: item.revision_number, reverse=True)

    def get_revision(
        self,
        combination_id: str,
        revision_id: str,
    ) -> DatasetCombinationRevisionRecord:
        path = self.workspace.combination_revision_dir(combination_id, revision_id) / "revision.json"
        if not path.is_file():
            raise KeyError("逻辑数据集版本不存在")
        return DatasetCombinationRevisionRecord.model_validate(read_json(path))

    def find_revision(self, revision_id: str) -> DatasetCombinationRevisionRecord:
        for combination in self.list():
            if revision_id in combination.revision_ids:
                return self.get_revision(combination.id, revision_id)
        raise KeyError("逻辑数据集版本不存在")

    def references_dataset(self, dataset_id: str) -> bool:
        return any(
            dataset_id in revision.dataset_ids
            for combination in self.list()
            for revision in self.revisions(combination.id)
        )

    def member_paths(
        self,
        revision: DatasetCombinationRevisionRecord,
        split_name: str,
    ) -> list[Path]:
        relative = revision.files.get(split_name)
        if not relative:
            return []
        path = self.member_file_path(revision, split_name)
        return [Path(value).resolve() for value in path.read_text(encoding="utf-8").splitlines() if value.strip()]

    def member_file_path(
        self,
        revision: DatasetCombinationRevisionRecord,
        split_name: str,
    ) -> Path:
        relative = revision.files.get(split_name)
        if not relative:
            raise FileNotFoundError(f"该组合版本没有 {split_name} 集合")
        return self.workspace.combination_revision_dir(revision.combination_id, revision.id) / relative

    def data_yaml_path(self, revision: DatasetCombinationRevisionRecord) -> Path:
        return (
            self.workspace.combination_revision_dir(
                revision.combination_id,
                revision.id,
            )
            / revision.ultralytics_data_yaml
        )
