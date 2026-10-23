from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


def default_state_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "Vision Workbench"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Vision Workbench"
    if getattr(sys, "frozen", False):
        base = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        return base / "vision-workbench"
    return ROOT / ".workbench"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="VISION_WORKBENCH_",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    api_token: str = ""
    cors_origins: str = ""
    public_origin: str = "configured-by-client"

    home: Path = Field(default_factory=default_state_dir)
    data_root: Path | None = None
    content_fingerprints: bool = False
    model_root: Path | None = None
    inference_root: Path | None = None

    gpu_ids: str = ""
    max_train_jobs: int = Field(default=1, ge=1)
    gpu_exclusive: bool = True
    default_allocation: Literal["auto", "manual"] = "auto"
    queue_policy: Literal["fifo"] = "fifo"
    max_data_jobs: int = Field(default=2, ge=1)
    retention_days: int = Field(default=30, ge=0)

    @model_validator(mode="after")
    def resolve_paths(self) -> "Settings":
        self.home = self.home.expanduser().resolve()
        self.data_root = (self.data_root or self.home / "source-datasets").expanduser().resolve()
        self.model_root = (self.model_root or self.home / "source-models").expanduser().resolve()
        self.inference_root = (self.inference_root or self.data_root).expanduser().resolve()
        self.allowed_gpu_ids
        return self

    @property
    def allowed_origins(self) -> list[str]:
        configured = [value.strip() for value in self.cors_origins.split(",") if value.strip()]
        return configured or [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ]

    @property
    def allowed_gpu_ids(self) -> list[int]:
        if not self.gpu_ids.strip():
            return []
        try:
            values = [int(value.strip()) for value in self.gpu_ids.split(",") if value.strip()]
        except ValueError as error:
            raise ValueError("VISION_WORKBENCH_GPU_IDS 必须是逗号分隔的 GPU 编号") from error
        if len(values) != len(set(values)) or any(value < 0 for value in values):
            raise ValueError("VISION_WORKBENCH_GPU_IDS 包含重复或负数编号")
        return values


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
