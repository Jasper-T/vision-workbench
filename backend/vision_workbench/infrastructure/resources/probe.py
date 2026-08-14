from __future__ import annotations

import csv
import os
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DetectedGpu:
    id: int
    name: str
    total_memory_mb: int
    free_memory_mb: int


class ResourceProbe:
    def cpu_cores(self) -> int:
        return os.cpu_count() or 1

    def gpus(self) -> list[DetectedGpu]:
        try:
            completed = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=index,name,memory.total,memory.free",
                    "--format=csv,noheader,nounits",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (FileNotFoundError, subprocess.SubprocessError):
            return []
        values: list[DetectedGpu] = []
        for row in csv.reader(completed.stdout.splitlines(), skipinitialspace=True):
            if len(row) != 4:
                continue
            try:
                values.append(
                    DetectedGpu(
                        id=int(row[0]),
                        name=row[1].strip(),
                        total_memory_mb=int(row[2]),
                        free_memory_mb=int(row[3]),
                    )
                )
            except ValueError:
                continue
        return values
