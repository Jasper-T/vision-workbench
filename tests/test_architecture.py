from __future__ import annotations

import ast
from dataclasses import fields
from pathlib import Path

import pytest

from backend.vision_workbench.config import Settings
from backend.vision_workbench.domain.datasets.policies import classify_sample_composition
from backend.vision_workbench.domain.partitions import validate_partition_members
from backend.vision_workbench.toolkit import BackendServices, build_services

ROOT = Path(__file__).resolve().parents[1]

REMOVED_COMPATIBILITY_MODULES = (
    "runtime.py",
    "domain_models.py",
    "workspace.py",
    "state.py",
    "resources.py",
    "ml_runner.py",
    "application/services.py",
    "application/legacy.py",
)


def test_old_framework_compatibility_modules_are_removed() -> None:
    package = ROOT / "backend" / "vision_workbench"
    remaining = [module for module in REMOVED_COMPATIBILITY_MODULES if (package / module).exists()]
    assert remaining == []


def test_removed_or_private_dsetkit_apis_are_not_used_by_project_code() -> None:
    violations: list[str] = []
    for root in (ROOT / "backend", ROOT / "scripts"):
        for path in root.rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            for symbol in (
                "FORMAT_DIRS", "FORMAT_SUFFIXES", "Dataset.stats(", "_READERS", "export_scan(", "from_scan(",
            ):
                if symbol in source:
                    violations.append(f"{path.relative_to(ROOT)} uses {symbol}")
    assert violations == []


def test_backend_services_only_exposes_application_services() -> None:
    assert {field.name for field in fields(BackendServices)} == {
        "settings",
        "datasets",
        "logical_datasets",
        "training",
        "models",
        "filesystem",
        "resources",
        "jobs",
    }


def test_api_layer_does_not_import_runtime_or_infrastructure() -> None:
    violations: list[str] = []
    for path in (ROOT / "backend" / "vision_workbench" / "api").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if "runtime" in module or "infrastructure" in module:
                    violations.append(f"{path.name}:{node.lineno} imports {module}")
    assert violations == []


def test_application_layer_depends_on_ports_not_concrete_adapters() -> None:
    forbidden = {
        "dataset_combinations",
        "dataset_splits",
        "dsetkit_adapter",
        "ml_runner",
        "model_registry",
        "resources",
        "scheduler",
        "state",
        "training_results",
        "training_tasks",
        "workspace",
    }
    violations: list[str] = []
    for path in (ROOT / "backend" / "vision_workbench" / "application").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.level < 2:
                continue
            module_parts = set((node.module or "").split("."))
            matched = module_parts & forbidden
            if node.module == "logical_datasets":
                matched.add("logical_datasets")
            if matched:
                violations.append(f"{path.name}:{node.lineno} imports {', '.join(sorted(matched))}")
    assert violations == []


def test_toolkit_builds_services_without_importing_fastapi(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        home=tmp_path / "workspace",
        data_root=tmp_path / "data",
        model_root=tmp_path / "models",
        inference_root=tmp_path / "inference",
    )
    services = build_services(settings)
    assert isinstance(services, BackendServices)
    assert services.datasets is not None
    assert services.training is not None
    assert services.models is not None


def test_training_worker_uses_installed_package_module() -> None:
    runner = (ROOT / "backend" / "vision_workbench" / "infrastructure" / "ultralytics" / "runner.py").read_text(
        encoding="utf-8"
    )
    assert '"vision_workbench.ml_worker"' in runner
    assert '"backend.vision_workbench.ml_worker"' not in runner


@pytest.mark.parametrize(
    ("backgrounds", "instances", "expected"),
    [(0, 4, "positive_only"), (3, 0, "negative_only"), (1, 4, "mixed")],
)
def test_dataset_sample_composition_policy(backgrounds: int, instances: int, expected: str) -> None:
    assert (
        classify_sample_composition(
            image_count=3,
            background_count=backgrounds,
            instance_count=instances,
        )
        == expected
    )


def test_partition_policy_rejects_cross_split_leakage(tmp_path: Path) -> None:
    image = (tmp_path / "image.jpg").resolve()
    with pytest.raises(ValueError, match="train 和 val"):
        validate_partition_members({"train": [image], "val": [image], "test": []})
