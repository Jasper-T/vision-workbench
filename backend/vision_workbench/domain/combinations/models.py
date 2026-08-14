from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from ..common import utc_now
from ..datasets.models import DatasetSourceSelection, SplitName


class DatasetCombinationCreate(BaseModel):
    name: str
    display_name: str = ""

    @field_validator("name")
    @classmethod
    def combination_name_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("逻辑数据集名称不能为空")
        return value.strip()


class DatasetCombinationUpdate(BaseModel):
    display_name: str

    @field_validator("display_name")
    @classmethod
    def display_name_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("显示名称不能为空")
        return value.strip()


class DatasetCombinationRecord(BaseModel):
    id: str
    name: str
    display_name: str
    revision_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DatasetCombinationRevisionCreate(BaseModel):
    sources: list[DatasetSourceSelection] = Field(min_length=1)
    description: str = ""


class DatasetCombinationRevisionRecord(BaseModel):
    id: str
    combination_id: str
    revision_number: int = Field(ge=1)
    description: str = ""
    sources: list[DatasetSourceSelection]
    dataset_ids: list[str]
    classes: list[str]
    counts: dict[SplitName, int]
    files: dict[SplitName, str | None]
    ultralytics_data_yaml: str
    created_at: datetime = Field(default_factory=utc_now)
