from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from ..bootstrap import BackendServices
from ..models import DirectoryListing
from .dependencies import get_services

router = APIRouter(prefix="/api/v2/filesystem", tags=["filesystem-v2"])


@router.get("/directories", response_model=DirectoryListing)
def list_directories(
    path: str = Query(default=""),
    services: BackendServices = Depends(get_services),
) -> DirectoryListing:
    try:
        return services.filesystem.list_directories(path)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
