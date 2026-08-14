from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..bootstrap import BackendServices
from ..domain.combinations.models import (
    DatasetCombinationCreate,
    DatasetCombinationRecord,
    DatasetCombinationRevisionCreate,
    DatasetCombinationRevisionRecord,
    DatasetCombinationUpdate,
)
from .dependencies import get_services

router = APIRouter(prefix="/api/v2/dataset-combinations", tags=["dataset-combinations-v2"])


@router.get("", response_model=list[DatasetCombinationRecord])
def list_combinations(services: BackendServices = Depends(get_services)) -> list[DatasetCombinationRecord]:
    return services.combinations.list()


@router.post("", response_model=DatasetCombinationRecord)
def create_combination(
    request: DatasetCombinationCreate,
    services: BackendServices = Depends(get_services),
) -> DatasetCombinationRecord:
    return services.combinations.create(request)


@router.get("/{combination_id}", response_model=DatasetCombinationRecord)
def get_combination(
    combination_id: str,
    services: BackendServices = Depends(get_services),
) -> DatasetCombinationRecord:
    try:
        return services.combinations.get(combination_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/{combination_id}", response_model=DatasetCombinationRecord)
def update_combination(
    combination_id: str,
    request: DatasetCombinationUpdate,
    services: BackendServices = Depends(get_services),
) -> DatasetCombinationRecord:
    try:
        return services.combinations.update(combination_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{combination_id}/revisions", response_model=list[DatasetCombinationRevisionRecord])
def list_revisions(
    combination_id: str,
    services: BackendServices = Depends(get_services),
) -> list[DatasetCombinationRevisionRecord]:
    try:
        return services.combinations.revisions(combination_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{combination_id}/revisions", response_model=DatasetCombinationRevisionRecord)
def create_revision(
    combination_id: str,
    request: DatasetCombinationRevisionCreate,
    services: BackendServices = Depends(get_services),
) -> DatasetCombinationRevisionRecord:
    try:
        return services.combinations.create_revision(combination_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get(
    "/{combination_id}/revisions/{revision_id}",
    response_model=DatasetCombinationRevisionRecord,
)
def get_revision(
    combination_id: str,
    revision_id: str,
    services: BackendServices = Depends(get_services),
) -> DatasetCombinationRevisionRecord:
    try:
        return services.combinations.get_revision(combination_id, revision_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{combination_id}/revisions/{revision_id}/members/{split_name}")
def revision_members(
    combination_id: str,
    revision_id: str,
    split_name: Literal["train", "val", "test"],
    services: BackendServices = Depends(get_services),
) -> FileResponse:
    try:
        path = services.combinations.member_file(combination_id, revision_id, split_name)
        return FileResponse(path, media_type="text/plain", filename=f"{split_name}.txt")
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{combination_id}/revisions/{revision_id}/data.yaml")
def revision_data_yaml(
    combination_id: str,
    revision_id: str,
    services: BackendServices = Depends(get_services),
) -> FileResponse:
    try:
        return FileResponse(
            services.combinations.data_yaml(combination_id, revision_id),
            media_type="application/yaml",
            filename="data.yaml",
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
