from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.vision_workbench.api.dependencies import get_services
from backend.vision_workbench.bootstrap import build_services
from backend.vision_workbench.config import Settings
from backend.vision_workbench.main import app
from backend.vision_workbench.physical_snapshots import snapshot_paths


@pytest.fixture
def workspace(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    services = build_services(
        Settings(_env_file=None, home=tmp_path / "state", data_root=source, content_fingerprints=True)
    )
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_services] = lambda: services
    try:
        yield TestClient(app), services, source
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def images(root, count, label="0 0.5 0.5 0.5 0.5\n"):
    (root / "images").mkdir(parents=True)
    (root / "labels").mkdir()
    image = np.full((24, 32, 3), 150, dtype=np.uint8)
    for index in range(count):
        assert cv2.imwrite(str(root / "images" / f"{index:03d}.jpg"), image)
        (root / "labels" / f"{index:03d}.txt").write_text(label)


def register(client, path):
    response = client.post("/api/v2/datasets", json={"path": path, "names": ["object"]})
    assert response.status_code == 200, response.text
    return response.json()


def logical(client, datasets, **kwargs):
    response = client.post(
        "/api/v2/logical-datasets",
        json={
            "name": "logical",
            "sources": [{"dataset_id": d["id"], "snapshot_id": d["snapshot_id"]} for d in datasets],
            **kwargs,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def manifest(client, view, name="all"):
    response = client.get(
        f"/api/v2/logical-datasets/{view['dataset']['id']}/revisions/{view['revision']['id']}/members/{name}"
    )
    assert response.status_code == 200, response.text
    return response.text.splitlines()


def test_native_scan_counts_and_physical_manifests(workspace):
    client, services, root = workspace
    for name, count in (("train", 16), ("val", 3), ("test", 1)):
        images(root / "native" / name, count)
    record = register(client, "native")
    assert record["is_native_split"] is True
    assert record["image_count"] == record["instance_count"] == 20
    assert record["split_counts"] == {"train": 16, "val": 3, "test": 1}
    assert record["preview"]["boxes"][0]["category"] == "object"
    snapshots = client.get(f"/api/v2/datasets/{record['id']}/snapshots").json()
    assert len(snapshots) == 1
    assert "content_hashes" not in snapshots[0]
    directory = services.settings.home / "physical-datasets" / record["id"] / "snapshots" / record["snapshot_id"]
    for name, expected in (("all", 20), ("train", 16), ("val", 3), ("test", 1)):
        values = (directory / f"{name}.txt").read_text().splitlines()
        assert len(values) == expected
        assert all(Path(value).is_absolute() for value in values)
    assert not list((root / "native").rglob("all.txt"))


def test_images_split_layout_and_equal_filenames_keep_correct_annotations(workspace):
    client, _, root = workspace
    dataset = root / "nested"
    image = np.full((24, 32, 3), 180, dtype=np.uint8)
    for name in ("train", "val", "test"):
        (dataset / "images" / name).mkdir(parents=True)
        (dataset / "labels" / name).mkdir(parents=True)
        cv2.imwrite(str(dataset / "images" / name / "same.jpg"), image)
        (dataset / "labels" / name / "same.txt").write_text("0 0.5 0.5 0.5 0.5\n" if name == "train" else "")
    record = register(client, "nested")
    assert record["is_native_split"] is True
    assert record["split_counts"] == {"train": 1, "val": 1, "test": 1}
    assert record["instance_count"] == 1
    assert record["background_count"] == 2


def test_direct_native_split_images_are_rejected(workspace):
    client, _, root = workspace
    for name in ("train", "val"):
        directory = root / "direct" / name
        directory.mkdir(parents=True)
        cv2.imwrite(str(directory / "frame.jpg"), np.full((24, 32, 3), 100, dtype=np.uint8))
        (directory / "frame.txt").write_text("0 0.5 0.5 0.5 0.5\n")
    response = client.post("/api/v2/datasets", json={"path": "direct", "names": ["object"]})
    assert response.status_code == 422
    assert "未发现支持的数据集结构" in response.json()["detail"]


def test_invalid_native_directory_is_ignored_beside_flat_layout(workspace):
    client, _, root = workspace
    images(root / "partial", 20)
    (root / "partial" / "test").mkdir()
    record = register(client, "partial")
    assert record["is_native_split"] is False
    assert record["split_counts"] == {"train": 0, "val": 0, "test": 0}
    assert record["image_count"] == 20
    assert logical(client, [record])["revision"]["counts"] == {"train": 16, "val": 3, "test": 1}


def test_unrecognized_files_do_not_affect_scan_snapshot_or_processing(workspace):
    from threading import Event

    client, services, root = workspace
    dataset = root / "strict"
    images(dataset / "train", 2)
    record = register(client, "strict")
    ignored = [dataset / "loose.jpg", dataset / "loose.txt", dataset / "train" / "loose.jpg",
               dataset / "train" / "loose.txt", dataset / "val" / "loose.jpg",
               dataset / "val" / "loose.txt", dataset / "backup" / "images" / "loose.jpg",
               dataset / "train" / "images" / "nested" / "loose.jpg",
               dataset / "train" / "labels" / "nested" / "loose.txt",
               dataset / "train" / "labels" / "notes.md"]
    for path in ignored:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("ignored")
    refreshed = client.post(f"/api/v2/datasets/{record['id']}/refresh").json()
    assert refreshed["snapshot_id"] == record["snapshot_id"]
    assert refreshed["image_count"] == refreshed["instance_count"] == 2
    assert refreshed["split_counts"] == {"train": 2, "val": 0, "test": 0}
    adapter = services.datasets.engine
    output = services.settings.home / "converted"
    adapter.execute(adapter.require_record(record["id"]), "convert", str(output), {"target_format": "voc"},
                    lambda *args: None, Event())
    assert not list(output.rglob("*.jpg"))
    assert len(list(output.rglob("*.xml"))) == 2
    assert not list(output.rglob("loose*"))


def test_flat_scan_has_no_random_physical_partition(workspace):
    client, services, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    assert record["is_native_split"] is False
    snapshot = services.datasets.registry.snapshot(record["id"], record["snapshot_id"])
    assert len(snapshot_paths(services.datasets.registry, snapshot, "all")) == 20
    assert all(snapshot_paths(services.datasets.registry, snapshot, name) == [] for name in ("train", "val", "test"))


def test_unchanged_scan_reuses_snapshot_but_annotation_changes_make_new_one(workspace):
    client, services, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    endpoint = f"/api/v2/datasets/{record['id']}/refresh"
    assert client.post(endpoint).json()["snapshot_id"] == record["snapshot_id"]
    old = services.datasets.registry.snapshot(record["id"], record["snapshot_id"])
    before = snapshot_paths(services.datasets.registry, old, "all")
    (root / "flat" / "labels" / "000.txt").write_text("")
    refreshed = client.post(endpoint).json()
    assert refreshed["snapshot_id"] != record["snapshot_id"]
    assert refreshed["instance_count"] == 19
    assert snapshot_paths(services.datasets.registry, old, "all") == before
    assert len(client.get(f"/api/v2/datasets/{record['id']}/snapshots").json()) == 2


def test_default_logical_partition_is_deterministic_and_isolated(workspace):
    client, services, root = workspace
    images(root / "flat", 100)
    record = register(client, "flat")
    snapshot = services.datasets.registry.snapshot(record["id"], record["snapshot_id"])
    before = {
        name: snapshot_paths(services.datasets.registry, snapshot, name) for name in ("all", "train", "val", "test")
    }
    first = logical(client, [record])
    second = logical(client, [record])
    assert first["revision"]["counts"] == {"train": 80, "val": 15, "test": 5}
    assert first["revision"]["seed"] == 22
    assert first["revision"]["rates"] == {"train": 0.8, "val": 0.15, "test": 0.05}
    assert first["revision"]["snapshot_ids"] == [record["snapshot_id"]]
    for name in ("all", "train", "val", "test"):
        assert manifest(client, first, name) == manifest(client, second, name)
        assert snapshot_paths(services.datasets.registry, snapshot, name) == before[name]
    groups = [set(manifest(client, first, name)) for name in ("train", "val", "test")]
    assert not (groups[0] & groups[1] or groups[0] & groups[2] or groups[1] & groups[2])
    assert len(set.union(*groups)) == 100
    assert (services.settings.home / "workbench.sqlite3").exists()
    assert len(build_services(services.settings).logical_datasets.views()) == 2


def test_native_logical_versions_and_mixing_do_not_change_previous_manifests(workspace):
    client, _, root = workspace
    for dataset in ("a", "b"):
        for name, count in (("train", 8), ("val", 2)):
            images(root / dataset / name, count)
    a, b = register(client, "a"), register(client, "b")
    first = logical(client, [a], mode="native")
    original = manifest(client, first)
    assert first["revision"]["counts"] == {"train": 8, "val": 2, "test": 0}
    assert first["revision"]["seed"] is None
    response = client.post(
        f"/api/v2/logical-datasets/{first['dataset']['id']}/revisions",
        json={
            "mode": "random",
            "sources": [{"dataset_id": x["id"], "snapshot_id": x["snapshot_id"]} for x in (a, b)],
        },
    )
    assert response.status_code == 200, response.text
    newer = {"dataset": first["dataset"], "revision": response.json()}
    assert newer["revision"]["revision_number"] == 2
    assert newer["revision"]["counts"] == {"train": 16, "val": 3, "test": 1}
    assert len(manifest(client, newer)) == 20
    assert manifest(client, first) == original
    assert client.delete(f"/api/v2/datasets/{a['id']}").status_code == 409


def test_stale_sources_block_logical_creation_and_training(workspace):
    client, _, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    created = logical(client, [record])
    (root / "flat" / "labels" / "000.txt").write_text("")
    response = client.post(
        "/api/v2/logical-datasets",
        json={
            "name": "stale",
            "sources": [{"dataset_id": record["id"], "snapshot_id": record["snapshot_id"]}],
        },
    )
    assert response.status_code == 422
    assert "已变化" in response.json()["detail"]
    training = client.post(
        "/api/v2/training/tasks",
        json={
            "name": "stale",
            "logical_revision_ids": [created["revision"]["id"]],
            "model_id": "base",
        },
    )
    assert training.status_code == 422
    assert "已变化" in training.json()["detail"]
    assert len(client.get("/api/v2/logical-datasets").json()) == 1


def test_overlapping_sources_are_deduplicated_for_random_mixing(workspace):
    client, _, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    view = logical(client, [record, record])
    assert len(manifest(client, view)) == 20


def test_cross_split_symlink_is_rejected_before_registration(workspace):
    client, _, root = workspace
    for dataset in ("a", "b"):
        for name in ("train", "val"):
            images(root / dataset / name, 2)
    linked = root / "b" / "val" / "images" / "000.jpg"
    linked.unlink()
    linked.symlink_to(root / "a" / "train" / "images" / "000.jpg")
    register(client, "a")
    response = client.post("/api/v2/datasets", json={"path": "b", "names": ["object"]})
    assert response.status_code == 422
    assert "Symbolic links" in response.json()["detail"]
    assert len(client.get("/api/v2/datasets").json()) == 1
    assert client.get("/api/v2/logical-datasets").json() == []


def test_concurrent_refresh_never_publishes_dangling_snapshot(workspace):
    client, services, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    (root / "flat" / "labels" / "000.txt").write_text("")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: services.datasets.refresh(record["id"]), range(3)))
    assert len({item.snapshot_id for item in results}) == 1
    current = services.datasets.get(record["id"])
    assert services.datasets.registry.snapshot(current.id, current.snapshot_id)
    assert len(services.datasets.registry.snapshots(record["id"])) == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"seed": 1.5},
        {"rates": {"train": 0.8, "val": 0.3, "test": 0}},
        {"rates": {"train": 0, "val": 0.9, "test": 0.1}},
        {"sources": []},
        {"sources": [{"dataset_id": "missing", "snapshot_id": "missing"}]},
        {"mode": "native"},
    ],
)
def test_invalid_logical_creation_does_not_leave_record(workspace, payload):
    client, _, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    response = client.post(
        "/api/v2/logical-datasets",
        json={
            "name": "invalid",
            "sources": [{"dataset_id": record["id"], "snapshot_id": record["snapshot_id"]}],
            **payload,
        },
    )
    assert response.status_code == 422
    assert client.get("/api/v2/logical-datasets").json() == []


def test_training_start_rechecks_sources_after_task_was_queued(workspace, monkeypatch):
    from backend.vision_workbench.domain.training.models import TrainingTaskCreate
    from backend.vision_workbench.infrastructure.ultralytics.runner import UltralyticsProcessRunner

    client, services, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    view = logical(client, [record])
    task = services.training.tasks.create(
        TrainingTaskCreate(
            name="queued",
            logical_revision_ids=[view["revision"]["id"]],
            model_id="base.pt",
        )
    )
    (root / "flat" / "labels" / "000.txt").write_text("")

    def unexpected_process(*args, **kwargs):
        raise AssertionError("A stale snapshot must be rejected before spawning training")

    monkeypatch.setattr("subprocess.Popen", unexpected_process)
    runner = UltralyticsProcessRunner(services.settings, services.training.tasks)
    with pytest.raises(ValueError, match="已变化"):
        runner.start(task, [], lambda *args: None)


def test_delete_unreferenced_physical_cleans_manifests_only(workspace):
    client, services, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    response = client.post(f"/api/v2/datasets/{record['id']}/splits", json={})
    assert response.status_code == 200, response.text
    physical_dir = services.settings.home / "physical-datasets" / record["id"]
    split_dir = services.settings.home / "logical-splits" / record["id"]
    assert physical_dir.exists() and split_dir.exists()
    assert client.delete(f"/api/v2/datasets/{record['id']}").status_code == 200
    assert not physical_dir.exists() and not split_dir.exists()
    assert len(list((root / "flat" / "images").glob("*.jpg"))) == 20


def test_concurrent_logical_revisions_get_distinct_versions(workspace):
    from backend.vision_workbench.domain.logical_datasets.models import LogicalDatasetRevisionCreate

    client, services, root = workspace
    images(root / "flat", 20)
    record = register(client, "flat")
    view = logical(client, [record])
    request = LogicalDatasetRevisionCreate(
        mode="random",
        sources=[{"dataset_id": record["id"], "snapshot_id": record["snapshot_id"]}],
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        revisions = list(
            pool.map(lambda _: services.logical_datasets.create_revision(view["dataset"]["id"], request), range(2))
        )
    assert {revision.revision_number for revision in revisions} == {2, 3}
    assert len(services.logical_datasets.revisions(view["dataset"]["id"])) == 3


def test_native_conversion_preserves_partitions_with_equal_filenames(workspace):
    from threading import Event

    client, services, root = workspace
    for name in ("train", "val"):
        images(root / "native" / name, 1)
    record = register(client, "native")
    adapter = services.datasets.engine
    output = services.settings.home / "conversion"
    adapter.execute(
        record=adapter.require_record(record["id"]),
        operation="convert",
        output_dir=str(output),
        options={"target_format": "voc"},
        progress=lambda *args: None,
        cancelled=Event(),
    )
    assert not list(output.rglob("*.jpg"))
    assert (output / "train" / "xmls" / "000.xml").exists()
    assert (output / "val" / "xmls" / "000.xml").exists()
    assert len(list(output.rglob("*.xml"))) == 2


def test_canonical_logical_api_preserves_revision_payload_and_manifests(workspace):
    client, services, root = workspace
    images(root / "flat", 20)
    physical = register(client, "flat")
    view = logical(client, [physical])
    dataset_id, revision_id = view["dataset"]["id"], view["revision"]["id"]
    endpoint = f"/api/v2/logical-datasets/{dataset_id}"
    registry = services.datasets.registry
    with registry.store.connect() as db:
        original_payload = db.execute("SELECT payload FROM logical_revisions WHERE id=?", (revision_id,)).fetchone()[0]
    original_members = manifest(client, view)
    assert client.get(endpoint).json() == view["dataset"]
    response = client.put(endpoint, json={"display_name": "renamed"})
    assert response.status_code == 200, response.text
    assert response.json()["display_name"] == "renamed"
    assert response.json()["revision_ids"] == [revision_id]
    revision = client.get(f"{endpoint}/revisions/{revision_id}")
    assert revision.status_code == 200, revision.text
    assert revision.json() == view["revision"]
    assert revision.json()["combination_id"] == dataset_id
    reopened = build_services(services.settings)
    assert reopened.logical_datasets.get_revision(dataset_id, revision_id).model_dump(mode="json") == view["revision"]
    assert manifest(client, view) == original_members
    with registry.store.connect() as db:
        stored = db.execute("SELECT payload FROM logical_revisions WHERE id=?", (revision_id,)).fetchone()[0]
        assert stored == original_payload
    other = logical(client, [physical])
    assert client.get(f"/api/v2/logical-datasets/{other['dataset']['id']}/revisions/{revision_id}").status_code == 404
    assert client.delete(f"/api/v2/datasets/{physical['id']}").status_code == 409


def test_removed_combination_routes_are_not_exposed(workspace):
    client, _, _ = workspace
    old = "/api/v2/dataset-combinations"
    assert client.get(old).status_code == 404
    assert client.post(old, json={"name": "empty"}).status_code == 404
    assert client.get(f"{old}/missing/revisions").status_code == 404
    assert not any("dataset-combinations" in path for path in client.get("/openapi.json").json()["paths"])
