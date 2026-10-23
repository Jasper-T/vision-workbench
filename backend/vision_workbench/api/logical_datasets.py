from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..bootstrap import BackendServices
from ..domain.logical_datasets.models import (
    LogicalDatasetCreate,
    LogicalDatasetRecord,
    LogicalDatasetRevisionCreate,
    LogicalDatasetRevisionRecord,
    LogicalDatasetUpdate,
    LogicalDatasetView,
)
from .dependencies import get_services

router = APIRouter(prefix="/api/v2/logical-datasets", tags=["logical-datasets"])


@router.get("", response_model=list[LogicalDatasetView])
def list_logical(services: BackendServices = Depends(get_services)):
    return services.logical_datasets.views()


@router.post("", response_model=LogicalDatasetView)
def create_logical(request: LogicalDatasetCreate, services: BackendServices = Depends(get_services)):
    try:
        return services.logical_datasets.create(request)
    except (KeyError, ValueError, OSError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{dataset_id}", response_model=LogicalDatasetRecord)
def get_logical(dataset_id: str, services: BackendServices = Depends(get_services)):
    try:
        return services.logical_datasets.get(dataset_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/{dataset_id}", response_model=LogicalDatasetRecord)
def update_logical(
    dataset_id: str,
    request: LogicalDatasetUpdate,
    services: BackendServices = Depends(get_services),
):
    try:
        return services.logical_datasets.update(dataset_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{dataset_id}/revisions", response_model=list[LogicalDatasetRevisionRecord])
def revisions(dataset_id: str, services: BackendServices = Depends(get_services)):
    try:
        return services.logical_datasets.revisions(dataset_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{dataset_id}/revisions", response_model=LogicalDatasetRevisionRecord)
def publish_revision(
    dataset_id: str,
    request: LogicalDatasetRevisionCreate,
    services: BackendServices = Depends(get_services),
):
    try:
        return services.logical_datasets.create_revision(dataset_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{dataset_id}/revisions/{revision_id}", response_model=LogicalDatasetRevisionRecord)
def get_revision(dataset_id: str, revision_id: str, services: BackendServices = Depends(get_services)):
    try:
        return services.logical_datasets.get_revision(dataset_id, revision_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{dataset_id}/revisions/{revision_id}/members/{name}")
def members(
    dataset_id: str,
    revision_id: str,
    name: Literal["all", "train", "val", "test"],
    services: BackendServices = Depends(get_services),
):
    try:
        return FileResponse(
            services.logical_datasets.member_file(dataset_id, revision_id, name),
            media_type="text/plain",
            filename=f"{name}.txt",
        )
    except (KeyError, FileNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
