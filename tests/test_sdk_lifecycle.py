from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.vision_workbench import main
from backend.vision_workbench.toolkit import Settings, build_services


@pytest.mark.parametrize("module", ["vision_workbench.toolkit", "vision_workbench.main"])
def test_import_does_not_create_workspace_or_connect_database(tmp_path: Path, module: str) -> None:
    home = tmp_path / "absent"
    code = f"""
import sys
from unittest.mock import patch
with patch("pathlib.Path.mkdir", side_effect=AssertionError("mkdir during import")), \\
     patch("sqlite3.connect", side_effect=AssertionError("database during import")):
    __import__({module!r})
if {module!r}.endswith("toolkit"):
    assert "fastapi" not in sys.modules
    assert "vision_workbench.main" not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "VISION_WORKBENCH_HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert not home.exists()


def test_explicit_create_context_and_stop_on_error(tmp_path: Path) -> None:
    services = build_services(Settings(_env_file=None, home=tmp_path / "state"))
    assert (services.settings.home / "workbench.sqlite3").is_file()
    scheduler = services.training.scheduler
    assert scheduler._thread is None
    with pytest.raises(RuntimeError, match="caller"):
        with services as entered:
            assert entered is services
            assert scheduler._thread.is_alive()
            services.start()  # Idempotent start must not replace the thread.
            raise RuntimeError("caller")
    assert not scheduler._thread.is_alive()
    services.stop()


def test_http_lifespan_starts_and_stops_explicit_container(tmp_path: Path, monkeypatch) -> None:
    services = build_services(Settings(_env_file=None, home=tmp_path / "http"))
    monkeypatch.setattr(main.app.state, "services", services)
    monkeypatch.setattr(main.app, "dependency_overrides", {})
    with TestClient(main.app) as client:
        assert services.training.scheduler._thread.is_alive()
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/overview").status_code == 200
    assert not services.training.scheduler._thread.is_alive()


def test_snapshot_fingerprint_includes_scan_and_native_class_identity(tmp_path: Path) -> None:
    from test_api_v2 import make_dataset

    from backend.vision_workbench.physical_snapshots import inventory, prepare_snapshot

    services = build_services(Settings(_env_file=None, home=tmp_path / "state", data_root=tmp_path))
    root = make_dataset(tmp_path, "source")
    from backend.vision_workbench.models import DatasetImportRequest

    summary = services.datasets.import_dataset(DatasetImportRequest(path=str(root), names=["object"]))
    registry = services.datasets.registry
    record = registry.get(summary.id)
    native, members, hashes = inventory(record)
    identity = {
        "members": {key: [str(path) for path in values] for key, values in members.items()},
        "hashes": hashes,
        "native": native,
        "classes": record.names,
        "class_ids": record.class_ids,
        "scan": record.scan,
        "format": record.source_format,
    }
    expected = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    snapshot, directory = prepare_snapshot(record, registry)
    assert snapshot.fingerprint == expected
    assert snapshot.id == record.snapshot_id
    assert directory is None
