from __future__ import annotations

import importlib.metadata

from fastapi import APIRouter, Depends

from .. import __version__
from ..bootstrap import BackendServices
from ..domain.system import EngineHandshakeV2
from .dependencies import get_services

router = APIRouter(prefix="/api/v2", tags=["engine-v2"])


def dsetkit_version() -> str:
    try:
        return importlib.metadata.version("dsetkit")
    except importlib.metadata.PackageNotFoundError:
        return "development"


@router.get("/handshake", response_model=EngineHandshakeV2)
def handshake(services: BackendServices = Depends(get_services)) -> EngineHandshakeV2:
    return EngineHandshakeV2(
        app_version=__version__,
        dsetkit_version=dsetkit_version(),
        capabilities=[
            "dataset.registry",
            "dataset.discovery",
            "dataset.profile",
            "dataset.split-history",
            "dataset.logical-combinations",
            "dataset.combination-revisions",
            "training.combination-snapshot",
            "training.resource-request",
            "training.scheduler",
            "training.results",
            "model.versions",
            "authenticated-sse",
        ],
        authentication="bearer" if services.settings.api_token else "none",
    )


@router.get("/resources")
def resources(services: BackendServices = Depends(get_services)) -> dict:
    return services.resources.snapshot()
