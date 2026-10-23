from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ..common import utc_now
from ..datasets.models import DatasetSourceSelection, SplitName, SplitRates


class LogicalDatasetUpdate(BaseModel):
    display_name: str

    @field_validator("display_name")
    @classmethod
    def display_name_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("显示名称不能为空")
        return value.strip()


class LogicalDatasetRecord(BaseModel):
    id: str
    name: str
    display_name: str
    version: str = "v1.0"
    revision_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class LogicalDatasetRevisionCreate(BaseModel):
    sources: list[DatasetSourceSelection] = Field(min_length=1)
    description: str = ""
    mode: Literal["random", "native", "from_splits"] = "from_splits"
    rates: SplitRates = Field(default_factory=lambda: SplitRates(train=0.8, val=0.15, test=0.05))
    seed: int = Field(default=22, strict=True)


class LogicalDatasetCreate(LogicalDatasetRevisionCreate):
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(default="v1.0", min_length=1, max_length=80)
    mode: Literal["random", "native", "from_splits"] = "random"

    @field_validator("name", "version")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("名称和版本不能为空")
        return value.strip()


class LogicalDatasetRevisionRecord(BaseModel):
    id: str
    # Persisted field name; keep existing SQLite revisions and frozen provenance readable.
    combination_id: str
    revision_number: int = Field(ge=1)
    description: str = ""
    sources: list[DatasetSourceSelection]
    dataset_ids: list[str]
    classes: list[str | None]
    class_ids: list[int]
    counts: dict[SplitName, int]
    files: dict[str, str | None]
    mode: Literal["random", "native", "from_splits"] = "from_splits"
    rates: SplitRates | None = None
    seed: int | None = None
    snapshot_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class LogicalDatasetView(BaseModel):
    dataset: LogicalDatasetRecord
    revision: LogicalDatasetRevisionRecord
