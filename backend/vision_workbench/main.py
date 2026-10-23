from __future__ import annotations

import argparse
import importlib.metadata
import secrets
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from . import __version__
from .api import router as api_v2_router
from .api.dependencies import get_app_services, get_services
from .bootstrap import BackendServices
from .config import get_settings
from .models import (
    DatasetImportRequest,
    DirectoryListing,
    EngineHandshake,
    JobCreateRequest,
    OverviewResponse,
)

API_VERSION = "v1"
settings = get_settings()
API_TOKEN = settings.api_token.strip()
CAPABILITIES = [
    "directory-browser",
    "dataset-preview",
    "dataset-profile",
    "jobs",
    "authenticated-sse",
    "result-download",
]


@asynccontextmanager
async def lifespan(application: FastAPI):
    container = get_app_services(application)
    container.start()
    try:
        yield
    finally:
        container.stop()


app = FastAPI(title="Vision Workbench API", version=__version__, lifespan=lifespan)
app.state.services = None
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
)
app.include_router(api_v2_router)


@app.middleware("http")
async def authenticate_api(request: Request, call_next):
    if (
        not API_TOKEN
        or request.method == "OPTIONS"
        or request.url.path == "/api/health"
        or not request.url.path.startswith("/api/")
    ):
        return await call_next(request)
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(token, API_TOKEN):
        return JSONResponse(status_code=401, content={"detail": "Token 无效或未配置"})
    return await call_next(request)


def dsetkit_version() -> str:
    try:
        return importlib.metadata.version("dsetkit")
    except importlib.metadata.PackageNotFoundError:
        return "development"


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "app_version": __version__,
        "dsetkit_version": dsetkit_version(),
        "api_version": API_VERSION,
        "latest_api_version": "v2",
    }


@app.get("/api/handshake", response_model=EngineHandshake)
def handshake() -> EngineHandshake:
    return EngineHandshake(
        api_version=API_VERSION,
        app_version=__version__,
        dsetkit_version=dsetkit_version(),
        capabilities=CAPABILITIES,
        authentication="bearer" if API_TOKEN else "none",
    )


@app.get("/api/overview", response_model=OverviewResponse)
def overview(container: BackendServices = Depends(get_services)) -> OverviewResponse:
    return OverviewResponse(
        datasets=container.datasets.list(),
        jobs=container.jobs.list_jobs(),
        engine={
            "status": "connected",
            "origin": container.settings.public_origin,
            "dsetkit_version": dsetkit_version(),
            "app_version": __version__,
            "mode": "remote",
            "dataset_root": str(container.settings.data_root),
        },
    )


@app.get("/api/filesystem/directories", response_model=DirectoryListing)
def list_directories(
    path: str = Query(default=""),
    container: BackendServices = Depends(get_services),
) -> DirectoryListing:
    try:
        return container.filesystem.list_directories(path)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.post("/api/datasets/import")
def import_dataset(
    request: DatasetImportRequest,
    container: BackendServices = Depends(get_services),
):
    try:
        return container.datasets.import_dataset(request)
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.delete("/api/datasets/{dataset_id}")
def remove_dataset(
    dataset_id: str,
    container: BackendServices = Depends(get_services),
) -> dict[str, bool]:
    if dataset_id == "demo":
        raise HTTPException(status_code=400, detail="演示数据集不能删除")
    try:
        return {"removed": container.datasets.remove(dataset_id)}
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get("/api/datasets/{dataset_id}/samples/{index}")
def sample(
    dataset_id: str,
    index: int,
    container: BackendServices = Depends(get_services),
):
    try:
        return container.datasets.sample(dataset_id, index)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except IndexError as error:
        raise HTTPException(status_code=416, detail=str(error)) from error
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/datasets/{dataset_id}/samples/{index}/image")
def sample_image(
    dataset_id: str,
    index: int,
    container: BackendServices = Depends(get_services),
) -> FileResponse:
    try:
        path = container.datasets.sample_image(dataset_id, index)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except IndexError as error:
        raise HTTPException(status_code=416, detail=str(error)) from error
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return FileResponse(path)


@app.get("/api/jobs")
def list_jobs(container: BackendServices = Depends(get_services)):
    return container.jobs.list_jobs()


@app.post("/api/jobs")
def create_job(
    request: JobCreateRequest,
    container: BackendServices = Depends(get_services),
):
    try:
        return container.jobs.create_job(request)
    except (KeyError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str, container: BackendServices = Depends(get_services)):
    try:
        return container.jobs.cancel_job(job_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.get("/api/jobs/{job_id}/download")
def download_job(
    job_id: str,
    container: BackendServices = Depends(get_services),
) -> FileResponse:
    try:
        archive, filename = container.jobs.archive(job_id)
        return FileResponse(archive, media_type="application/zip", filename=filename)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.get("/api/jobs/events")
async def job_events(container: BackendServices = Depends(get_services)) -> StreamingResponse:
    return StreamingResponse(
        container.jobs.events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Vision Workbench API")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    return parser.parse_args()


def run() -> None:
    options = parse_args()
    uvicorn.run(app, host=options.host, port=options.port, log_level="info")


if __name__ == "__main__":
    run()
