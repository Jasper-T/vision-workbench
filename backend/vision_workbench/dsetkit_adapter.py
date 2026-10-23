from __future__ import annotations

import shutil
from pathlib import Path
from threading import Event
from typing import Any, Callable
from uuid import uuid4

from dsetkit import (
    AnnotationSourceError,
    Dataset,
    DatasetCollection,
    DatasetCollectionProfile,
    UnsupportedDatasetLayoutError,
    open_dataset,
)
from dsetkit.partitions import partition_paths, save_partition_txts
from dsetkit.tools import convert_dataset
from dsetkit.utils.image import get_image_paths, read_image_info

from .domain.datasets.models import DatasetMetadata, DatasetRecord, utc_text
from .domain.datasets.policies import classify_sample_composition
from .infrastructure.dataset_layout import discover_parts
from .infrastructure.filesystem import DatasetRegistry
from .models import BoundingBox, ClassStat, DatasetImportRequest, DatasetScanOptions, DatasetSummary, SampleView
from .physical_snapshots import prepare_snapshot

CLASS_COLORS = ("#22a35a", "#2563eb", "#f59e0b", "#9333ea", "#e11d48", "#0891b2")


def _annotation_source_error(error: AnnotationSourceError) -> ValueError:
    if error.kind == "ambiguous":
        return ValueError("检测到多个标注目录，请明确选择标注格式")
    return ValueError(f"未找到唯一的 {error.requested} 标注目录")


class JobCancelled(RuntimeError):
    pass


ProgressCallback = Callable[[int, str], None]


class DsetkitAdapter:
    def __init__(self, registry: DatasetRegistry) -> None:
        self.registry = registry

    def import_dataset(self, request: DatasetImportRequest) -> DatasetSummary:
        root = Path(request.path).expanduser().absolute()
        if not root.is_dir():
            raise ValueError(f"数据集目录不存在：{root}")
        try:
            dataset = open_dataset(
                root,
                names=request.names or None,
                source_format=request.source_format,
                task_type=request.task_type,
                **request.sdk_options(),
            ).profile()
        except AnnotationSourceError as error:
            raise _annotation_source_error(error) from error
        except UnsupportedDatasetLayoutError as error:
            raise ValueError("未发现支持的数据集结构") from error
        if not dataset.raw_samples:
            raise ValueError(f"数据集目录中没有支持的图片：{root}")
        formats = {part.source_format for part in dataset.sources if part.source_format}
        if len(formats) > 1:
            raise ValueError("原生划分的标注格式不一致")
        source_format = next(iter(formats), None)
        annotation_status = request.annotation_status or ("annotated" if source_format else "unannotated")
        if (annotation_status == "unannotated") != (source_format is None):
            raise ValueError("标注状态与标注格式不一致")
        metadata = request.model_dump(include=set(DatasetMetadata.model_fields))
        metadata.update(name=request.name or root.name, annotation_status=annotation_status)
        record = DatasetRecord(
            **metadata,
            id=f"ds_{uuid4().hex}",
            display_name=metadata["name"],
            root=str(root),
            source_format=source_format,
            names=list(dataset.class_names),
            scan=dataset.export(),
        )
        self._publish_scan(record, dataset)
        return self.summarize(record, include_preview=True)

    def list_datasets(self) -> list[DatasetSummary]:
        return [self.summarize(record, include_preview=True) for record in self.registry.list()]

    def refresh(self, record: DatasetRecord, options: DatasetScanOptions | None = None) -> DatasetSummary:
        updated = record.model_copy(deep=True)
        self._scan(updated, options)
        return self.summarize(updated, include_preview=True)

    def summarize(self, record: DatasetRecord, include_preview: bool = False) -> DatasetSummary:
        values = record.model_dump(include=set(DatasetMetadata.model_fields))
        values.update(record.statistics)
        values.update(
            id=record.id,
            root=record.root,
            source_format=record.source_format,
            annotation_status=record.annotation_status,
            sample_composition=record.sample_composition,
            created_at=record.created_at,
            updated_at=record.updated_at,
            last_scanned_at=record.last_scanned_at,
            is_native_split=record.is_native_split,
            split_counts=record.split_counts,
            snapshot_id=record.snapshot_id,
        )
        for field in (
            "image_count",
            "label_count",
            "positive_image_count",
            "background_count",
            "invalid_image_count",
            "orphan_label_count",
            "instance_count",
        ):
            values.setdefault(field, 0)
        summary = DatasetSummary(**values)
        if record.scan_error:
            summary.path_status, summary.path_message = "invalid", record.scan_error
        try:
            if not Path(record.root).is_dir():
                summary.path_status, summary.path_message = "missing", "数据集目录不存在"
        except PermissionError as error:
            summary.path_status, summary.path_message = "permission_denied", f"无权读取目录：{error.filename}"
        except OSError as error:
            summary.path_status, summary.path_message = "invalid", str(error)
        if not include_preview or summary.path_status != "accessible":
            summary.preview = None
        return summary

    def _scan(self, record: DatasetRecord, options: DatasetScanOptions | None = None) -> None:
        previous = self._build(record)
        scan_options = {"check_annotations": previous.annotations_checked, "check_images": previous.images_checked}
        if options is not None:
            scan_options.update(options.sdk_options())
        requested_names = previous.sources[0].requested_names
        dataset = open_dataset(
            record.root,
            names=list(requested_names) if requested_names is not None else None,
            source_format=record.source_format,
            task_type=record.task_type,
            **scan_options,
        ).profile()
        formats = {part.source_format for part in dataset.sources if part.source_format}
        if len(formats) > 1:
            raise ValueError("原生划分的标注格式不一致")
        record.source_format = next(iter(formats), None)
        if record.source_format is None:
            record.annotation_status = "unannotated"
        elif record.annotation_status in {None, "unannotated"}:
            record.annotation_status = "annotated"
        self._publish_scan(record, dataset)

    def check_images(self, record: DatasetRecord) -> DatasetSummary:
        updated = record.model_copy(deep=True)
        dataset = self._build(updated)
        # Physical scans come from open_dataset: one source per native partition.
        checked = [Dataset.from_profile(source).check_images() for source in dataset.sources]
        dataset = DatasetCollection(checked, splits=list(dataset.partition_stats)).profile()
        self._publish_scan(updated, dataset)
        return self.summarize(updated, include_preview=True)

    def _publish_scan(self, record: DatasetRecord, dataset: DatasetCollectionProfile) -> None:
        profile = dataset
        record.names = list(profile.class_names)
        record.class_ids = list(profile.class_ids)
        record.scan = dataset.export()
        summary = self._profile(record, dataset)
        if len(dataset):
            try:
                summary.preview = self._sample_view(record, dataset, 0)
            except (OSError, ValueError):
                # An unchecked image can fail to render without changing its scan classification.
                pass
        record.sample_composition = summary.sample_composition
        record.statistics = summary.model_dump(
            include={
                "image_count",
                "total_image_count",
                "sample_errors",
                "scan_warnings",
                "annotations_checked",
                "images_checked",
                "preview",
                "label_count",
                "positive_image_count",
                "background_count",
                "invalid_image_count",
                "orphan_label_count",
                "instance_count",
                "classes",
            }
        )
        record.last_scanned_at = utc_text()
        record.scan_error = ""
        snapshot, directory = prepare_snapshot(record, self.registry, dataset)
        record.snapshot_id = snapshot.id
        record.is_native_split = snapshot.is_native_split
        record.split_counts = {name: snapshot.counts[name] for name in ("train", "val", "test")}
        try:
            self.registry.publish_snapshot(record, snapshot)
            if directory and record.snapshot_id != snapshot.id:
                shutil.rmtree(directory, ignore_errors=True)
        except Exception:
            if directory:
                shutil.rmtree(directory, ignore_errors=True)
            raise

    def _profile(self, record: DatasetRecord, dataset: DatasetCollectionProfile | None = None) -> DatasetSummary:
        dataset = dataset if dataset is not None else self._build(record)
        profile = dataset
        unannotated = record.source_format is None
        classes = (
            [
                ClassStat(id=class_id, name=name, instances=count, color=CLASS_COLORS[class_id % len(CLASS_COLORS)])
                for class_id, name, count in zip(profile.class_ids, profile.class_names, profile.class_instances)
            ]
            if not unannotated
            else []
        )
        sample_composition = (
            classify_sample_composition(
                image_count=profile.images,
                background_count=profile.background_images if not unannotated else 0,
                instance_count=profile.instances,
            )
            if profile.images and not unannotated
            else None
        )
        return DatasetSummary(
            id=record.id,
            name=record.display_name,
            root=record.root,
            source_format=record.source_format,
            annotation_status=record.annotation_status,
            sample_composition=sample_composition,
            image_count=profile.images,
            total_image_count=profile.total_images,
            sample_errors=[error.as_dict() for error in profile.errors],
            scan_warnings=list(profile.warnings),
            annotations_checked=profile.annotations_checked,
            images_checked=profile.images_checked,
            label_count=profile.label_files,
            positive_image_count=profile.positive_images,
            background_count=profile.background_images if not unannotated else 0,
            invalid_image_count=profile.invalid_images,
            orphan_label_count=profile.orphan_labels,
            instance_count=profile.instances,
            classes=classes,
            preview=None,
        )

    def sample(self, dataset_id: str, index: int) -> SampleView:
        record = self.require_record(dataset_id)
        dataset = self._build(record)
        return self._sample_view(record, dataset, index)

    def _sample_view(self, record: DatasetRecord, dataset: DatasetCollectionProfile, index: int) -> SampleView:
        if not 0 <= index < len(dataset):
            raise IndexError("样本索引超出范围")
        sample = dataset[index]
        info = read_image_info(sample.image_path)
        annotation = dataset.annotation(sample, image_info=info)
        target = [(item.bbox, item.category_id) for item in annotation.items]
        boxes: list[BoundingBox] = []
        for box, cls_id in target:
            bbox = [box.x1, box.y1, box.x2, box.y2]
            category_id = int(cls_id)
            category = dict(zip(record.class_ids, record.names)).get(category_id) or f"{category_id} 未指定"
            boxes.append(
                BoundingBox(
                    x1=bbox[0],
                    y1=bbox[1],
                    x2=bbox[2],
                    y2=bbox[3],
                    category=category,
                    category_id=category_id,
                    color=CLASS_COLORS[category_id % len(CLASS_COLORS)],
                )
            )
        return SampleView(
            index=index,
            filename=sample.image_path.name,
            image_url=f"/api/datasets/{record.id}/samples/{index}/image",
            width=info.width,
            height=info.height,
            boxes=boxes,
        )

    def image_path(self, dataset_id: str, index: int) -> Path:
        record = self.require_record(dataset_id)
        dataset = self._build(record)
        if not 0 <= index < len(dataset):
            raise IndexError("样本索引超出范围")
        return dataset[index].image_path

    def image_paths(self, dataset_id: str) -> list[Path]:
        record = self.require_record(dataset_id)
        return list(self._build(record).image_paths)

    def require_record(self, dataset_id: str) -> DatasetRecord:
        record = self.registry.get(dataset_id)
        if record is None:
            raise KeyError("演示数据集仅用于展示，请先从后端目录选择数据集")
        return record

    def default_output(self, record: DatasetRecord, operation: str) -> Path:
        return Path(record.root).parent / f"{Path(record.root).name}_{operation}"

    def execute(
        self,
        record: DatasetRecord,
        operation: str,
        output_dir: str | None,
        options: dict[str, Any],
        progress: ProgressCallback,
        cancelled: Event,
    ) -> dict[str, Any]:
        output = Path(output_dir).expanduser().resolve() if output_dir else self.default_output(record, operation)
        root = Path(record.root).resolve()
        if output == root:
            raise ValueError("输出目录不能与输入数据集目录相同")
        if output.exists() and any(output.iterdir()) and not options.get("overwrite", False):
            raise ValueError(f"输出目录非空，请更换目录或启用覆盖：{output}")
        output.mkdir(parents=True, exist_ok=True)
        if operation == "convert":
            return self._convert(record, output, options, progress, cancelled)
        if operation == "split":
            return self._split(record, output, options, progress, cancelled)
        if operation == "integrity":
            return self._integrity(record, output, progress, cancelled)
        raise ValueError(f"不支持的操作：{operation}")

    def _convert(self, record, output, options, progress, cancelled):
        dataset = self._build(record)
        target_format = str(options.get("target_format", "voc")).lower()

        def on_progress(index, total, sample):
            self._check_cancelled(cancelled)
            progress(round(index / total * 100), f"正在转换 {sample.image_path.name}")

        convert_dataset(
            dataset,
            target_format=target_format,
            names=options.get("names"),
            out_dir=output,
            progress=on_progress,
            check_cancelled=lambda: self._check_cancelled(cancelled),
        )
        return {
            "output_dir": str(output),
            "converted_labels": dataset.label_files,
            "target_format": target_format,
        }

    def _split(self, record, output, options, progress, cancelled):
        dataset = self._build(record)
        self._check_cancelled(cancelled)
        rates = options.get("rates", [0.8, 0.15, 0.05])
        seed = int(options.get("seed", 22))
        progress(35, "正在随机打乱样本")
        splits = partition_paths(dataset.image_paths, rates=rates, seed=seed)
        self._check_cancelled(cancelled)
        paths = save_partition_txts(splits, output)
        progress(100, "数据集划分完成")
        return {
            "output_dir": str(output),
            "seed": seed,
            "counts": {key: len(value) for key, value in splits.items()},
            "files": {key: str(value) for key, value in paths.items()},
        }

    def _integrity(self, record, output, progress, cancelled):
        dataset = self._build(record)
        self._check_cancelled(cancelled)
        progress(10, "正在生成数据集画像")
        profile = dataset
        self._check_cancelled(cancelled)
        missing_labels = [sample.image_path.name for sample in dataset if sample.label_path is None]
        report = output / "integrity-report.txt"
        lines = [
            f"dataset: {record.root}",
            f"images: {profile.images}",
            f"positive_images: {profile.positive_images}",
            f"background_images: {profile.background_images}",
            f"invalid_images: {profile.invalid_images}",
            f"instances: {profile.instances}",
            f"missing_labels: {len(missing_labels)}",
            *[f"  - {name}" for name in missing_labels],
            f"orphan_labels: {profile.orphan_labels}",
            f"errors: {len(profile.errors)}",
            *[f"  - [{error.kind}] {error.path}: {error.message}" for error in profile.errors],
        ]
        report.write_text("\n".join(lines) + "\n", encoding="utf-8")
        progress(100, "完整性检查完成")
        return {
            "output_dir": str(output),
            "report": str(report),
            "missing_labels": len(missing_labels),
            "orphan_labels": profile.orphan_labels,
            "invalid_images": profile.invalid_images,
            "background_images": profile.background_images,
            "positive_images": profile.positive_images,
            "instances": profile.instances,
            "errors": [error.as_dict() for error in profile.errors],
        }

    @staticmethod
    def _check_cancelled(cancelled: Event) -> None:
        if cancelled.is_set():
            raise JobCancelled("任务已取消")

    def _build(self, record: DatasetRecord) -> DatasetCollectionProfile:
        if not record.scan:
            raise ValueError("没有扫描结果，请重新扫描数据集")
        return DatasetCollectionProfile.from_json(record.scan)

    @staticmethod
    def looks_like_dataset(path: Path) -> bool:
        try:
            _, parts = discover_parts(path)
            return any(part.discovery.image_dir and get_image_paths(part.discovery.image_dir) for part in parts)
        except (OSError, ValueError):
            return False

    @staticmethod
    def demo_summary() -> DatasetSummary:
        return DatasetSummary(
            id="demo",
            name="demo_dataset",
            root="演示数据",
            source_format="yolo",
            annotation_status="annotated",
            sample_composition="mixed",
            image_count=2480,
            label_count=2362,
            positive_image_count=2362,
            background_count=118,
            invalid_image_count=0,
            orphan_label_count=0,
            instance_count=6312,
            is_demo=True,
            classes=[
                ClassStat(id=0, name="person", instances=2451, color=CLASS_COLORS[0]),
                ClassStat(id=1, name="car", instances=2936, color=CLASS_COLORS[1]),
                ClassStat(id=2, name="bicycle", instances=925, color=CLASS_COLORS[2]),
            ],
            preview=SampleView(
                index=127,
                filename="demo_street_0128.png",
                image_url="/demo-street.png",
                width=1536,
                height=1024,
                boxes=[
                    BoundingBox(
                        x1=154, y1=370, x2=326, y2=790, category="person", category_id=0, color=CLASS_COLORS[0]
                    ),
                    BoundingBox(x1=680, y1=485, x2=920, y2=680, category="car", category_id=1, color=CLASS_COLORS[1]),
                    BoundingBox(
                        x1=1284, y1=407, x2=1460, y2=710, category="bicycle", category_id=2, color=CLASS_COLORS[2]
                    ),
                ],
            ),
        )
