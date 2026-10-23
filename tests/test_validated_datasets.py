from threading import Event

import cv2
import numpy as np
import pytest

from backend.vision_workbench.bootstrap import build_services
from backend.vision_workbench.config import Settings
from backend.vision_workbench.domain.datasets.models import DatasetSplitCreate, SplitRates
from backend.vision_workbench.models import DatasetImportRequest
from backend.vision_workbench.physical_snapshots import snapshot_paths, verify_snapshot


def image(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    assert cv2.imwrite(str(path), np.zeros((40, 60, 3), dtype=np.uint8))


def setup(tmp_path, *, content_fingerprints=False):
    root = tmp_path / "source" / "mixed"
    (root / "labels").mkdir(parents=True)
    for name in ("positive", "background", "bad_label", "broken"):
        image(root / "images" / f"{name}.png")
    (root / "images" / "broken.png").write_bytes(b"broken")
    (root / "labels" / "positive.txt").write_text("0 0.5 0.5 0.5 0.5\n")
    (root / "labels" / "background.txt").write_text("")
    (root / "labels" / "bad_label.txt").write_text("0 0 0 1 0 1 1 0 1")
    services = build_services(
        Settings(
            _env_file=None, home=tmp_path / "state", data_root=root.parent, content_fingerprints=content_fingerprints
        )
    )
    return services, root


def test_valid_view_drives_counts_previews_snapshots_splits_and_conversion(tmp_path):
    services, root = setup(tmp_path)
    summary = services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True, names=["object"]))
    assert summary.total_image_count == 4 and summary.image_count == 2
    assert summary.invalid_image_count == 2 and summary.background_count == 1
    assert summary.sample_composition == "mixed" and len(summary.sample_errors) == 2
    assert summary.preview.filename == "background.png"
    registry = services.datasets.registry
    snapshot = registry.snapshot(summary.id, summary.snapshot_id)
    expected = {root / "images" / "positive.png", root / "images" / "background.png"}
    assert set(snapshot_paths(registry, snapshot, "all")) == expected
    split = services.datasets.create_split(summary.id, DatasetSplitCreate(rates=SplitRates(train=0.5, val=0.5)))
    assert sum(split.counts.values()) == 2
    output = tmp_path / "converted"
    services.datasets.engine.execute(
        registry.get(summary.id), "convert", str(output), {"target_format": "voc"}, lambda *args: None, Event()
    )
    assert not (output / "images").exists()
    assert len(list((output / "xmls").iterdir())) == 2
    assert set(snapshot_paths(registry, snapshot, "all")) == expected


def test_bad_voc_first_sample_never_breaks_registration_or_list(tmp_path):
    services, root = setup(tmp_path)
    # Select VOC explicitly; malformed YOLO is a separate source and is not read.
    (root / "Annotations").mkdir()
    (root / "Annotations" / "background.xml").write_text("<annotation><broken")
    summary = services.datasets.import_dataset(
        DatasetImportRequest(path="mixed", check_images=True, names=["object"], source_format="voc")
    )
    assert summary.invalid_image_count == 2
    assert summary.preview.filename == "bad_label.png"
    assert services.datasets.list()[0].id == summary.id


def test_all_invalid_remains_manageable_without_becoming_background(tmp_path):
    services, root = setup(tmp_path)
    for name in ("background", "positive"):
        (root / "labels" / f"{name}.txt").write_text("invalid")
    summary = services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True, names=["object"]))
    assert summary.image_count == summary.background_count == summary.positive_image_count == 0
    assert summary.invalid_image_count == summary.total_image_count == 4
    assert summary.sample_composition is None and summary.preview is None
    assert services.datasets.list()[0].invalid_image_count == 4
    assert services.datasets.remove(summary.id)


def test_access_reuses_scan_and_explicit_refresh_rejects_new_links(tmp_path):
    services, root = setup(tmp_path)
    summary = services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True, names=["object"]))
    (root / "images" / "link.png").symlink_to(root / "images" / "positive.png")
    assert services.datasets.list()[0].path_status == "accessible"
    assert services.datasets.sample_image(summary.id, 0).name == "background.png"
    before = services.datasets.registry.get(summary.id)
    with pytest.raises(ValueError, match="Symbolic links"):
        services.datasets.refresh(summary.id)
    assert services.datasets.registry.get(summary.id) == before


def test_registration_rejects_dataset_root_symlink(tmp_path):
    services, root = setup(tmp_path)
    (root.parent / "alias").symlink_to(root)
    with pytest.raises(ValueError, match="符号链接"):
        services.datasets.import_dataset(DatasetImportRequest(path="alias", names=["object"]))


def test_default_never_hashes_file_contents_and_list_never_rebuilds(tmp_path, monkeypatch):
    import backend.vision_workbench.physical_snapshots as snapshots

    services, root = setup(tmp_path)

    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected content hash or dataset rebuild")

    monkeypatch.setattr(snapshots, "file_hashes", forbidden)
    summary = services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True, names=["object"]))
    registry = services.datasets.registry
    snapshot = registry.snapshot(summary.id, summary.snapshot_id)
    assert snapshot.content_hashes == {}
    assert services.datasets.snapshots(summary.id)[0]["content_fingerprints"] is False
    (root / "labels" / "positive.txt").write_text("0 0.5 0.5 0.25 0.25")
    verify_snapshot(registry, snapshot)  # No claim to detect same-path content changes in default mode.
    monkeypatch.setattr(services.datasets.engine, "_build", forbidden)
    assert services.datasets.list()[0].image_count == 2
    assert services.datasets.get(summary.id).preview is not None


def test_opt_in_hashes_only_valid_members_and_historical_hashes_remain_enforced(tmp_path):
    services, root = setup(tmp_path, content_fingerprints=True)
    summary = services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True, names=["object"]))
    registry = services.datasets.registry
    snapshot = registry.snapshot(summary.id, summary.snapshot_id)
    assert len(snapshot.content_hashes) == 4
    assert not any("broken" in path or "bad_label" in path for path in snapshot.content_hashes)
    registry.content_fingerprints = False
    (root / "labels" / "positive.txt").write_text("0 0.5 0.5 0.25 0.25")
    with pytest.raises(ValueError, match="已变化"):
        verify_snapshot(registry, snapshot)


def test_repair_enters_a_new_snapshot_without_rewriting_old_members(tmp_path):
    services, root = setup(tmp_path)
    summary = services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True, names=["object"]))
    registry = services.datasets.registry
    old = registry.snapshot(summary.id, summary.snapshot_id)
    before = snapshot_paths(registry, old, "all")
    (root / "labels" / "bad_label.txt").write_text("0 0.5 0.5 0.25 0.25")
    from backend.vision_workbench.models import DatasetScanOptions

    refreshed = services.datasets.refresh(summary.id, DatasetScanOptions(check_images=True))
    assert refreshed.image_count == 3 and refreshed.snapshot_id != old.id
    assert snapshot_paths(registry, old, "all") == before
    verify_snapshot(registry, old)  # A scan never rewrites the membership of an old snapshot.


def test_registration_builds_once(tmp_path, monkeypatch):
    services, root = setup(tmp_path)
    import backend.vision_workbench.dsetkit_adapter as adapter

    original = adapter.open_dataset
    calls = []

    def counted(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(adapter, "open_dataset", counted)
    services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True, names=["object"]))
    assert len(calls) == 1


def test_api_exposes_exclusions_and_reuses_scan_for_both_preview_routes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.vision_workbench.api.dependencies import get_services
    from backend.vision_workbench.main import app

    services, root = setup(tmp_path)
    monkeypatch.setattr(app, "dependency_overrides", {get_services: lambda: services})
    client = TestClient(app)
    response = client.post("/api/v2/datasets", json={"path": "mixed", "names": ["object"], "check_images": True})
    assert response.status_code == 200
    record = response.json()
    assert record["image_count"] == 2 and len(record["sample_errors"]) == 2
    (root / "labels" / "dangling.txt").symlink_to(root / "missing")
    for prefix in ("/api/datasets", "/api/v2/datasets"):
        for suffix in ("samples/0", "samples/0/image"):
            response = client.get(f"{prefix}/{record['id']}/{suffix}")
            assert response.status_code == 200
    assert client.get("/api/v2/datasets").status_code == 200


def test_sdk_default_options_and_explicit_image_check_survive_restart(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.vision_workbench.api.dependencies import get_services
    from backend.vision_workbench.main import app

    services, root = setup(tmp_path)
    monkeypatch.setattr(app, "dependency_overrides", {get_services: lambda: services})
    client = TestClient(app)
    response = client.post("/api/v2/datasets", json={"path": "mixed"})
    assert response.status_code == 200
    initial = response.json()
    assert initial["annotations_checked"] and not initial["images_checked"]
    assert initial["image_count"] == 3 and initial["invalid_image_count"] == 1
    assert initial["classes"] == [{"id": 0, "name": None, "instances": 1, "color": "#22a35a"}]
    assert initial["scan_warnings"]
    assert client.post("/api/v2/datasets", json={"path": "mixed", "source_format": "unannotated"}).status_code == 422
    restarted = build_services(services.settings)
    monkeypatch.setattr(app, "dependency_overrides", {get_services: lambda: restarted})
    import dsetkit.dataset

    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected repeated annotation scan")

    monkeypatch.setattr(dsetkit.dataset, "load", forbidden)
    checked = client.post(f"/api/v2/datasets/{initial['id']}/check-images").json()
    assert checked["images_checked"] and checked["image_count"] == 2
    assert checked["invalid_image_count"] == 2 and checked["background_count"] == 1
    assert checked["snapshot_id"] != initial["snapshot_id"]
    assert client.get(f"/api/v2/datasets/{initial['id']}/samples/1").status_code == 200
    assert client.get("/api/v2/datasets").json()[0]["images_checked"]
    from dsetkit import DatasetCollectionProfile

    old_snapshot = restarted.datasets.registry.snapshot(initial["id"], initial["snapshot_id"])
    assert not DatasetCollectionProfile.from_json(old_snapshot.scan).images_checked
    output = tmp_path / "restored-conversion"
    restarted.datasets.engine.execute(
        restarted.datasets.registry.get(initial["id"]), "convert", str(output),
        {"target_format": "voc", "names": ["object"]}, lambda *_: None, Event(),
    )
    assert sorted(path.name for path in output.rglob("*.xml")) == ["background.xml", "positive.xml"]


def test_sparse_yolo_ids_are_persisted_without_inventing_names(tmp_path):
    services, root = setup(tmp_path)
    (root / "labels" / "positive.txt").write_text("8 0.5 0.5 0.5 0.5")
    summary = services.datasets.import_dataset(DatasetImportRequest(path="mixed", check_images=True))
    assert [(c.id, c.name, c.instances) for c in summary.classes] == [(8, None, 1)]
    record = services.datasets.registry.get(summary.id)
    snapshot = services.datasets.registry.snapshot(summary.id, summary.snapshot_id)
    assert snapshot.class_ids == record.class_ids == [8] and snapshot.classes == [None]
    sample = services.datasets.sample(summary.id, 1)
    assert sample.boxes[0].category_id == 8 and sample.boxes[0].category == "8 未指定"
    split = services.datasets.create_split(summary.id, DatasetSplitCreate(rates=SplitRates(train=0.5, val=0.5)))
    assert sum(split.counts.values()) == 2


def test_refresh_preserves_scan_options_and_partial_annotation_status(tmp_path):
    services, _ = setup(tmp_path)
    initial = services.datasets.import_dataset(
        DatasetImportRequest(path="mixed", check_images=True, annotation_status="partially_annotated")
    )
    refreshed = services.datasets.refresh(initial.id)
    assert refreshed.images_checked and refreshed.annotations_checked
    assert refreshed.image_count == initial.image_count == 2
    assert refreshed.annotation_status == "partially_annotated"
    assert refreshed.snapshot_id == initial.snapshot_id


@pytest.mark.parametrize("fmt", ["voc", "labelme"])
def test_named_source_uses_valid_sample_order_and_ignores_supplied_names(tmp_path, fmt):
    import json

    from dsetkit import DatasetCollectionProfile

    root = tmp_path / "named"
    labels = root / ("Annotations" if fmt == "voc" else "labelme")
    labels.mkdir(parents=True)
    for stem, categories in (("a", ["zebra", "ant"]), ("b", ["ant", "dog"])):
        image(root / "images" / f"{stem}.png")
        if fmt == "voc":
            objects = "".join(
                f"<object><name>{name}</name><bndbox><xmin>1</xmin><ymin>2</ymin>"
                "<xmax>20</xmax><ymax>30</ymax></bndbox></object>" for name in categories
            )
            (labels / f"{stem}.xml").write_text(
                "<annotation><size><width>60</width><height>40</height></size>" + objects + "</annotation>"
            )
        else:
            (labels / f"{stem}.json").write_text(json.dumps({
                "imagePath": f"{stem}.png", "imageWidth": 60, "imageHeight": 40,
                "shapes": [{"label": name, "points": [[1, 2], [20, 30]], "shape_type": "rectangle"}
                           for name in categories],
            }))
    from backend.vision_workbench.infrastructure.filesystem import DatasetRegistry

    registry = DatasetRegistry(tmp_path / "state")
    from backend.vision_workbench.dsetkit_adapter import DsetkitAdapter

    adapter = DsetkitAdapter(registry)
    summary = adapter.import_dataset(DatasetImportRequest(
        path=str(root), source_format=fmt, names=["dog", "ant", "zebra"],
    ))
    assert [(c.id, c.name, c.instances) for c in summary.classes] == [
        (0, "zebra", 1), (1, "ant", 2), (2, "dog", 1),
    ]
    record = registry.get(summary.id)
    saved = DatasetCollectionProfile.from_json(record.scan)
    assert saved.sources[0].requested_names is None
    assert adapter.refresh(record).classes == summary.classes


def test_refresh_preserves_explicit_false_scan_options(tmp_path):
    from backend.vision_workbench.models import DatasetScanOptions

    services, root = setup(tmp_path)
    (root / "labels" / "positive.txt").write_text("0 .5 .5 2 2")
    initial = services.datasets.import_dataset(DatasetImportRequest(
        path="mixed", check_annotations=False, check_images=False,
    ))
    assert not initial.annotations_checked and not initial.images_checked
    refreshed = services.datasets.refresh(initial.id, DatasetScanOptions())
    assert not refreshed.annotations_checked and not refreshed.images_checked
    assert refreshed.snapshot_id == initial.snapshot_id
    checked = services.datasets.refresh(initial.id, DatasetScanOptions(check_annotations=True))
    assert checked.annotations_checked and not checked.images_checked
    assert checked.image_count == initial.image_count - 1


def test_empty_native_partition_keeps_layout_without_reviving_invalid_members(tmp_path):
    from dsetkit import DatasetCollectionProfile

    from backend.vision_workbench.dsetkit_adapter import DsetkitAdapter
    from backend.vision_workbench.infrastructure.filesystem import DatasetRegistry

    root = tmp_path / "native"
    for split in ("train", "val"):
        image(root / split / "images" / "same.png")
        labels = root / split / "labels"
        labels.mkdir()
        (labels / "same.txt").write_text("invalid" if split == "train" else "")
    registry = DatasetRegistry(tmp_path / "state")
    summary = DsetkitAdapter(registry).import_dataset(DatasetImportRequest(path=str(root)))
    assert summary.is_native_split
    assert summary.split_counts == {"train": 0, "val": 1, "test": 0}
    assert summary.total_image_count == 2 and summary.image_count == summary.invalid_image_count == 1
    snapshot = registry.snapshot(summary.id, summary.snapshot_id)
    restored = DatasetCollectionProfile.from_json(snapshot.scan)
    assert restored.partition_stats["train"].images == 0
    assert snapshot_paths(registry, snapshot, "train") == []
    assert snapshot_paths(registry, snapshot, "all") == [root / "val" / "images" / "same.png"]
    assert len(restored.sources[0].raw_samples) == 1 and len(restored.sources[0]) == 0


def test_native_image_check_after_restart_keeps_partitions_and_cached_annotations(tmp_path, monkeypatch):
    import dsetkit.dataset
    from dsetkit import DatasetCollectionProfile

    root = tmp_path / "native"
    for split in ("train", "val", "test"):
        image(root / split / "images" / "same.png")
        labels = root / split / "labels"
        labels.mkdir()
        (labels / "same.txt").write_text("invalid" if split == "train" else "0 .5 .5 .5 .5")
    settings = Settings(_env_file=None, home=tmp_path / "state", data_root=tmp_path)
    services = build_services(settings)
    summary = services.datasets.import_dataset(DatasetImportRequest(path=str(root), names=["object"]))
    before = services.datasets.registry.get(summary.id)
    (root / "val" / "images" / "same.png").write_bytes(b"broken")
    # A check must keep the original label facts even when source labels have changed.
    (root / "test" / "labels" / "same.txt").write_text("")
    restarted = build_services(settings)

    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected repeated source discovery or annotation parse")

    monkeypatch.setattr(dsetkit.dataset, "load", forbidden)
    monkeypatch.setattr(dsetkit.dataset.Dataset, "build", forbidden)
    checked = restarted.datasets.check_images(summary.id)
    assert checked.images_checked and checked.is_native_split
    assert checked.split_counts == {"train": 0, "val": 0, "test": 1}
    assert checked.image_count == checked.instance_count == 1
    assert checked.invalid_image_count == 2
    assert checked.snapshot_id != before.snapshot_id
    registry = restarted.datasets.registry
    old = registry.snapshot(summary.id, before.snapshot_id)
    assert old.scan == before.scan and old.counts["val"] == 1
    assert not DatasetCollectionProfile.from_json(old.scan).images_checked
    assert registry.get(summary.id).scan != before.scan
