from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .domain.datasets.models import DatasetMetadata

DatasetFormat = Literal["yolo", "labelme", "voc"]
AnnotationStatus = Literal["annotated", "partially_annotated", "unannotated"]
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
    name: str | None
    instances: int
    color: str


class DatasetSummary(DatasetMetadata):
    id: str
    name: str
    root: str
    source_format: DatasetFormat | None
    annotation_status: AnnotationStatus = "annotated"
    sample_composition: SampleComposition | None = None
    image_count: int
    total_image_count: int = 0
    sample_errors: list[dict[str, str]] = Field(default_factory=list)
    scan_warnings: list[str] = Field(default_factory=list)
    annotations_checked: bool = False
    images_checked: bool = False
    label_count: int
    positive_image_count: int
    background_count: int
    invalid_image_count: int
    orphan_label_count: int
    instance_count: int
    classes: list[ClassStat] = Field(default_factory=list)
    preview: SampleView | None = None
    is_demo: bool = False
    created_at: str = ""
    updated_at: str = ""
    last_scanned_at: str | None = None
    path_status: Literal["accessible", "missing", "permission_denied", "invalid"] = "accessible"
    path_message: str = ""
    is_native_split: bool = False
    split_counts: dict[str, int] = Field(default_factory=lambda: {"train": 0, "val": 0, "test": 0})
    snapshot_id: str | None = None

    @model_validator(mode="after")
    def dataset_tags_are_consistent(self) -> "DatasetSummary":
        is_unannotated = self.annotation_status == "unannotated"
        if (self.source_format is None) != is_unannotated:
            raise ValueError("未标注状态与数据集格式不一致")
        if is_unannotated and self.sample_composition is not None:
            raise ValueError("未标注数据集不能设置正负样本构成")
        if not is_unannotated and self.image_count > 0 and self.sample_composition is None:
            raise ValueError("已标注数据集必须设置正负样本构成")
        return self


class DatasetScanOptions(BaseModel):
    check_annotations: bool | None = None
    check_images: bool | None = None

    def sdk_options(self) -> dict[str, bool]:
        return self.model_dump(include={"check_annotations", "check_images"}, exclude_none=True)


class DatasetImportRequest(DatasetMetadata, DatasetScanOptions):
    model_config = ConfigDict(extra="forbid")

    path: str
    source_format: DatasetFormat | None = None
    names: list[str] = Field(default_factory=list)

    @field_validator("source_format", mode="before")
    @classmethod
    def normalize_source_format(cls, value):
        return value.lower() if isinstance(value, str) else value

    @field_validator("path")
    @classmethod
    def path_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("数据集路径不能为空")
        return value


class DatasetUpdateRequest(DatasetMetadata):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)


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
