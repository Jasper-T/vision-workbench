from __future__ import annotations

import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def fake_docker(tmp_path: Path) -> tuple[dict[str, str], Path]:
    binary_dir = tmp_path / "bin"
    binary_dir.mkdir()
    log = tmp_path / "docker.log"
    docker = binary_dir / "docker"
    docker.write_text(
        '#!/usr/bin/env sh\nprintf \'%s\\n\' "$*" >> "$DOCKER_LOG"\n',
        encoding="utf-8",
    )
    docker.chmod(0o755)
    environment = os.environ.copy()
    environment["PATH"] = f"{binary_dir}{os.pathsep}{environment['PATH']}"
    environment["DOCKER_LOG"] = str(log)
    return environment, log


def run_deploy(name: str, environment: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / "deploy" / f"{name}.sh"), *args],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_frontend_deploy_does_not_require_or_start_backend(tmp_path: Path) -> None:
    environment, log = fake_docker(tmp_path)
    result = run_deploy("frontend", environment, "--env-file", str(tmp_path / "missing.env"))
    assert result.returncode == 0, result.stderr
    commands = log.read_text(encoding="utf-8")
    assert "up --build --detach --no-deps frontend" in commands
    assert "up --build --detach --no-deps backend" not in commands


def test_backend_deploy_rejects_missing_token(tmp_path: Path) -> None:
    environment, _ = fake_docker(tmp_path)
    result = run_deploy("backend", environment, "--env-file", str(tmp_path / "missing.env"))
    assert result.returncode != 0
    assert "VISION_WORKBENCH_API_TOKEN" in result.stderr


def test_backend_deploy_rejects_missing_dataset_directory(tmp_path: Path) -> None:
    environment, _ = fake_docker(tmp_path)
    environment["VISION_WORKBENCH_API_TOKEN"] = "test-secret"
    result = run_deploy("backend", environment, "--env-file", str(tmp_path / "missing.env"))
    assert result.returncode != 0
    assert "VISION_WORKBENCH_DATA_DIR" in result.stderr


def test_all_deploy_uses_explicit_environment_file(tmp_path: Path) -> None:
    environment, log = fake_docker(tmp_path)
    datasets = tmp_path / "datasets"
    datasets.mkdir()
    env_file = tmp_path / "deploy.env"
    env_file.write_text(
        f"VISION_WORKBENCH_API_TOKEN=test-secret\nVISION_WORKBENCH_DATA_DIR={datasets}\n",
        encoding="utf-8",
    )
    result = run_deploy("all", environment, "--env-file", str(env_file))
    assert result.returncode == 0, result.stderr
    commands = log.read_text(encoding="utf-8")
    assert f"--env-file {env_file}" in commands
    assert "up --build --detach backend frontend" in commands


def test_backend_container_uses_cuda_and_reserves_nvidia_gpus() -> None:
    dockerfile = (ROOT / "deploy" / "backend.Dockerfile").read_text(encoding="utf-8")
    assert "FROM nvidia/cuda:12.9.2-cudnn-devel-ubuntu24.04 AS runtime" in dockerfile
    assert "--extra ml" in dockerfile

    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    backend = compose["services"]["backend"]
    assert "args" not in backend["build"]
    devices = backend["deploy"]["resources"]["reservations"]["devices"]
    assert devices == [{"driver": "nvidia", "count": "all", "capabilities": ["gpu"]}]


def test_locked_torch_build_matches_cuda_129() -> None:
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    assert 'version = "2.8.0+cu129"' in lock
    assert "https://download.pytorch.org/whl/cu129" in lock
