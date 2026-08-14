from pathlib import Path
from threading import Event

import cv2
import numpy as np
import pytest

from backend.vision_workbench.dsetkit_adapter import DsetkitAdapter
from backend.vision_workbench.infrastructure.filesystem import DatasetRegistry
from backend.vision_workbench.models import DatasetImportRequest


def make_yolo_dataset(root: Path) -> Path:
    dataset = root / "sample"
    images = dataset / "images"
    labels = dataset / "labels"
    images.mkdir(parents=True)
    labels.mkdir()
    image = np.full((100, 160, 3), 220, dtype=np.uint8)
    cv2.rectangle(image, (40, 20), (120, 80), (40, 90, 200), -1)
    assert cv2.imwrite(str(images / "image_001.jpg"), image)
    (labels / "image_001.txt").write_text("0 0.5 0.5 0.5 0.6\n", encoding="utf-8")
    return dataset


def test_import_and_preview_yolo_dataset(tmp_path: Path) -> None:
    dataset = make_yolo_dataset(tmp_path)
    adapter = DsetkitAdapter(DatasetRegistry(tmp_path / "state"))
    summary = adapter.import_dataset(DatasetImportRequest(path=str(dataset), names=["object"]))
    assert summary.image_count == 1
    assert summary.instance_count == 1
    assert summary.annotation_status == "annotated"
    assert summary.sample_composition == "positive_only"
    assert summary.preview is not None
    assert summary.preview.boxes[0].category == "object"


def test_profile_exposes_invalid_images_and_orphan_labels(tmp_path: Path) -> None:
    dataset = make_yolo_dataset(tmp_path)
    (dataset / "images" / "z_broken.jpg").write_bytes(b"not-a-jpeg")
    (dataset / "labels" / "orphan.txt").write_text("0 0.5 0.5 0.5 0.5\n", encoding="utf-8")

    adapter = DsetkitAdapter(DatasetRegistry(tmp_path / "state"))
    summary = adapter.import_dataset(DatasetImportRequest(path=str(dataset), names=["object"]))

    assert summary.image_count == 2
    assert summary.positive_image_count == 1
    assert summary.invalid_image_count == 1
    assert summary.orphan_label_count == 1
    assert summary.label_count == 2


def test_discovery_supports_voc_annotations_alias(tmp_path: Path) -> None:
    dataset = tmp_path / "voc-sample"
    images = dataset / "images"
    annotations = dataset / "Annotations"
    images.mkdir(parents=True)
    annotations.mkdir()
    image = np.full((40, 60, 3), 120, dtype=np.uint8)
    assert cv2.imwrite(str(images / "sample.jpg"), image)
    (annotations / "sample.XML").write_text(
        """<annotation><filename>sample.jpg</filename><size><width>60</width><height>40</height></size><object><name>object</name><bndbox><xmin>1</xmin><ymin>2</ymin><xmax>30</xmax><ymax>20</ymax></bndbox></object></annotation>""",
        encoding="utf-8",
    )

    adapter = DsetkitAdapter(DatasetRegistry(tmp_path / "state"))
    summary = adapter.import_dataset(DatasetImportRequest(path=str(dataset)))

    assert summary.source_format == "voc"
    assert [item.name for item in summary.classes] == ["object"]
    assert summary.instance_count == 1


def test_ambiguous_annotation_directories_require_explicit_format(tmp_path: Path) -> None:
    dataset = make_yolo_dataset(tmp_path)
    (dataset / "labelme").mkdir()
    adapter = DsetkitAdapter(DatasetRegistry(tmp_path / "state"))

    with pytest.raises(ValueError, match="多个标注目录"):
        adapter.import_dataset(DatasetImportRequest(path=str(dataset), names=["object"]))

    summary = adapter.import_dataset(DatasetImportRequest(path=str(dataset), source_format="yolo", names=["object"]))
    assert summary.source_format == "yolo"


def test_import_unannotated_image_dataset(tmp_path: Path) -> None:
    dataset = tmp_path / "raw-images"
    images = dataset / "images"
    images.mkdir(parents=True)
    image = np.full((40, 60, 3), 120, dtype=np.uint8)
    assert cv2.imwrite(str(images / "raw.jpg"), image)

    registry = DatasetRegistry(tmp_path / "state")
    adapter = DsetkitAdapter(registry)
    summary = adapter.import_dataset(DatasetImportRequest(path=str(dataset)))

    assert summary.source_format == "unannotated"
    assert summary.annotation_status == "unannotated"
    assert summary.sample_composition is None
    assert summary.label_count == 0
    assert summary.background_count == 0
    assert summary.preview is not None
    assert summary.preview.boxes == []
    record = registry.get(summary.id)
    assert record is not None
    assert record.annotation_status == "unannotated"
    assert record.sample_composition is None


def test_annotated_dataset_sample_composition_is_mutually_exclusive(tmp_path: Path) -> None:
    image = np.full((40, 60, 3), 120, dtype=np.uint8)

    negative = tmp_path / "negative"
    (negative / "images").mkdir(parents=True)
    (negative / "labels").mkdir()
    assert cv2.imwrite(str(negative / "images" / "negative.jpg"), image)
    (negative / "labels" / "negative.txt").write_text("", encoding="utf-8")

    mixed = tmp_path / "mixed"
    (mixed / "images").mkdir(parents=True)
    (mixed / "labels").mkdir()
    for name in ("positive", "background"):
        assert cv2.imwrite(str(mixed / "images" / f"{name}.jpg"), image)
    (mixed / "labels" / "positive.txt").write_text("0 0.5 0.5 0.5 0.5\n", encoding="utf-8")
    (mixed / "labels" / "background.txt").write_text("", encoding="utf-8")

    adapter = DsetkitAdapter(DatasetRegistry(tmp_path / "state"))
    negative_summary = adapter.import_dataset(DatasetImportRequest(path=str(negative), names=["object"]))
    mixed_summary = adapter.import_dataset(DatasetImportRequest(path=str(mixed), names=["object"]))

    assert negative_summary.annotation_status == "annotated"
    assert negative_summary.sample_composition == "negative_only"
    assert mixed_summary.annotation_status == "annotated"
    assert mixed_summary.sample_composition == "mixed"


def test_split_is_non_destructive(tmp_path: Path) -> None:
    dataset = make_yolo_dataset(tmp_path)
    registry = DatasetRegistry(tmp_path / "state")
    adapter = DsetkitAdapter(registry)
    summary = adapter.import_dataset(DatasetImportRequest(path=str(dataset), names=["object"]))
    record = registry.get(summary.id)
    assert record is not None
    output = tmp_path / "split-output"
    result = adapter.execute(
        record=record,
        operation="split",
        output_dir=str(output),
        options={"rates": [0.8], "seed": 42},
        progress=lambda _value, _message: None,
        cancelled=Event(),
    )
    assert (output / "train.txt").is_file()
    assert (output / "val.txt").is_file()
    assert (dataset / "images" / "image_001.jpg").is_file()
    assert result["counts"]["val"] == 1
