from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .common import utc_now


class ModelCreate(BaseModel):
    name: str
    display_name: str = ""

    @field_validator("name")
    @classmethod
    def model_name_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("模型名称不能为空")
        return value.strip()


class ModelRecord(BaseModel):
    id: str
    name: str
    display_name: str
    version_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ModelVersionCreate(BaseModel):
    version: str
    display_name: str = ""
    source_task_id: str
    weight_kind: Literal["best", "last"] = "best"

    @field_validator("version", "source_task_id")
    @classmethod
    def version_value_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("字段不能为空")
        return value.strip()


class ModelVersionRecord(BaseModel):
    id: str
    model_id: str
    version: str
    display_name: str
    source_task_id: str
    weight_kind: Literal["best", "last"]
    weight_path: str
    dataset_ids: list[str]
    logical_revision_ids: list[str] = Field(default_factory=list)
    snapshot_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
