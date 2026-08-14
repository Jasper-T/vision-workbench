from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..models import DirectoryEntry, DirectoryListing
from .ports import DatasetDiscoveryPort


class FilesystemApplicationService:
    def __init__(self, settings: Settings, discovery: DatasetDiscoveryPort) -> None:
        self.settings = settings
        self.discovery = discovery

    def list_directories(self, value: str = "") -> DirectoryListing:
        root = self.settings.data_root.resolve()
        relative = Path(value or ".")
        current = (root / relative).resolve() if not relative.is_absolute() else relative.resolve()
        if not current.is_relative_to(root):
            raise PermissionError("只能浏览后端数据根目录")
        if not current.is_dir():
            raise FileNotFoundError("目录不存在或后端无权访问")
        try:
            directories = sorted(
                (
                    entry
                    for entry in current.iterdir()
                    if entry.is_dir() and not entry.is_symlink() and not entry.name.startswith(".")
                ),
                key=lambda entry: entry.name.casefold(),
            )
        except OSError as error:
            raise PermissionError("后端无权读取该目录") from error
        current_relative = current.relative_to(root)
        current_value = "" if current_relative == Path(".") else current_relative.as_posix()
        parent = None if current == root else current.parent.relative_to(root).as_posix()
        if parent == ".":
            parent = ""
        return DirectoryListing(
            current=current_value,
            parent=parent,
            root=str(root),
            current_is_dataset=self.discovery.looks_like_dataset(current),
            entries=[
                DirectoryEntry(
                    name=entry.name,
                    path=entry.relative_to(root).as_posix(),
                    is_dataset=self.discovery.looks_like_dataset(entry),
                )
                for entry in directories
            ],
        )
