from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..bootstrap import BackendServices
from ..domain.datasets.models import DatasetSplitCreate, DatasetSplitRecord
from ..models import DatasetImportRequest, DatasetScanOptions, DatasetSummary, DatasetUpdateRequest
from .dependencies import get_services

router = APIRouter(prefix="/api/v2/datasets", tags=["datasets-v2"])


@router.get("", response_model=list[DatasetSummary])
def list_datasets(services: BackendServices = Depends(get_services)) -> list[DatasetSummary]:
    return services.datasets.list()


@router.post("", response_model=DatasetSummary)
def register_dataset(
    request: DatasetImportRequest,
    services: BackendServices = Depends(get_services),
) -> DatasetSummary:
    try:
        return services.datasets.import_dataset(request)
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{dataset_id}", response_model=DatasetSummary)
def get_dataset(dataset_id: str, services: BackendServices = Depends(get_services)) -> DatasetSummary:
    try:
        return services.datasets.get(dataset_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/{dataset_id}", response_model=DatasetSummary)
def update_dataset(
    dataset_id: str,
    request: DatasetUpdateRequest,
    services: BackendServices = Depends(get_services),
) -> DatasetSummary:
    try:
        return services.datasets.update(dataset_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/{dataset_id}/refresh", response_model=DatasetSummary)
def refresh_dataset(
    dataset_id: str, options: DatasetScanOptions | None = None, services: BackendServices = Depends(get_services)
) -> DatasetSummary:
    try:
        return services.datasets.refresh(dataset_id, options)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/{dataset_id}/check-images", response_model=DatasetSummary)
def check_images(dataset_id: str, services: BackendServices = Depends(get_services)) -> DatasetSummary:
    try:
        return services.datasets.check_images(dataset_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/{dataset_id}")
def remove_dataset(dataset_id: str, services: BackendServices = Depends(get_services)) -> dict[str, bool]:
    try:
        return {"removed": services.datasets.remove(dataset_id)}
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{dataset_id}/samples/{index}")
def get_sample(dataset_id: str, index: int, services: BackendServices = Depends(get_services)):
    try:
        return services.datasets.sample(dataset_id, index)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except IndexError as error:
        raise HTTPException(status_code=416, detail=str(error)) from error
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{dataset_id}/samples/{index}/image")
def get_sample_image(dataset_id: str, index: int, services: BackendServices = Depends(get_services)) -> FileResponse:
    try:
        return FileResponse(services.datasets.sample_image(dataset_id, index))
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except IndexError as error:
        raise HTTPException(status_code=416, detail=str(error)) from error
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{dataset_id}/splits", response_model=list[DatasetSplitRecord])
def list_splits(
    dataset_id: str,
    services: BackendServices = Depends(get_services),
) -> list[DatasetSplitRecord]:
    try:
        return services.datasets.list_splits(dataset_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{dataset_id}/splits", response_model=DatasetSplitRecord)
def create_split(
    dataset_id: str,
    request: DatasetSplitCreate,
    services: BackendServices = Depends(get_services),
) -> DatasetSplitRecord:
    try:
        return services.datasets.create_split(dataset_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{dataset_id}/splits/{split_id}", response_model=DatasetSplitRecord)
def get_split(
    dataset_id: str,
    split_id: str,
    services: BackendServices = Depends(get_services),
) -> DatasetSplitRecord:
    try:
        return services.datasets.get_split(dataset_id, split_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{dataset_id}/snapshots")
def list_snapshots(dataset_id: str, services: BackendServices = Depends(get_services)):
    try:
        return services.datasets.snapshots(dataset_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{dataset_id}/snapshots/{snapshot_id}/members/{name}")
def snapshot_members(
    dataset_id: str,
    snapshot_id: str,
    name: Literal["all", "train", "val", "test"],
    services: BackendServices = Depends(get_services),
):
    try:
        return FileResponse(
            services.datasets.snapshot_file(dataset_id, snapshot_id, name),
            media_type="text/plain",
            filename=f"{name}.txt",
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
