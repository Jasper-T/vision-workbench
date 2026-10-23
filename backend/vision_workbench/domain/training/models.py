from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..common import utc_now


class ResourceRequest(BaseModel):
    allocation: Literal["auto", "manual"] = "auto"
    gpu_count: int = Field(default=1, ge=0)
    gpu_ids: list[int] = Field(default_factory=list)
    exclusive_gpu: bool = True

    @model_validator(mode="after")
    def manual_devices_are_valid(self) -> "ResourceRequest":
        if any(value < 0 for value in self.gpu_ids) or len(self.gpu_ids) != len(set(self.gpu_ids)):
            raise ValueError("GPU 编号不能为负数或重复")
        if self.allocation == "manual":
            if not self.gpu_ids and self.gpu_count > 0:
                raise ValueError("手动分配必须选择 GPU")
            self.gpu_count = len(self.gpu_ids)
        elif self.gpu_ids:
            raise ValueError("自动分配不能指定 GPU 编号")
        return self


class TrainingTaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    logical_revision_ids: list[str] = Field(min_length=1)
    model_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    resource_request: ResourceRequest = Field(default_factory=ResourceRequest)

    @field_validator("name", "model_id")
    @classmethod
    def value_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("字段不能为空")
        return value.strip()

    @field_validator("logical_revision_ids")
    @classmethod
    def versions_are_unique(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized) or len(normalized) != len(set(normalized)):
            raise ValueError("虚拟数据集版本不能为空或重复")
        return normalized


class TrainingDatasetSource(BaseModel):
    logical_dataset_id: str
    name: str
    version: str
    revision_id: str
    revision_number: int
    snapshot_ids: list[str]


class TrainingParameterValues(BaseModel):
    model_config = ConfigDict(extra="allow")

    epochs: int | None = Field(default=None, gt=0, strict=True)
    batch: int | None = Field(default=None, ge=-1, strict=True)
    imgsz: int | None = Field(default=None, ge=32, strict=True)
    workers: int | None = Field(default=None, ge=0, strict=True)
    seed: int | None = Field(default=None, strict=True)
    lr0: float | None = Field(default=None, gt=0)
    fliplr: float | None = Field(default=None, ge=0, le=1)
    flipud: float | None = Field(default=None, ge=0, le=1)
    mosaic: float | None = Field(default=None, ge=0, le=1)

    @field_validator("batch")
    @classmethod
    def batch_is_not_zero(cls, value):
        if value == 0:
            raise ValueError("batch 不能为 0")
        return value


TaskStatus = Literal[
    "queued",
    "allocating",
    "starting",
    "running",
    "completed",
    "failed",
    "cancelling",
    "cancelled",
    "interrupted",
]


class ResourceAssignment(BaseModel):
    gpu_ids: list[int] = Field(default_factory=list)
    pid: int | None = None


class TrainingTaskRecord(BaseModel):
    id: str
    kind: Literal["train"] = "train"
    name: str
    folder_name: str
    status: TaskStatus = "queued"
    logical_dataset_ids: list[str]
    logical_revision_ids: list[str]
    data_sources: list[TrainingDatasetSource]
    classes: list[str]
    input_counts: dict[str, int]
    dataset_ids: list[str]
    model_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    resource_request: ResourceRequest
    resource_assignment: ResourceAssignment | None = None
    queue_message: str = "等待后端分配资源"
    created_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    parent_task_id: str | None = None


class GpuResource(BaseModel):
    id: int
    name: str
    total_memory_mb: int
    free_memory_mb: int
    status: Literal["available", "busy", "unavailable"]
    task_id: str | None = None


class ResourceSnapshot(BaseModel):
    cpu_cores: int
    gpus: list[GpuResource]
    running_tasks: int
    queued_tasks: int
    queue_policy: str
    gpu_exclusive: bool
