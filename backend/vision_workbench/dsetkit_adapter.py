from __future__ import annotations

import hashlib
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from threading import Event
from typing import Any, Callable

from dsetkit import Dataset, DatasetDiscovery, discover_dataset
from dsetkit.annotations.io import convert as convert_annotation
from dsetkit.annotations.registry import get_format_spec
from dsetkit.split import save_split_txts, split_paths
from dsetkit.utils.image import get_image_paths, read_image_info

from .domain.datasets.models import DatasetRecord
from .domain.datasets.policies import classify_sample_composition
from .infrastructure.filesystem import DatasetRegistry
from .models import BoundingBox, ClassStat, DatasetImportRequest, DatasetSummary, SampleView

CLASS_COLORS = ("#22a35a", "#2563eb", "#f59e0b", "#9333ea", "#e11d48", "#0891b2")


class JobCancelled(RuntimeError):
    pass


ProgressCallback = Callable[[int, str], None]


class DsetkitAdapter:
    def __init__(self, registry: DatasetRegistry) -> None:
        self.registry = registry

    def import_dataset(self, request: DatasetImportRequest) -> DatasetSummary:
        root = Path(request.path).expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f"数据集目录不存在：{root}")
        discovery = discover_dataset(root)
        if discovery.image_dir is None:
            raise ValueError(f"数据集缺少 images 目录：{root}")
        if not get_image_paths(discovery.image_dir):
            raise ValueError(f"数据集目录中没有支持的图片：{discovery.image_dir}")
        source_format, label_dir = self._select_annotation_source(discovery, request.source_format)
        if source_format == "unannotated":
            if request.names:
                raise ValueError("未标注数据集不能设置类别名称")
            names = []
        else:
            assert label_dir is not None
            names = request.names or self._infer_names(label_dir, source_format)
        digest = hashlib.sha1(str(root).encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
        record = DatasetRecord(
            id=f"ds_{digest}",
            name=root.name,
            display_name=request.name or root.name,
            root=str(root),
            source_format=source_format,
            names=names,
            annotation_status="unannotated" if source_format == "unannotated" else "annotated",
        )
        self.registry.upsert(record)
        try:
            return self.summarize(record, include_preview=True)
        except Exception:
            self.registry.remove(record.id)
            raise

    def list_datasets(self) -> list[DatasetSummary]:
        summaries: list[DatasetSummary] = []
        for record in self.registry.list():
            try:
                summaries.append(self.summarize(record, include_preview=True))
            except (OSError, ValueError):
                continue
        if not summaries:
            summaries.append(self.demo_summary())
        return summaries

    def summarize(self, record: DatasetRecord, include_preview: bool = False) -> DatasetSummary:
        if record.annotation_status == "unannotated" or record.source_format == "unannotated":
            root = Path(record.root)
            discovery = discover_dataset(root)
            if discovery.image_dir is None:
                raise ValueError(f"数据集缺少 images 目录：{root}")
            dataset = Dataset(names=[], image_dir=discovery.image_dir)
            dataset.build()
            profile = dataset.profile()
            paths = list(dataset.image_paths)
            if record.annotation_status != "unannotated" or record.sample_composition is not None:
                record.annotation_status = "unannotated"
                record.sample_composition = None
                self.registry.upsert(record)
            return DatasetSummary(
                id=record.id,
                name=record.display_name,
                root=record.root,
                source_format="unannotated",
                annotation_status="unannotated",
                sample_composition=None,
                image_count=profile.images,
                label_count=0,
                positive_image_count=0,
                background_count=0,
                invalid_image_count=profile.invalid_images,
                orphan_label_count=0,
                instance_count=0,
                classes=[],
                preview=self.sample(record.id, 0) if include_preview and paths else None,
            )

        dataset = self._build(record)
        profile = dataset.profile()
        classes = [
            ClassStat(
                id=index,
                name=name,
                instances=profile.class_instances[index],
                color=CLASS_COLORS[index % len(CLASS_COLORS)],
            )
            for index, name in enumerate(record.names)
        ]
        sample_composition = classify_sample_composition(
            image_count=profile.images,
            background_count=profile.background_images,
            instance_count=profile.instances,
        )
        if record.annotation_status != "annotated" or record.sample_composition != sample_composition:
            record.annotation_status = "annotated"
            record.sample_composition = sample_composition
            self.registry.upsert(record)
        return DatasetSummary(
            id=record.id,
            name=record.display_name,
            root=record.root,
            source_format=record.source_format,
            annotation_status="annotated",
            sample_composition=sample_composition,
            image_count=profile.images,
            label_count=profile.label_files,
            positive_image_count=profile.positive_images,
            background_count=profile.background_images,
            invalid_image_count=profile.invalid_images,
            orphan_label_count=profile.orphan_labels,
            instance_count=profile.instances,
            classes=classes,
            preview=self.sample(record.id, 0) if include_preview and len(dataset) else None,
        )

    def sample(self, dataset_id: str, index: int) -> SampleView:
        record = self.require_record(dataset_id)
        if record.annotation_status == "unannotated" or record.source_format == "unannotated":
            paths = self._image_paths_from_root(Path(record.root))
            if not 0 <= index < len(paths):
                raise IndexError("样本索引超出范围")
            image_path = paths[index]
            info = read_image_info(image_path)
            return SampleView(
                index=index,
                filename=image_path.name,
                image_url=f"/api/datasets/{dataset_id}/samples/{index}/image",
                width=info.width,
                height=info.height,
                boxes=[],
            )
        dataset = self._build(record)
        if not 0 <= index < len(dataset):
            raise IndexError("样本索引超出范围")
        sample = dataset[index]
        info = read_image_info(sample.image_path)
        target = dataset.ground_truth(sample)
        boxes: list[BoundingBox] = []
        for bbox, cls_id in zip(target.boxes.tolist(), target.cls.tolist()):
            category_id = int(cls_id)
            category = record.names[category_id] if 0 <= category_id < len(record.names) else f"class_{category_id}"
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
            image_url=f"/api/datasets/{dataset_id}/samples/{index}/image",
            width=info.width,
            height=info.height,
            boxes=boxes,
        )

    def image_path(self, dataset_id: str, index: int) -> Path:
        record = self.require_record(dataset_id)
        if record.annotation_status == "unannotated" or record.source_format == "unannotated":
            paths = self._image_paths_from_root(Path(record.root))
            if not 0 <= index < len(paths):
                raise IndexError("样本索引超出范围")
            return paths[index]
        dataset = self._build(record)
        if not 0 <= index < len(dataset):
            raise IndexError("样本索引超出范围")
        return dataset[index].image_path

    def image_paths(self, dataset_id: str) -> list[Path]:
        record = self.require_record(dataset_id)
        if record.annotation_status == "unannotated" or record.source_format == "unannotated":
            return self._image_paths_from_root(Path(record.root))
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
        target_format = str(options.get("target_format", "voc"))
        try:
            get_format_spec(target_format)
        except ValueError as error:
            raise ValueError(f"不支持的目标格式：{target_format}") from error
        image_out = output / "images"
        image_out.mkdir(parents=True, exist_ok=True)
        total = max(len(dataset), 1)
        converted = 0
        for index, sample in enumerate(dataset, start=1):
            self._check_cancelled(cancelled)
            shutil.copy2(sample.image_path, image_out / sample.image_path.name)
            if sample.label_path:
                convert_annotation(
                    label_path=str(sample.label_path),
                    image_path=str(sample.image_path),
                    target_format=target_format,
                    source_format=record.source_format,
                    names=record.names,
                    out_dir=str(output),
                )
                converted += 1
            progress(round(index / total * 100), f"正在转换 {sample.image_path.name}")
        return {"output_dir": str(output), "converted_labels": converted, "target_format": target_format}

    def _split(self, record, output, options, progress, cancelled):
        dataset = self._build(record)
        self._check_cancelled(cancelled)
        rates = options.get("rates", [0.8, 0.1, 0.1])
        seed = int(options.get("seed", 42))
        progress(35, "正在随机打乱样本")
        splits = split_paths(dataset.image_paths, rates=rates, seed=seed)
        self._check_cancelled(cancelled)
        paths = save_split_txts(splits, output)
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
        profile = dataset.profile()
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

    def _build(self, record: DatasetRecord) -> Dataset:
        if record.source_format == "unannotated":
            raise ValueError("未标注数据集不支持需要标注信息的操作")
        root = Path(record.root)
        discovery = discover_dataset(root)
        source_format, label_dir = self._select_annotation_source(discovery, record.source_format)
        if discovery.image_dir is None or label_dir is None:
            raise ValueError(f"数据集布局无效：{root}")
        dataset = Dataset(
            names=record.names,
            image_dir=discovery.image_dir,
            label_dir=label_dir,
            source_format=source_format,
        )
        dataset.build()
        return dataset

    @staticmethod
    def _image_paths_from_root(root: Path) -> list[Path]:
        discovery = discover_dataset(root)
        return get_image_paths(discovery.image_dir) if discovery.image_dir is not None else []

    @staticmethod
    def _select_annotation_source(
        discovery: DatasetDiscovery,
        requested: str | None,
    ) -> tuple[str, Path | None]:
        candidates = [(candidate.annotation_format, candidate.label_dir) for candidate in discovery.candidates]
        if discovery.annotation_format is not None and discovery.label_dir is not None:
            candidates.append((discovery.annotation_format, discovery.label_dir))
        if requested:
            if requested == "unannotated":
                if candidates:
                    raise ValueError("目录中已存在标注，不能强制作为未标注数据集导入")
                return "unannotated", None
            get_format_spec(requested)
            matches = [label_dir for source_format, label_dir in candidates if source_format == requested]
            if len(matches) != 1:
                raise ValueError(f"未找到唯一的 {requested} 标注目录")
            return requested, matches[0]
        if len(candidates) > 1:
            raise ValueError("检测到多个标注目录，请明确选择标注格式")
        if candidates:
            return candidates[0]
        return "unannotated", None

    @staticmethod
    def looks_like_dataset(path: Path) -> bool:
        try:
            discovery = discover_dataset(path)
            return discovery.image_dir is not None and bool(get_image_paths(discovery.image_dir))
        except (OSError, ValueError):
            return False

    @staticmethod
    def _infer_names(label_dir: Path, source_format: str) -> list[str]:
        suffix = get_format_spec(source_format).suffix
        label_paths = (path for path in label_dir.iterdir() if path.is_file() and path.suffix.lower() == suffix)
        if source_format == "labelme":
            names: set[str] = set()
            for path in label_paths:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    names.update(str(shape["label"]) for shape in data.get("shapes", []) if shape.get("label"))
                except (OSError, json.JSONDecodeError, TypeError):
                    continue
            return sorted(names)
        if source_format == "voc":
            names = set()
            for path in label_paths:
                try:
                    root = ET.parse(path).getroot()
                    names.update(name for name in (obj.findtext("name") for obj in root.findall("object")) if name)
                except (OSError, ET.ParseError):
                    continue
            return sorted(names)
        maximum = -1
        for path in label_paths:
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    parts = line.split()
                    if parts:
                        maximum = max(maximum, int(float(parts[0])))
            except (OSError, ValueError):
                continue
        return [f"class_{index}" for index in range(maximum + 1)]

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
