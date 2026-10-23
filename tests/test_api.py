import importlib.metadata

import pytest
from fastapi.testclient import TestClient

from backend.vision_workbench import main
from backend.vision_workbench.api.dependencies import get_services
from backend.vision_workbench.main import app
from backend.vision_workbench.toolkit import Settings, build_services

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_services(tmp_path, monkeypatch):
    services = build_services(Settings(_env_file=None, home=tmp_path / "state"))
    monkeypatch.setitem(app.dependency_overrides, get_services, lambda: services)
    yield
    services.stop()


def test_health_reports_dsetkit() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["dsetkit_version"] == importlib.metadata.version("dsetkit")
    assert response.json()["api_version"] == "v1"


def test_handshake_reports_protocol_capabilities() -> None:
    response = client.get("/api/handshake")
    assert response.status_code == 200
    body = response.json()
    assert body["api_version"] == "v1"
    assert "authenticated-sse" in body["capabilities"]
    assert "dataset-profile" in body["capabilities"]


def test_bearer_token_protects_api_but_not_health(monkeypatch) -> None:
    monkeypatch.setattr(main, "API_TOKEN", "test-secret")

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/handshake").status_code == 401
    authenticated = client.get(
        "/api/handshake",
        headers={"Authorization": "Bearer test-secret"},
    )
    assert authenticated.status_code == 200
    assert authenticated.json()["authentication"] == "bearer"


def test_cors_allows_authorization_header() -> None:
    response = client.options(
        "/api/handshake",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_overview_has_empty_dataset_list_when_registry_is_empty() -> None:
    response = client.get("/api/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["datasets"] == []
    assert body["engine"]["status"] == "connected"


def test_demo_dataset_cannot_start_real_job() -> None:
    response = client.post(
        "/api/jobs",
        json={"dataset_id": "demo", "operation": "integrity", "options": {}},
    )
    assert response.status_code == 422
