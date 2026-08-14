from __future__ import annotations

from pathlib import Path
from typing import Literal

from ..domain.combinations.models import (
    DatasetCombinationCreate,
    DatasetCombinationRevisionCreate,
    DatasetCombinationUpdate,
)
from .ports import CombinationStorePort


class CombinationApplicationService:
    def __init__(self, service: CombinationStorePort) -> None:
        self.service = service

    def list(self):
        return self.service.list()

    def create(self, request: DatasetCombinationCreate):
        return self.service.create(request)

    def get(self, combination_id: str):
        return self.service.get(combination_id)

    def update(self, combination_id: str, request: DatasetCombinationUpdate):
        return self.service.update(combination_id, request)

    def revisions(self, combination_id: str):
        return self.service.revisions(combination_id)

    def create_revision(self, combination_id: str, request: DatasetCombinationRevisionCreate):
        return self.service.create_revision(combination_id, request)

    def get_revision(self, combination_id: str, revision_id: str):
        return self.service.get_revision(combination_id, revision_id)

    def member_file(
        self,
        combination_id: str,
        revision_id: str,
        split_name: Literal["train", "val", "test"],
    ) -> Path:
        revision = self.service.get_revision(combination_id, revision_id)
        relative = revision.files.get(split_name)
        if not relative:
            raise FileNotFoundError(f"该组合版本没有 {split_name} 集合")
        return self.service.member_file_path(revision, split_name)

    def data_yaml(self, combination_id: str, revision_id: str) -> Path:
        revision = self.service.get_revision(combination_id, revision_id)
        return self.service.data_yaml_path(revision)
