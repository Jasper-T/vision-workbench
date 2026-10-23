from __future__ import annotations

from pathlib import Path
from typing import Literal

from ..domain.logical_datasets.models import (
    LogicalDatasetCreate,
    LogicalDatasetRevisionCreate,
    LogicalDatasetUpdate,
)
from .ports import LogicalDatasetStorePort


class LogicalDatasetApplicationService:
    def __init__(self, service: LogicalDatasetStorePort) -> None:
        self.service = service

    def views(self):
        return self.service.views()

    def create(self, request: LogicalDatasetCreate):
        return self.service.create(request)

    def get(self, logical_dataset_id: str):
        return self.service.get(logical_dataset_id)

    def update(self, logical_dataset_id: str, request: LogicalDatasetUpdate):
        return self.service.update(logical_dataset_id, request)

    def revisions(self, logical_dataset_id: str):
        return self.service.revisions(logical_dataset_id)

    def create_revision(self, logical_dataset_id: str, request: LogicalDatasetRevisionCreate):
        return self.service.create_revision(logical_dataset_id, request)

    def get_revision(self, logical_dataset_id: str, revision_id: str):
        return self.service.get_revision(logical_dataset_id, revision_id)

    def member_file(
        self,
        logical_dataset_id: str,
        revision_id: str,
        split_name: Literal["all", "train", "val", "test"],
    ) -> Path:
        revision = self.service.get_revision(logical_dataset_id, revision_id)
        relative = revision.files.get(split_name)
        if not relative:
            raise FileNotFoundError(f"该逻辑版本没有 {split_name} 集合")
        return self.service.member_file_path(revision, split_name)
