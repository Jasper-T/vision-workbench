from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..bootstrap import BackendServices
from ..domain.model_versions import ModelCreate, ModelRecord, ModelVersionCreate, ModelVersionRecord
from .dependencies import get_services

router = APIRouter(prefix="/api/v2/models", tags=["models-v2"])


@router.get("", response_model=list[ModelRecord])
def list_models(services: BackendServices = Depends(get_services)) -> list[ModelRecord]:
    return services.models.list()


@router.post("", response_model=ModelRecord)
def create_model(request: ModelCreate, services: BackendServices = Depends(get_services)) -> ModelRecord:
    return services.models.create(request)


@router.get("/{model_id}", response_model=ModelRecord)
def get_model(model_id: str, services: BackendServices = Depends(get_services)) -> ModelRecord:
    try:
        return services.models.get(model_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{model_id}/versions", response_model=list[ModelVersionRecord])
def list_versions(model_id: str, services: BackendServices = Depends(get_services)) -> list[ModelVersionRecord]:
    try:
        return services.models.versions(model_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{model_id}/versions", response_model=ModelVersionRecord)
def publish_version(
    model_id: str,
    request: ModelVersionCreate,
    services: BackendServices = Depends(get_services),
) -> ModelVersionRecord:
    try:
        return services.models.publish(model_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{model_id}/versions/{version_id}", response_model=ModelVersionRecord)
def get_version(
    model_id: str,
    version_id: str,
    services: BackendServices = Depends(get_services),
) -> ModelVersionRecord:
    try:
        return services.models.get_version(model_id, version_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{model_id}/versions/{version_id}/download")
def download_version(model_id: str, version_id: str, services: BackendServices = Depends(get_services)) -> FileResponse:
    try:
        version = services.models.get_version(model_id, version_id)
        return FileResponse(version.weight_path, filename=f"{version.version}.pt")
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
