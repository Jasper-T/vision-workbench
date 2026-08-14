from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

DatasetFormat = Literal["yolo", "labelme", "voc", "unannotated"]
AnnotationStatus = Literal["annotated", "unannotated"]
SampleComposition = Literal["positive_only", "negative_only", "mixed"]
JobOperation = Literal["convert", "split", "integrity"]
JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class BoundingBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float
    category: str
    category_id: int | None = None
    color: str = "#2563eb"


class SampleView(BaseModel):
    index: int
    filename: str
    image_url: str
    width: int
    height: int
    boxes: list[BoundingBox] = Field(default_factory=list)


class ClassStat(BaseModel):
    id: int
    name: str
    instances: int
    color: str


class DatasetSummary(BaseModel):
    id: str
    name: str
    root: str
    source_format: DatasetFormat
    annotation_status: AnnotationStatus = "annotated"
    sample_composition: SampleComposition | None = None
    image_count: int
    label_count: int
    positive_image_count: int
    background_count: int
    invalid_image_count: int
    orphan_label_count: int
    instance_count: int
    classes: list[ClassStat] = Field(default_factory=list)
    preview: SampleView | None = None
    is_demo: bool = False

    @model_validator(mode="after")
    def dataset_tags_are_consistent(self) -> "DatasetSummary":
        is_unannotated = self.annotation_status == "unannotated"
        if (self.source_format == "unannotated") != is_unannotated:
            raise ValueError("未标注状态与数据集格式不一致")
        if is_unannotated and self.sample_composition is not None:
            raise ValueError("未标注数据集不能设置正负样本构成")
        if not is_unannotated and self.sample_composition is None:
            raise ValueError("已标注数据集必须设置正负样本构成")
        return self


class DatasetImportRequest(BaseModel):
    path: str
    name: str | None = None
    source_format: DatasetFormat | None = None
    names: list[str] = Field(default_factory=list)

    @field_validator("path")
    @classmethod
    def path_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("数据集路径不能为空")
        return value


class JobCreateRequest(BaseModel):
    dataset_id: str
    operation: JobOperation
    output_dir: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class JobView(BaseModel):
    id: str
    dataset_id: str
    dataset_name: str
    operation: JobOperation
    operation_label: str
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    message: str
    output_dir: str | None = None
    created_at: datetime
    updated_at: datetime
    logs: list[str] = Field(default_factory=list)
    result: dict[str, Any] | None = None


class OverviewResponse(BaseModel):
    datasets: list[DatasetSummary]
    jobs: list[JobView]
    engine: dict[str, Any]


class EngineHandshake(BaseModel):
    status: Literal["ok"] = "ok"
    api_version: str
    app_version: str
    dsetkit_version: str
    capabilities: list[str]
    authentication: Literal["bearer", "none"]


class DirectoryEntry(BaseModel):
    name: str
    path: str
    is_dataset: bool = False


class DirectoryListing(BaseModel):
    current: str
    parent: str | None = None
    root: str
    current_is_dataset: bool = False
    entries: list[DirectoryEntry] = Field(default_factory=list)
