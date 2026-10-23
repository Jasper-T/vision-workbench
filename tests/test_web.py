from __future__ import annotations

import base64
import io
import time
import zipfile

from fastapi.testclient import TestClient

from backend.vision_workbench import main
from backend.vision_workbench.api.dependencies import get_services
from backend.vision_workbench.bootstrap import build_services
from backend.vision_workbench.config import Settings

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def configure_web_workspace(tmp_path) -> tuple[TestClient, object]:
    dataset_root = tmp_path / "datasets"
    sample = dataset_root / "sample"
    (sample / "images").mkdir(parents=True)
    (sample / "labels").mkdir()
    (sample / "images" / "frame.png").write_bytes(PNG_1X1)
    (sample / "labels" / "frame.txt").write_text("0 0.5 0.5 1 1\n", encoding="utf-8")
    (dataset_root / "ordinary-folder").mkdir()

    services = build_services(
        Settings(
            _env_file=None,
            home=tmp_path / "state",
            data_root=dataset_root,
            model_root=tmp_path / "models",
            inference_root=tmp_path / "inference",
        )
    )
    main.app.dependency_overrides[get_services] = lambda: services
    return TestClient(main.app), sample


def test_web_lists_only_backend_directories(monkeypatch, tmp_path) -> None:
    client, _ = configure_web_workspace(tmp_path)

    response = client.get("/api/filesystem/directories")

    assert response.status_code == 200
    entries = {entry["name"]: entry for entry in response.json()["entries"]}
    assert entries["sample"]["is_dataset"] is True
    assert entries["ordinary-folder"]["is_dataset"] is False


def test_web_imports_selected_relative_backend_path(monkeypatch, tmp_path) -> None:
    client, sample = configure_web_workspace(tmp_path)

    response = client.post(
        "/api/datasets/import",
        json={"path": "sample", "names": ["object"]},
    )

    assert response.status_code == 200, response.text
    assert response.json()["root"] == str(sample.resolve())
    assert response.json()["image_count"] == 1


def test_web_rejects_paths_outside_configured_root(monkeypatch, tmp_path) -> None:
    client, _ = configure_web_workspace(tmp_path)

    listing = client.get("/api/filesystem/directories", params={"path": "../"})
    importing = client.post("/api/datasets/import", json={"path": "../", "names": []})

    assert listing.status_code == 403
    assert importing.status_code == 422


def test_web_has_no_upload_endpoint(monkeypatch, tmp_path) -> None:
    client, _ = configure_web_workspace(tmp_path)
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/datasets/upload" not in paths


def test_removed_offline_augmentation_operations_are_rejected(monkeypatch, tmp_path) -> None:
    client, _ = configure_web_workspace(tmp_path)
    for operation in ("flip", "rotate"):
        response = client.post(
            "/api/jobs",
            json={"dataset_id": "demo", "operation": operation, "options": {}},
        )
        assert response.status_code == 422


def test_web_job_uses_workspace_and_downloads_result(monkeypatch, tmp_path) -> None:
    client, _ = configure_web_workspace(tmp_path)
    dataset = client.post(
        "/api/datasets/import",
        json={"path": "sample", "names": ["object"]},
    ).json()

    created = client.post(
        "/api/jobs",
        json={"dataset_id": dataset["id"], "operation": "integrity", "options": {}},
    )
    assert created.status_code == 200, created.text
    job_id = created.json()["id"]

    deadline = time.monotonic() + 5
    job = created.json()
    while job["status"] not in {"completed", "failed"} and time.monotonic() < deadline:
        time.sleep(0.02)
        job = next(item for item in client.get("/api/jobs").json() if item["id"] == job_id)

    assert job["status"] == "completed", job
    assert str(tmp_path / "state" / "tasks" / "data") in job["output_dir"]
    download = client.get(f"/api/jobs/{job_id}/download")
    assert download.status_code == 200
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        assert "integrity-report.txt" in archive.namelist()


def test_converted_labels_can_only_be_saved_after_success_without_reconversion(monkeypatch, tmp_path):
    from threading import Event

    client, _ = configure_web_workspace(tmp_path)
    services = main.app.dependency_overrides[get_services]()
    dataset = client.post("/api/datasets/import", json={"path": "sample", "names": ["object"]}).json()
    started, release = Event(), Event()
    original = services.datasets.engine.execute
    calls = []

    def execute(*args, **kwargs):
        calls.append(kwargs["operation"])
        started.set()
        assert release.wait(timeout=5)
        return original(*args, **kwargs)

    monkeypatch.setattr(services.datasets.engine, "execute", execute)
    try:
        response = client.post("/api/jobs", json={
            "dataset_id": dataset["id"], "operation": "convert", "options": {"target_format": "VOC"},
        })
        assert response.status_code == 200 and started.wait(timeout=5)
        job_id = response.json()["id"]
        assert client.get(f"/api/jobs/{job_id}/download").status_code == 409
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = next(item for item in client.get("/api/jobs").json() if item["id"] == job_id)
        if job["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.02)
    assert job["status"] == "completed", job
    assert job["result"]["target_format"] == "voc"
    for _ in range(2):
        download = client.get(f"/api/jobs/{job_id}/download")
        assert download.status_code == 200
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            assert [name for name in archive.namelist() if not name.endswith("/")] == ["xmls/frame.xml"]
    assert calls == ["convert"]
