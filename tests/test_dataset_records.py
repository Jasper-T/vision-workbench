from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.vision_workbench.api.dependencies import get_services
from backend.vision_workbench.bootstrap import build_services
from backend.vision_workbench.config import Settings
from backend.vision_workbench.domain.datasets.models import DatasetConflictError
from backend.vision_workbench.dsetkit_adapter import DsetkitAdapter
from backend.vision_workbench.main import app
from backend.vision_workbench.models import DatasetImportRequest

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
ATTRIBUTES = [
    {"name": "地点", "type": "text", "value": "上海"},
    {"name": "评分", "type": "number", "value": 4.5},
    {"name": "复核", "type": "boolean", "value": True},
    {"name": "日期", "type": "date", "value": "2026-10-20"},
]


@pytest.fixture
def workspace(tmp_path):
    source = tmp_path / "source" / "sample"
    (source / "images").mkdir(parents=True)
    (source / "labels").mkdir()
    (source / "images" / "frame.png").write_bytes(PNG)
    (source / "labels" / "frame.txt").write_text("0 0.5 0.5 1 1\n")
    settings = Settings(_env_file=None, home=tmp_path / "state", data_root=source.parent)
    services = build_services(settings)
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_services] = lambda: services
    try:
        yield TestClient(app), services, source
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def register(client, **overrides):
    payload = {
        "path": "sample", "name": "道路车辆", "version": "v2.0", "names": ["car"],
        "task_type": "detection", "tags": ["夜间", "夜间", " 雨天 "], "description": "道路场景",
        "review_status": "in_review", "usage_status": "available", "custom_attributes": ATTRIBUTES,
    }
    return client.post("/api/v2/datasets", json={**payload, **overrides})


def test_record_metadata_statistics_and_restart(workspace):
    client, services, source = workspace
    response = register(client)
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["id"].startswith("ds_")
    assert record["version"] == "v2.0"
    assert record["tags"] == ["夜间", "雨天"]
    assert record["custom_attributes"] == ATTRIBUTES
    assert record["image_count"] == record["instance_count"] == 1
    assert record["root"] == str(source)
    assert record["created_at"] and record["updated_at"] and record["last_scanned_at"]
    reopened = build_services(services.settings).datasets.get(record["id"])
    assert reopened.custom_attributes[2].value is True
    assert reopened.version == "v2.0"
    assert reopened.image_count == 1


def test_duplicate_path_never_overwrites_record(workspace):
    client, _, _ = workspace
    first = register(client).json()
    duplicate = register(client, name="another", version="v3.0", path="sample/../sample")
    assert duplicate.status_code == 409
    assert client.get("/api/v2/datasets").json()[0]["id"] == first["id"]
    assert client.get(f"/api/v2/datasets/{first['id']}").json()["version"] == "v2.0"


def test_concurrent_registration_has_one_winner(workspace):
    _, services, source = workspace

    def create(_):
        try:
            return services.datasets.import_dataset(DatasetImportRequest(path=str(source))).id
        except DatasetConflictError:
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(create, range(3)))
    assert sum(result is not None for result in results) == 1
    assert len(services.datasets.list()) == 1


def test_metadata_edit_does_not_scan_or_touch_source(workspace, monkeypatch):
    client, services, source = workspace
    record = register(client).json()
    before = {str(path): path.read_bytes() for path in source.rglob("*") if path.is_file()}

    def unexpected_scan(*args):
        raise AssertionError("Editing metadata must not rescan statistics")

    monkeypatch.setattr(DsetkitAdapter, "_scan", unexpected_scan)
    response = client.put(f"/api/v2/datasets/{record['id']}", json={
        "name": "已审核数据", "version": "v2.1", "review_status": "approved", "usage_status": "archived",
        "annotation_status": "partially_annotated", "custom_attributes": ATTRIBUTES[:1],
    })
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["name"] == "已审核数据"
    assert updated["annotation_status"] == "partially_annotated"
    assert updated["custom_attributes"] == ATTRIBUTES[:1]
    assert updated["created_at"] == record["created_at"]
    assert updated["last_scanned_at"] == record["last_scanned_at"]
    assert updated["updated_at"] != record["updated_at"]
    assert before == {str(path): path.read_bytes() for path in source.rglob("*") if path.is_file()}
    assert build_services(services.settings).datasets.get(record["id"]).usage_status == "archived"


def test_missing_mount_remains_listed_editable_and_removable(workspace):
    client, _, source = workspace
    record = register(client).json()
    moved = source.with_name("unmounted")
    source.rename(moved)
    listed = client.get("/api/v2/datasets").json()
    assert len(listed) == 1 and listed[0]["id"] == record["id"]
    assert listed[0]["path_status"] == "missing"
    assert listed[0]["image_count"] == 1
    assert listed[0]["preview"] is None
    assert client.put(f"/api/v2/datasets/{record['id']}", json={"name": "挂载待恢复"}).status_code == 200
    assert client.post(f"/api/v2/datasets/{record['id']}/refresh").status_code == 422
    moved.rename(source)
    restored = client.post(f"/api/v2/datasets/{record['id']}/refresh").json()
    assert restored["path_status"] == "accessible"
    assert client.delete(f"/api/v2/datasets/{record['id']}").json() == {"removed": True}
    assert (source / "images" / "frame.png").read_bytes() == PNG
    assert client.get("/api/v2/datasets").json() == []


def test_explicit_refresh_updates_snapshot(workspace):
    client, _, source = workspace
    record = register(client).json()
    (source / "images" / "second.png").write_bytes(PNG)
    (source / "labels" / "second.txt").write_text("0 0.5 0.5 1 1\n")
    cached = client.get(f"/api/v2/datasets/{record['id']}").json()
    assert cached["image_count"] == 1
    refreshed = client.post(f"/api/v2/datasets/{record['id']}/refresh").json()
    assert refreshed["image_count"] == 2
    assert refreshed["last_scanned_at"] != record["last_scanned_at"]


def test_permission_error_keeps_metadata_visible(workspace, monkeypatch):
    client, _, source = workspace
    record = register(client).json()
    original = Path.stat

    def deny(path, *args, **kwargs):
        if path == source:
            raise PermissionError(13, "permission denied", str(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", deny)
    response = client.get(f"/api/v2/datasets/{record['id']}")
    assert response.status_code == 200
    assert response.json()["path_status"] == "permission_denied"
    assert response.json()["image_count"] == 1


@pytest.mark.parametrize("attributes", [
    [{"name": "地点", "type": "text", "value": "a"}, {"name": " 地点 ", "type": "text", "value": "b"}],
    [{"name": "Version", "type": "text", "value": "x"}],
    [{"name": "图片数量", "type": "number", "value": 2}],
    [{"name": "数据集格式", "type": "text", "value": "x"}],
    [{"name": "样本构成", "type": "text", "value": "x"}],
    [{"name": " ", "type": "text", "value": "x"}],
    [{"name": "评分", "type": "number", "value": True}],
    [{"name": "复核", "type": "boolean", "value": "true"}],
    [{"name": "日期", "type": "date", "value": "2026-02-30"}],
    [{"name": "日期", "type": "date", "value": "20261020"}],
    [{"name": "地点", "type": "text", "value": 1}],
])
def test_invalid_custom_attributes_are_rejected(workspace, attributes):
    client, _, _ = workspace
    response = register(client, custom_attributes=attributes)
    assert response.status_code == 422, response.text
    assert client.get("/api/v2/datasets").json() == []


@pytest.mark.parametrize("overrides", [
    {"version": " "}, {"name": " "}, {"task_type": "segmentation"},
    {"annotation_status": "unannotated"}, {"review_status": "unknown"},
])
def test_invalid_fixed_attributes_are_rejected(workspace, overrides):
    client, _, _ = workspace
    assert register(client, **overrides).status_code == 422


def test_missing_ids_and_immutable_path_are_rejected(workspace):
    client, _, _ = workspace
    assert client.put("/api/v2/datasets/missing", json={"name": "x"}).status_code == 404
    assert client.post("/api/v2/datasets/missing/refresh").status_code == 404
    record = register(client).json()
    assert client.put(f"/api/v2/datasets/{record['id']}", json={"name": "x", "path": "other"}).status_code == 422


def test_failed_refresh_does_not_save_error_or_partial_statistics(workspace, monkeypatch):
    client, services, _ = workspace
    record = register(client).json()
    original = DsetkitAdapter._profile

    def fail(*args):
        raise ValueError("测试扫描失败")

    monkeypatch.setattr(DsetkitAdapter, "_profile", fail)
    before = services.datasets.registry.get(record["id"])
    failed = client.post(f"/api/v2/datasets/{record['id']}/refresh")
    assert failed.status_code == 422 and failed.json()["detail"] == "测试扫描失败"
    assert services.datasets.registry.get(record["id"]) == before
    reopened = build_services(services.settings).datasets.get(record["id"])
    assert reopened.path_status == "accessible"
    assert reopened.image_count == 1
    monkeypatch.setattr(DsetkitAdapter, "_profile", original)
    restored = client.post(f"/api/v2/datasets/{record['id']}/refresh").json()
    assert restored["path_status"] == "accessible"
    assert restored["path_message"] == ""


@pytest.mark.parametrize("action", ["refresh", "check-images"])
def test_snapshot_publish_failure_preserves_record_and_removes_unpublished_files(workspace, monkeypatch, action):
    client, services, source = workspace
    record = register(client).json()
    registry = services.datasets.registry
    before = registry.get(record["id"])
    snapshots = registry.snapshots(record["id"])
    files = {path for path in registry.datasets_dir.rglob("*") if path.is_file()}
    (source / "labels" / "frame.txt").write_text("")

    def fail(*args):
        raise OSError("快照发布失败")

    monkeypatch.setattr(registry, "publish_snapshot", fail)
    response = client.post(f"/api/v2/datasets/{record['id']}/{action}")
    assert response.status_code == 422 and response.json()["detail"] == "快照发布失败"
    assert registry.get(record["id"]) == before
    assert registry.snapshots(record["id"]) == snapshots
    assert {path for path in registry.datasets_dir.rglob("*") if path.is_file()} == files
    original = before.model_copy(deep=True)
    with pytest.raises(OSError, match="快照发布失败"):
        if action == "refresh":
            services.datasets.engine.refresh(original)
        else:
            services.datasets.engine.check_images(original)
    assert original == before


def test_import_normalizes_source_format(workspace):
    client, services, _ = workspace
    response = client.post("/api/v2/datasets", json={"path": "sample", "source_format": "YoLo"})
    assert response.status_code == 200
    record = services.datasets.registry.get(response.json()["id"])
    assert record.source_format == "yolo"
    from dsetkit import DatasetCollectionProfile

    assert all(part.source_format == "yolo" for part in DatasetCollectionProfile.from_json(record.scan).sources)


@pytest.mark.parametrize("action", ["refresh", "check_images"])
def test_snapshot_insert_failure_rolls_back_updated_record_and_cleans_files(workspace, action):
    client, services, source = workspace
    record = register(client).json()
    registry = services.datasets.registry
    before = registry.get(record["id"])
    snapshots = registry.snapshots(record["id"])
    files = {path for path in registry.datasets_dir.rglob("*") if path.is_file()}
    (source / "labels" / "frame.txt").write_text("")
    # Fail after the dataset UPDATE has executed inside the real transaction.
    with registry.store.connect() as db:
        db.execute("""CREATE TRIGGER reject_snapshot BEFORE INSERT ON physical_snapshots
                      BEGIN SELECT RAISE(FAIL, 'snapshot insert failed'); END""")
    try:
        with pytest.raises(DatasetConflictError):
            getattr(services.datasets.engine, action)(before)
        assert registry.get(record["id"]) == before
        assert registry.snapshots(record["id"]) == snapshots
        assert {path for path in registry.datasets_dir.rglob("*") if path.is_file()} == files
    finally:
        with registry.store.connect() as db:
            db.execute("DROP TRIGGER reject_snapshot")
    assert services.datasets.refresh(record["id"]).instance_count == 0


def test_fixed_field_conflict_is_rejected_on_edit_without_changing_record(workspace):
    client, _, _ = workspace
    record = register(client).json()
    response = client.put(f"/api/v2/datasets/{record['id']}", json={
        "name": "should not persist", "custom_attributes": [{"name": "版本", "type": "text", "value": "x"}],
    })
    assert response.status_code == 422
    unchanged = client.get(f"/api/v2/datasets/{record['id']}").json()
    assert unchanged["name"] == record["name"]
    assert unchanged["custom_attributes"] == record["custom_attributes"]
