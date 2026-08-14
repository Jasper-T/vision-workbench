from __future__ import annotations

import shutil
from pathlib import Path

from ..models import JobCreateRequest
from .ports import JobPort


class JobApplicationService:
    """Application boundary for interactive data-processing jobs."""

    def __init__(self, jobs: JobPort, download_root: Path) -> None:
        self.jobs = jobs
        self.download_root = download_root

    def list_jobs(self):
        return self.jobs.list()

    def create_job(self, request: JobCreateRequest):
        return self.jobs.create(request)

    def cancel_job(self, job_id: str):
        return self.jobs.cancel(job_id)

    def events(self):
        return self.jobs.events()

    def archive(self, job_id: str) -> tuple[Path, str]:
        job = self.jobs.get(job_id)
        if job is None:
            raise KeyError("任务不存在")
        if job.status != "completed" or not job.output_dir:
            raise RuntimeError("任务尚未完成，暂时不能下载")
        output = Path(job.output_dir).resolve()
        if not output.is_dir():
            raise FileNotFoundError("任务输出目录不存在")
        self.download_root.mkdir(parents=True, exist_ok=True)
        archive = self.download_root / f"{job.id}.zip"
        temporary = self.download_root / f".{job.id}"
        generated = Path(shutil.make_archive(str(temporary), "zip", root_dir=output))
        generated.replace(archive)
        return archive, f"{job.operation}-{job.id}.zip"
