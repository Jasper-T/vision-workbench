from fastapi import APIRouter

from .datasets import router as datasets_router
from .filesystem import router as filesystem_router
from .logical_datasets import router as logical_datasets_router
from .models import router as models_router
from .system import router as system_router
from .training import router as training_router

router = APIRouter()
router.include_router(system_router)
router.include_router(datasets_router)
router.include_router(logical_datasets_router)
router.include_router(filesystem_router)
router.include_router(training_router)
router.include_router(models_router)
