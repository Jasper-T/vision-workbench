from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import yaml
from fastapi.testclient import TestClient

from backend.vision_workbench.api.dependencies import get_services
from backend.vision_workbench.bootstrap import build_services
from backend.vision_workbench.config import Settings
from backend.vision_workbench.infrastructure.resources import DetectedGpu
from backend.vision_workbench.main import app
from backend.vision_workbench.scheduler import TaskScheduler


def make_dataset(root: Path, name: str, classes: int = 1, count: int = 10) -> Path:
    dataset = root / name
    images = dataset / "images"
    labels = dataset / "labels"
    images.mkdir(parents=True)
    labels.mkdir()
    image = np.full((32, 48, 3), 180, dtype=np.uint8)
    for index in range(count):
        assert cv2.imwrite(str(images / f"{index:04d}.jpg"), image)
        class_id = index % classes
        (labels / f"{index:04d}.txt").write_text(
            f"{class_id} 0.5 0.5 0.5 0.5\n",
            encoding="utf-8",
        )
    return dataset


def configured_client(tmp_path: Path) -> tuple[TestClient, object, Path]:
    data_root = tmp_path / "source"
    data_root.mkdir()
    settings = Settings(
        _env_file=None,
        home=tmp_path / "workspace",
        data_root=data_root,
        model_root=tmp_path / "models",
        inference_root=tmp_path / "inference",
    )
    services = build_services(settings)
    app.dependency_overrides[get_services] = lambda: services
    return TestClient(app), services, data_root


def create_combination_revision(client: TestClient, sources: list[dict], name: str = "logical") -> tuple[dict, dict]:
    combination_response = client.post(
        "/api/v2/dataset-combinations",
        json={"name": name, "display_name": f"{name} display"},
    )
    assert combination_response.status_code == 200, combination_response.text
    combination = combination_response.json()
    revision_response = client.post(
        f"/api/v2/dataset-combinations/{combination['id']}/revisions",
        json={"sources": sources, "description": "test revision"},
    )
    assert revision_response.status_code == 200, revision_response.text
    return combination, revision_response.json()


def test_v2_detects_and_registers_unannotated_image_directory(tmp_path: Path) -> None:
    client, _, data_root = configured_client(tmp_path)
    try:
        raw = data_root / "raw"
        images = raw / "images"
        images.mkdir(parents=True)
        image = np.full((32, 48, 3), 180, dtype=np.uint8)
        assert cv2.imwrite(str(images / "raw.jpg"), image)

        listing = client.get("/api/v2/filesystem/directories").json()
        raw_entry = next(item for item in listing["entries"] if item["name"] == "raw")
        assert raw_entry["is_dataset"] is True
        assert client.get("/api/v2/filesystem/directories", params={"path": "raw"}).json()["current_is_dataset"] is True

        imported = client.post("/api/v2/datasets", json={"path": "raw"})
        assert imported.status_code == 200, imported.text
        assert imported.json()["annotation_status"] == "unannotated"
        assert imported.json()["sample_composition"] is None
    finally:
        app.dependency_overrides.clear()


def test_v2_split_history_and_task_local_data_yaml(tmp_path: Path) -> None:
    client, runtime, data_root = configured_client(tmp_path)
    try:
        make_dataset(data_root, "people")
        make_dataset(data_root, "vehicles")
        datasets = []
        splits = []
        for name in ("people", "vehicles"):
            registered = client.post(
                "/api/v2/datasets",
                json={"path": name, "names": ["object"]},
            )
            assert registered.status_code == 200, registered.text
            datasets.append(registered.json())
            split = client.post(
                f"/api/v2/datasets/{registered.json()['id']}/splits",
                json={
                    "name": f"{name}-80-20",
                    "rates": {"train": 0.8, "val": 0.2, "test": 0},
                    "seed": 42,
                },
            )
            assert split.status_code == 200, split.text
            splits.append(split.json())
            split_dir = runtime.settings.home / "datasets" / registered.json()["id"] / "splits" / split.json()["id"]
            assert not (split_dir / "data.yaml").exists()
            assert all(Path(value).is_absolute() for value in (split_dir / "train.txt").read_text().splitlines())

        sources = [
            {
                "dataset_id": dataset["id"],
                "split_id": split["id"],
                "include": ["train", "val"],
            }
            for dataset, split in zip(datasets, splits)
        ]
        combination, revision = create_combination_revision(client, sources, "combined")
        revision_dir = runtime.settings.home / "combinations" / combination["id"] / "revisions" / revision["id"]
        assert (revision_dir / "revision.json").is_file()
        assert (revision_dir / "members" / "train.txt").is_file()
        assert (revision_dir / "adapters" / "ultralytics" / "data.yaml").is_file()
        assert revision["counts"] == {"train": 16, "val": 4, "test": 0}
        protected = client.delete(f"/api/v2/datasets/{datasets[0]['id']}")
        assert protected.status_code == 409

        members = client.get(
            f"/api/v2/dataset-combinations/{combination['id']}/revisions/{revision['id']}/members/train"
        )
        assert members.status_code == 200
        assert len(members.text.splitlines()) == 16
        adapter_yaml = client.get(
            f"/api/v2/dataset-combinations/{combination['id']}/revisions/{revision['id']}/data.yaml"
        )
        assert adapter_yaml.status_code == 200
        assert yaml.safe_load(adapter_yaml.text)["names"] == {0: "object"}

        created = client.post(
            "/api/v2/training/tasks",
            json={
                "name": "combined baseline",
                "model_id": "yolo11n",
                "combination_revision_id": revision["id"],
                "parameters": {"epochs": 10, "mosaic": 1.0},
                "resource_request": {"allocation": "auto", "gpu_count": 1},
            },
        )
        assert created.status_code == 200, created.text
        task = created.json()
        task_dir = runtime.settings.home / "tasks" / "train" / task["folder_name"]
        assert task["status"] == "queued"
        assert task["combination_id"] == combination["id"]
        assert task["combination_revision_id"] == revision["id"]
        assert (task_dir / "task.json").is_file()
        assert (task_dir / "input" / "combination-revision.json").is_file()
        config = yaml.safe_load((task_dir / "input" / "data.yaml").read_text())
        assert Path(config["train"]).parent == task_dir / "input"
        assert len((task_dir / "input" / "train.txt").read_text().splitlines()) == 16
        assert len((task_dir / "input" / "val.txt").read_text().splitlines()) == 4
    finally:
        app.dependency_overrides.clear()


def test_v2_rejects_same_class_names_in_different_id_order(tmp_path: Path) -> None:
    client, _, data_root = configured_client(tmp_path)
    try:
        make_dataset(data_root, "one", classes=2)
        make_dataset(data_root, "two", classes=2)
        sources = []
        for name, names in (("one", ["a", "b"]), ("two", ["b", "a"])):
            dataset = client.post("/api/v2/datasets", json={"path": name, "names": names}).json()
            split = client.post(
                f"/api/v2/datasets/{dataset['id']}/splits",
                json={"rates": {"train": 0.8, "val": 0.2, "test": 0}, "seed": 1},
            ).json()
            sources.append({"dataset_id": dataset["id"], "split_id": split["id"], "include": ["train", "val"]})
        combination = client.post(
            "/api/v2/dataset-combinations",
            json={"name": "invalid"},
        ).json()
        response = client.post(
            f"/api/v2/dataset-combinations/{combination['id']}/revisions",
            json={"sources": sources},
        )
        assert response.status_code == 422
        assert "类别 ID、名称或顺序不一致" in response.json()["detail"]
        assert client.get(f"/api/v2/dataset-combinations/{combination['id']}/revisions").json() == []
    finally:
        app.dependency_overrides.clear()


def test_v2_handshake_reports_new_domain_capabilities(tmp_path: Path) -> None:
    client, _, _ = configured_client(tmp_path)
    try:
        response = client.get("/api/v2/handshake")
        assert response.status_code == 200
        assert response.json()["api_version"] == "v2"
        assert "dataset.discovery" in response.json()["capabilities"]
        assert "dataset.profile" in response.json()["capabilities"]
        assert "dataset.logical-combinations" in response.json()["capabilities"]
        assert "training.combination-snapshot" in response.json()["capabilities"]
    finally:
        app.dependency_overrides.clear()


class FakeProbe:
    def cpu_cores(self) -> int:
        return 16

    def gpus(self) -> list[DetectedGpu]:
        return [
            DetectedGpu(id=0, name="GPU 0", total_memory_mb=24000, free_memory_mb=12000),
            DetectedGpu(id=1, name="GPU 1", total_memory_mb=24000, free_memory_mb=22000),
        ]


class FakeRunner:
    def __init__(self) -> None:
        self.started: list[tuple[str, list[int]]] = []
        self.callbacks = {}

    def start(self, task, gpu_ids, on_exit) -> int:
        self.started.append((task.id, gpu_ids))
        self.callbacks[task.id] = on_exit
        return 4321

    def cancel(self, task_id: str) -> bool:
        callback = self.callbacks.get(task_id)
        if callback:
            callback(task_id, -15, None)
            return True
        return False


def test_scheduler_assigns_best_free_gpu_and_persists_completion(tmp_path: Path) -> None:
    client, runtime, data_root = configured_client(tmp_path)
    try:
        make_dataset(data_root, "people")
        dataset = client.post("/api/v2/datasets", json={"path": "people", "names": ["object"]}).json()
        split = client.post(
            f"/api/v2/datasets/{dataset['id']}/splits",
            json={"rates": {"train": 0.8, "val": 0.2, "test": 0}, "seed": 42},
        ).json()
        _, revision = create_combination_revision(
            client,
            [{"dataset_id": dataset["id"], "split_id": split["id"], "include": ["train", "val"]}],
            "scheduled-data",
        )
        created = client.post(
            "/api/v2/training/tasks",
            json={
                "name": "scheduled",
                "model_id": "model.pt",
                "combination_revision_id": revision["id"],
                "resource_request": {"allocation": "auto", "gpu_count": 1},
            },
        ).json()
        runner = FakeRunner()
        scheduler = TaskScheduler(runtime.settings, runtime.training.tasks, runner, FakeProbe())
        scheduler.tick()

        running = runtime.training.tasks.get(created["id"])
        assert running.status == "running"
        assert running.resource_assignment is not None
        assert running.resource_assignment.gpu_ids == [1]
        runner.callbacks[running.id](running.id, 0, None)
        assert runtime.training.tasks.get(running.id).status == "completed"
        assert scheduler.snapshot().gpus[1].status == "available"
    finally:
        app.dependency_overrides.clear()


def test_training_results_and_model_version_reference_task_weight(tmp_path: Path) -> None:
    client, runtime, data_root = configured_client(tmp_path)
    try:
        make_dataset(data_root, "people")
        dataset = client.post("/api/v2/datasets", json={"path": "people", "names": ["object"]}).json()
        split = client.post(
            f"/api/v2/datasets/{dataset['id']}/splits",
            json={"rates": {"train": 0.8, "val": 0.2, "test": 0}, "seed": 42},
        ).json()
        _, revision = create_combination_revision(
            client,
            [{"dataset_id": dataset["id"], "split_id": split["id"], "include": ["train", "val"]}],
            "publishable-data",
        )
        created = client.post(
            "/api/v2/training/tasks",
            json={
                "name": "publishable",
                "model_id": "base.pt",
                "combination_revision_id": revision["id"],
                "resource_request": {"allocation": "auto", "gpu_count": 1},
            },
        ).json()
        task = runtime.training.tasks.get(created["id"])
        task.status = "completed"
        runtime.training.tasks.save(task)
        task_dir = runtime.training.tasks.task_dir(task)
        (task_dir / "args.yaml").write_text("epochs: 10\nmosaic: 1.0\n", encoding="utf-8")
        (task_dir / "results.csv").write_text("epoch, metrics/mAP50\n1,0.75\n2,0.8\n", encoding="utf-8")
        (task_dir / "weights").mkdir()
        (task_dir / "weights" / "best.pt").write_bytes(b"test-weight")

        args = client.get(f"/api/v2/training/tasks/{task.id}/args")
        assert args.status_code == 200
        assert args.json()["epochs"] == 10
        metrics = client.get(f"/api/v2/training/tasks/{task.id}/metrics")
        assert metrics.json()["series"]["metrics/mAP50"] == [0.75, 0.8]
        artifacts = client.get(f"/api/v2/training/tasks/{task.id}/artifacts").json()
        assert any(item["path"] == "weights/best.pt" for item in artifacts)

        model = client.post("/api/v2/models", json={"name": "dd", "display_name": "DD Model"}).json()
        version = client.post(
            f"/api/v2/models/{model['id']}/versions",
            json={"version": "v1.0.0", "source_task_id": task.id, "weight_kind": "best"},
        )
        assert version.status_code == 200, version.text
        assert Path(version.json()["weight_path"]) == task_dir / "weights" / "best.pt"
        assert version.json()["dataset_ids"] == [dataset["id"]]
    finally:
        app.dependency_overrides.clear()
