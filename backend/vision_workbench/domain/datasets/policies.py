from __future__ import annotations

from typing import Literal

SampleComposition = Literal["positive_only", "negative_only", "mixed"]


def classify_sample_composition(
    *,
    image_count: int,
    background_count: int,
    instance_count: int,
) -> SampleComposition:
    """Classify an annotated dataset into exactly one sample composition."""
    if image_count <= 0:
        raise ValueError("数据集必须至少包含一张图片")
    if background_count < 0 or background_count > image_count or instance_count < 0:
        raise ValueError("数据集统计数据无效")
    if instance_count == 0:
        return "negative_only"
    if background_count == 0:
        return "positive_only"
    return "mixed"
