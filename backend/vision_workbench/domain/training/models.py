from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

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
    name: str
    combination_revision_id: str
    model_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    resource_request: ResourceRequest = Field(default_factory=ResourceRequest)

    @field_validator("name", "combination_revision_id", "model_id")
    @classmethod
    def value_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("字段不能为空")
        return value.strip()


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
    combination_id: str
    combination_revision_id: str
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
