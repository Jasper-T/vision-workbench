from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from ..common import utc_now


def utc_text() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class DatasetRecord:
    id: str
    name: str
    root: str
    source_format: str
    names: list[str]
    display_name: str = ""
    annotation_status: str = "annotated"
    sample_composition: str | None = None
    split_ids: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_text)
    updated_at: str = field(default_factory=utc_text)

    def __post_init__(self) -> None:
        if not self.display_name:
            self.display_name = self.name
        if self.source_format == "unannotated":
            self.annotation_status = "unannotated"
            self.sample_composition = None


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
    rates: SplitRates = Field(default_factory=lambda: SplitRates(train=0.8, val=0.2))
    seed: int = 42


class DatasetSplitRecord(BaseModel):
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
    split_id: str
    include: list[SplitName] = Field(default_factory=lambda: ["train", "val", "test"])

    @field_validator("include")
    @classmethod
    def include_is_unique(cls, value: list[SplitName]) -> list[SplitName]:
        if not value:
            raise ValueError("每个数据源至少要选择一个集合")
        return list(dict.fromkeys(value))
