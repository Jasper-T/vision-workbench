from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)

from ..common import utc_now


def utc_text() -> str:
    return datetime.now(timezone.utc).isoformat()


class DatasetConflictError(RuntimeError):
    pass


class CustomAttribute(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    type: Literal["text", "number", "boolean", "date"]
    value: StrictStr | StrictInt | StrictFloat | StrictBool

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("属性名不能为空")
        return value

    @model_validator(mode="after")
    def value_matches_type(self) -> "CustomAttribute":
        valid = {
            "text": isinstance(self.value, str),
            "number": type(self.value) in (int, float),
            "boolean": isinstance(self.value, bool),
            "date": isinstance(self.value, str),
        }[self.type]
        if not valid:
            raise ValueError("自定义属性值与类型不匹配")
        if self.type == "number":
            if type(self.value) is float and not math.isfinite(self.value):
                raise ValueError("数字必须为有限值")
        if self.type == "date":
            parsed = date.fromisoformat(self.value)
            if parsed.isoformat() != self.value:
                raise ValueError("日期格式必须为 YYYY-MM-DD")
        return self


class DatasetMetadata(BaseModel):
    name: str = Field(default="", max_length=120)
    version: str = Field(default="v1.0", min_length=1, max_length=80)
    task_type: Literal["detection"] = "detection"
    description: str = Field(default="", max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=50)
    review_status: Literal["pending", "in_review", "approved", "needs_revision"] = "pending"
    usage_status: Literal["draft", "available", "archived"] = "draft"
    annotation_status: Literal["annotated", "partially_annotated", "unannotated"] | None = None
    custom_attributes: list[CustomAttribute] = Field(default_factory=list, max_length=100)

    @field_validator("name", "version")
    @classmethod
    def nonblank_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("名称和版本不能为空")
        return value

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(value.strip() for value in values if value.strip()))

    @field_validator("custom_attributes")
    @classmethod
    def unique_attributes(cls, values: list[CustomAttribute]) -> list[CustomAttribute]:
        reserved = {
            "id",
            "name",
            "version",
            "task_type",
            "root",
            "path",
            "description",
            "tags",
            "review_status",
            "usage_status",
            "annotation_status",
            "source_format",
            "names",
            "custom_attributes",
            "created_at",
            "updated_at",
            "last_scanned_at",
            "path_status",
            "snapshot_id",
            "is_native_split",
            "split_counts",
            "path_message",
            "image_count",
            "label_count",
            "positive_image_count",
            "background_count",
            "invalid_image_count",
            "orphan_label_count",
            "instance_count",
            "classes",
            "sample_composition",
            "preview",
            "is_demo",
            "class_count",
            "split_ids",
            "statistics",
            "display_name",
            "scan_error",
            "scan",
            "class_ids",
            "check_annotations",
            "check_images",
            "annotations_checked",
            "images_checked",
            "scan_warnings",
            "ID",
            "名称",
            "名字",
            "版本",
            "任务",
            "任务类型",
            "路径",
            "描述",
            "标签",
            "审核状态",
            "使用状态",
            "标注状态",
            "标注格式",
            "类别",
            "类别数",
            "创建时间",
            "更新时间",
            "路径状态",
            "图片数量",
            "标注文件",
            "正样本图片",
            "背景图片",
            "无效图片",
            "孤立标注",
            "实例数量",
            "图片数",
            "类别数量",
            "统计时间",
            "标注实例数",
            "已标注图片数",
            "异常图片数",
            "数据集格式",
            "数据集路径",
            "样本构成",
            "自定义属性",
            "原生已划分",
            "原生划分",
            "快照",
        }
        seen = {key.casefold() for key in reserved}
        for value in values:
            key = value.name.casefold()
            if key in seen:
                raise ValueError(f"自定义属性重名或与固定属性冲突：{value.name}")
            seen.add(key)
        return values


class DatasetRecord(DatasetMetadata):
    id: str
    root: str
    source_format: Literal["yolo", "labelme", "voc"] | None
    names: list[str | None] = Field(default_factory=list)
    class_ids: list[int] = Field(default_factory=list)
    scan: str
    display_name: str = ""
    sample_composition: str | None = None
    statistics: dict = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_text)
    updated_at: str = Field(default_factory=utc_text)
    last_scanned_at: str | None = None
    scan_error: str = ""
    is_native_split: bool = False
    split_counts: dict[str, int] = Field(default_factory=lambda: {"train": 0, "val": 0, "test": 0})
    snapshot_id: str | None = None


class PhysicalSnapshot(BaseModel):
    id: str
    dataset_id: str
    fingerprint: str
    is_native_split: bool
    counts: dict[str, int]
    files: dict[str, str]
    classes: list[str | None]
    class_ids: list[int]
    scan: str
    source_format: Literal["yolo", "labelme", "voc"] | None
    # File content digests freeze image and annotation identity without copying data.
    content_hashes: dict[str, str]
    annotation_status: str
    created_at: str = Field(default_factory=utc_text)


class SplitRates(BaseModel):
    train: float = Field(gt=0, le=1)
    val: float = Field(default=0, ge=0, lt=1)
    test: float = Field(default=0, ge=0, lt=1)

    @model_validator(mode="after")
    def total_is_one(self) -> "SplitRates":
        if abs(self.train + self.val + self.test - 1.0) > 1e-6:
            raise ValueError("train、val、test 比例之和必须为 1")
        if self.val == 0 and self.test == 0:
            raise ValueError("val 和 test 至少有一个比例大于 0")
        return self


class DatasetSplitCreate(BaseModel):
    name: str = ""
    rates: SplitRates = Field(default_factory=lambda: SplitRates(train=0.8, val=0.15, test=0.05))
    seed: int = Field(default=22, strict=True)


class DatasetSplitRecord(BaseModel):
    snapshot_id: str
    id: str
    dataset_id: str
    name: str
    rates: SplitRates
    seed: int
    counts: dict[str, int]
    files: dict[str, str | None]
    created_at: datetime = Field(default_factory=utc_now)


SplitName = Literal["train", "val", "test"]


class DatasetSourceSelection(BaseModel):
    dataset_id: str
    split_id: str | None = None
    snapshot_id: str | None = None
    include: list[SplitName] = Field(default_factory=lambda: ["train", "val", "test"])

    @field_validator("include")
    @classmethod
    def include_is_unique(cls, value: list[SplitName]) -> list[SplitName]:
        if not value:
            raise ValueError("每个数据源至少要选择一个集合")
        return list(dict.fromkeys(value))
