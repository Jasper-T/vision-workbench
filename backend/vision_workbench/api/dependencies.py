from threading import Lock

from fastapi import FastAPI, Request

from ..bootstrap import BackendServices, build_services

_services_lock = Lock()


def get_app_services(app: FastAPI) -> BackendServices:
    """Create on server startup, or on first use by clients without lifespan."""
    with _services_lock:
        if app.state.services is None:
            app.state.services = build_services()
        return app.state.services


def get_services(request: Request) -> BackendServices:
    return get_app_services(request.app)
