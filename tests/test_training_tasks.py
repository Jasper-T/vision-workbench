from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from test_logical_datasets import images, logical, register

from backend.vision_workbench import main
from backend.vision_workbench.api.dependencies import get_services
from backend.vision_workbench.bootstrap import build_services
from backend.vision_workbench.config import Settings


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    services = build_services(Settings(_env_file=None, home=tmp_path / "state", data_root=root))
    previous = main.app.dependency_overrides.copy()
    main.app.dependency_overrides[get_services] = lambda: services
    try:
        yield TestClient(main.app), services, root
    finally:
        main.app.dependency_overrides.clear()
        main.app.dependency_overrides.update(previous)


def make_logical(client, root, name, **options):
    images(root / name, 20)
    physical = register(client, name)
    return physical, logical(client, [physical], name=f"logical {name}", **options)


def submit(client, views, **options):
    return client.post(
        "/api/v2/training/tasks",
        json={
            "name": "training",
            "logical_revision_ids": [view["revision"]["id"] for view in views],
            "model_id": "base.pt",
            "parameters": {"epochs": 2, "seed": 99},
            **options,
        },
    )


def input_file(client, task, name):
    response = client.get(f"/api/v2/training/tasks/{task['id']}/inputs/{name}")
    assert response.status_code == 200, response.text
    return response


def test_training_owns_merged_inputs_and_framework_config(workspace):
    client, services, root = workspace
    a, first = make_logical(client, root, "a")
    b, second = make_logical(client, root, "b")
    directories = [
        services.logical_datasets.service.workspace.logical_revision_dir(
            view["dataset"]["id"],
            view["revision"]["id"],
        )
        for view in (first, second)
    ]
    before = [{path.name: path.read_bytes() for path in directory.iterdir()} for directory in directories]
    response = submit(client, [first, second])
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["logical_revision_ids"] == [view["revision"]["id"] for view in (first, second)]
    assert task["dataset_ids"] == [a["id"], b["id"]]
    assert len(task["data_sources"]) == 2
    assert task["input_counts"] == {"all": 40, "train": 32, "val": 6, "test": 2}
    assert task["parameters"]["seed"] == 99
    assert first["revision"]["seed"] == second["revision"]["seed"] == 22
    groups = {}
    for name in ("all", "train", "val", "test"):
        groups[name] = input_file(client, task, f"{name}.txt").text.splitlines()
        assert len(groups[name]) == task["input_counts"][name]
        assert all(Path(path).is_absolute() for path in groups[name])
    assert not set(groups["train"]) & set(groups["val"])
    config = yaml.safe_load(input_file(client, task, "data.yaml").text)
    assert config["names"] == {0: "object"}
    assert "tasks/train" in config["train"]
    assert config["train"].endswith("/input/train.txt")
    provenance = input_file(client, task, "data-sources.json").json()
    assert provenance["datasets"][0]["revision"]["id"] == first["revision"]["id"]
    assert provenance["datasets"][1]["snapshot_ids"] == [b["snapshot_id"]]
    for directory, original in zip(directories, before):
        assert not (directory / "data.yaml").exists()
        assert original == {path.name: path.read_bytes() for path in directory.iterdir()}
    reopened = build_services(services.settings).training.get(task["id"])
    assert reopened.logical_revision_ids == task["logical_revision_ids"]


def test_same_split_duplicates_are_deduplicated(workspace):
    client, _, root = workspace
    physical, first = make_logical(client, root, "a")
    second = logical(client, [physical], name="same members")
    response = submit(client, [first, second])
    assert response.status_code == 200, response.text
    assert response.json()["input_counts"] == {"all": 20, "train": 16, "val": 3, "test": 1}
    assert len(response.json()["data_sources"]) == 2


def test_cross_split_overlap_is_rejected_without_task_files(workspace):
    client, services, root = workspace
    physical, first = make_logical(client, root, "a")
    second = logical(client, [physical], seed=23)
    response = submit(client, [first, second])
    assert response.status_code == 422
    assert "重复图片" in response.json()["detail"]
    assert services.training.list() == []
    assert list((services.settings.home / "tasks" / "train").iterdir()) == []
    assert list((services.settings.home / "temp").iterdir()) == []


def test_different_classes_are_rejected(workspace):
    client, _, root = workspace
    _, first = make_logical(client, root, "a")
    images(root / "b", 20)
    physical = client.post("/api/v2/datasets", json={"path": "b", "names": ["other"]}).json()
    second = logical(client, [physical])
    response = submit(client, [first, second])
    assert response.status_code == 422
    assert "类别 ID、名称或顺序不一致" in response.json()["detail"]


def test_selected_revision_does_not_follow_new_latest_version(workspace):
    client, services, root = workspace
    physical, first = make_logical(client, root, "a")
    task = submit(client, [first]).json()
    before = input_file(client, task, "train.txt").text
    newer = client.post(
        f"/api/v2/logical-datasets/{first['dataset']['id']}/revisions",
        json={
            "mode": "random",
            "seed": 77,
            "sources": [{"dataset_id": physical["id"], "snapshot_id": physical["snapshot_id"]}],
        },
    )
    assert newer.status_code == 200, newer.text
    assert newer.json()["id"] != first["revision"]["id"]
    assert input_file(client, task, "train.txt").text == before
    persisted = services.training.get(task["id"])
    services.training.tasks.verify_sources(persisted)
    assert persisted.logical_revision_ids == [first["revision"]["id"]]


def test_logical_yaml_endpoints_and_fields_are_removed(workspace):
    client, services, root = workspace
    _, view = make_logical(client, root, "a")
    assert "ultralytics_data_yaml" not in view["revision"]
    for prefix in ("logical-datasets", "dataset-combinations"):
        path = f"/api/v2/{prefix}/{view['dataset']['id']}/revisions/{view['revision']['id']}/data.yaml"
        assert client.get(path).status_code == 404
    assert not list((services.settings.home / "logical-datasets").rglob("*.yaml"))


@pytest.mark.parametrize(
    "options",
    [
        {"logical_revision_ids": []},
        {"logical_revision_ids": ["missing"]},
        {"logical_revision_ids": [" "]},
        {"parameters": {"data": "override.yaml"}},
        {"parameters": {"epochs": 0}},
        {"parameters": {"seed": 1.5}},
        {"parameters": {"batch": 0}},
        {"parameters": {"lr0": -1}},
        {"parameters": {"mosaic": 2}},
        {"combination_revision_id": "legacy"},
    ],
)
def test_invalid_training_request_is_rejected(workspace, options):
    client, services, root = workspace
    _, view = make_logical(client, root, "a")
    response = submit(client, [view], **options)
    assert response.status_code == 422, response.text
    assert services.training.list() == []


def test_duplicate_revision_selection_is_rejected(workspace):
    client, _, root = workspace
    _, view = make_logical(client, root, "a")
    assert submit(client, [view, view]).status_code == 422


def test_input_downloads_and_options_are_authenticated(workspace, monkeypatch):
    client, _, root = workspace
    _, view = make_logical(client, root, "a")
    task = submit(client, [view]).json()
    monkeypatch.setattr(main, "API_TOKEN", "secret")
    url = f"/api/v2/training/tasks/{task['id']}/inputs/data.yaml"
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer secret"}).status_code == 200
    assert client.get("/api/v2/training/tasks/options").status_code == 401


def test_model_options_and_model_provenance(workspace):
    client, services, root = workspace
    _, first = make_logical(client, root, "a")
    _, second = make_logical(client, root, "b")
    (services.settings.model_root / "base.pt").write_bytes(b"fixture")
    options = client.get("/api/v2/training/tasks/options")
    assert options.status_code == 200
    assert {"id": "base.pt", "name": "base.pt"} in options.json()["models"]
    task = submit(client, [first, second]).json()
    record = services.training.get(task["id"])
    record.status = "completed"
    services.training.tasks.save(record)
    directory = services.training.tasks.task_dir(record)
    (directory / "weights").mkdir()
    (directory / "weights" / "best.pt").write_bytes(b"weight")
    model = client.post("/api/v2/models", json={"name": "published"}).json()
    response = client.post(
        f"/api/v2/models/{model['id']}/versions",
        json={
            "version": "v1",
            "source_task_id": record.id,
        },
    )
    assert response.status_code == 200, response.text
    version = response.json()
    assert version["logical_revision_ids"] == task["logical_revision_ids"]
    assert version["snapshot_ids"] == [source["snapshot_ids"][0] for source in task["data_sources"]]
    assert any(
        option["id"] == version["id"] for option in client.get("/api/v2/training/tasks/options").json()["models"]
    )


def test_task_publish_failure_cleans_staged_files(workspace, monkeypatch):
    client, services, root = workspace
    _, view = make_logical(client, root, "a")
    original = Path.replace

    def fail(path, target):
        if Path(target).parent == services.settings.home / "tasks" / "train":
            raise OSError("test disk error")
        return original(path, target)

    monkeypatch.setattr(Path, "replace", fail)
    response = submit(client, [view])
    assert response.status_code == 422
    assert services.training.list() == []
    assert list((services.settings.home / "temp").iterdir()) == []


def test_training_input_metadata_is_valid_json(workspace):
    client, _, root = workspace
    _, view = make_logical(client, root, "a")
    task = submit(client, [view]).json()
    value = json.loads(input_file(client, task, "data-sources.json").content)
    assert value["counts"] == task["input_counts"]
    assert value["classes"] == task["classes"]


def test_scheduler_does_not_overwrite_cancellation_after_resource_probe(workspace):
    import threading

    from backend.vision_workbench.scheduler import TaskScheduler

    client, services, root = workspace
    _, view = make_logical(client, root, "a")
    record = submit(client, [view]).json()
    entered, release = threading.Event(), threading.Event()

    class Probe:
        def gpus(self):
            entered.set()
            assert release.wait(5)
            return []

    class Runner:
        def start(self, *args):
            raise AssertionError("Cancelled task must not launch")

    scheduler = TaskScheduler(services.settings, services.training.tasks, Runner(), Probe())
    thread = threading.Thread(target=scheduler.tick)
    thread.start()
    assert entered.wait(5)
    scheduler.cancel(record["id"])
    release.set()
    thread.join(5)
    assert not thread.is_alive()
    assert services.training.get(record["id"]).status == "cancelled"


def test_fast_training_exit_is_not_overwritten_by_running(workspace):
    from backend.vision_workbench.scheduler import TaskScheduler

    client, services, root = workspace
    _, view = make_logical(client, root, "a")
    record = submit(client, [view], resource_request={"gpu_count": 0}).json()

    class Runner:
        def start(self, task, gpu_ids, on_exit):
            on_exit(task.id, 0, None)
            return 123

    scheduler = TaskScheduler(services.settings, services.training.tasks, Runner())
    scheduler.tick()
    assert services.training.get(record["id"]).status == "completed"


def test_cancelling_during_start_terminates_process_when_ready(workspace):
    import threading

    from backend.vision_workbench.scheduler import TaskScheduler

    client, services, root = workspace
    _, view = make_logical(client, root, "a")
    record = submit(client, [view], resource_request={"gpu_count": 0}).json()
    entered, release = threading.Event(), threading.Event()

    class Runner:
        def __init__(self):
            self.callback = None
            self.ready = False

        def start(self, task, gpu_ids, on_exit):
            self.callback = on_exit
            entered.set()
            assert release.wait(5)
            self.ready = True
            return 123

        def cancel(self, task_id):
            if not self.ready:
                return False
            self.callback(task_id, -15, None)
            return True

    scheduler = TaskScheduler(services.settings, services.training.tasks, Runner())
    thread = threading.Thread(target=scheduler.tick)
    thread.start()
    assert entered.wait(5)
    assert scheduler.cancel(record["id"]).status == "cancelling"
    assert scheduler.cancel(record["id"]).status == "cancelling"
    release.set()
    thread.join(5)
    assert not thread.is_alive()
    assert services.training.get(record["id"]).status == "cancelled"
