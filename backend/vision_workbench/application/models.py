from __future__ import annotations

from ..domain.model_versions import ModelCreate, ModelVersionCreate
from .ports import ModelStorePort


class ModelApplicationService:
    def __init__(self, registry: ModelStorePort) -> None:
        self.registry = registry

    def list(self):
        return self.registry.list()

    def create(self, request: ModelCreate):
        return self.registry.create(request)

    def get(self, model_id: str):
        return self.registry.get(model_id)

    def versions(self, model_id: str):
        return self.registry.versions(model_id)

    def publish(self, model_id: str, request: ModelVersionCreate):
        return self.registry.publish(model_id, request)

    def get_version(self, model_id: str, version_id: str):
        return self.registry.get_version(model_id, version_id)
