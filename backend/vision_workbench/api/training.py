from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from ..bootstrap import BackendServices
from ..domain.training.models import TrainingTaskCreate, TrainingTaskRecord
from .dependencies import get_services

router = APIRouter(prefix="/api/v2/training/tasks", tags=["training-v2"])


@router.get("/events")
def task_events(services: BackendServices = Depends(get_services)) -> StreamingResponse:
    return StreamingResponse(
        services.training.events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("", response_model=list[TrainingTaskRecord])
def list_tasks(services: BackendServices = Depends(get_services)) -> list[TrainingTaskRecord]:
    return services.training.list()


@router.post("", response_model=TrainingTaskRecord)
def create_task(
    request: TrainingTaskCreate,
    services: BackendServices = Depends(get_services),
) -> TrainingTaskRecord:
    try:
        return services.training.submit(request)
    except (KeyError, ValueError, OSError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/{task_id}/cancel", response_model=TrainingTaskRecord)
def cancel_task(task_id: str, services: BackendServices = Depends(get_services)) -> TrainingTaskRecord:
    try:
        return services.training.cancel(task_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/options")
def training_options(services: BackendServices = Depends(get_services)):
    return services.training.options()


@router.get("/{task_id}", response_model=TrainingTaskRecord)
def get_task(task_id: str, services: BackendServices = Depends(get_services)) -> TrainingTaskRecord:
    try:
        return services.training.get(task_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{task_id}/args")
def task_args(task_id: str, services: BackendServices = Depends(get_services)) -> dict:
    try:
        return services.training.args(task_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{task_id}/metrics")
def task_metrics(task_id: str, services: BackendServices = Depends(get_services)) -> dict:
    try:
        return services.training.metrics(task_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{task_id}/logs")
def task_logs(task_id: str, tail: int = 500, services: BackendServices = Depends(get_services)) -> dict:
    try:
        return {"lines": services.training.logs(task_id, tail=tail)}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{task_id}/artifacts")
def task_artifacts(task_id: str, services: BackendServices = Depends(get_services)) -> list[dict]:
    try:
        return services.training.artifacts(task_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{task_id}/artifacts/{artifact_path:path}")
def task_artifact(task_id: str, artifact_path: str, services: BackendServices = Depends(get_services)) -> FileResponse:
    try:
        return FileResponse(services.training.artifact_path(task_id, artifact_path))
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@router.get("/{task_id}/download")
def download_task(task_id: str, services: BackendServices = Depends(get_services)) -> FileResponse:
    try:
        task = services.training.get(task_id)
        archive = services.training.archive(task_id)
        return FileResponse(archive, media_type="application/zip", filename=f"{task.folder_name}.zip")
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{task_id}/inputs/{name}")
def input_file(
    task_id: str,
    name: Literal["all.txt", "train.txt", "val.txt", "test.txt", "data.yaml", "data-sources.json"],
    services: BackendServices = Depends(get_services),
) -> FileResponse:
    try:
        return FileResponse(services.training.input_file(task_id, name), filename=name)
    except (KeyError, FileNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
