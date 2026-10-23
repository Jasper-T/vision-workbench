from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .domain.common import utc_now
from .dsetkit_adapter import DsetkitAdapter, JobCancelled
from .models import JobCreateRequest, JobView

OPERATION_LABELS = {
    "convert": "标签转换",
    "split": "数据集划分",
    "integrity": "完整性检查",
}


@dataclass(slots=True)
class JobState:
    id: str
    dataset_id: str
    dataset_name: str
    operation: str
    status: str = "queued"
    progress: int = 0
    message: str = "等待执行"
    output_dir: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    logs: list[str] = field(default_factory=list)
    result: dict[str, Any] | None = None
    cancelled: threading.Event = field(default_factory=threading.Event, repr=False)

    def view(self) -> JobView:
        return JobView(
            id=self.id,
            dataset_id=self.dataset_id,
            dataset_name=self.dataset_name,
            operation=self.operation,
            operation_label=OPERATION_LABELS[self.operation],
            status=self.status,
            progress=self.progress,
            message=self.message,
            output_dir=self.output_dir,
            created_at=self.created_at,
            updated_at=self.updated_at,
            logs=self.logs[-100:],
            result=self.result,
        )


class JobManager:
    def __init__(self, adapter: DsetkitAdapter, output_root: Path | None = None) -> None:
        self.adapter = adapter
        self.output_root = output_root
        self._jobs: dict[str, JobState] = {}
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="vision-job")
        self._subscribers: dict[asyncio.Queue[str], asyncio.AbstractEventLoop] = {}

    def list(self) -> list[JobView]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda item: item.created_at, reverse=True)
            return [job.view() for job in jobs]

    def get(self, job_id: str) -> JobView | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.view() if job else None

    def create(self, request: JobCreateRequest) -> JobView:
        record = self.adapter.require_record(request.dataset_id)
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        if self.output_root is not None:
            output_dir = str(self.output_root / job_id)
        else:
            output_dir = request.output_dir or str(self.adapter.default_output(record, request.operation))
        job = JobState(
            id=job_id,
            dataset_id=record.id,
            dataset_name=record.name,
            operation=request.operation,
            output_dir=output_dir,
        )
        with self._lock:
            self._jobs[job.id] = job
        self._publish(job)
        self._executor.submit(self._run, job, record, request.options)
        return job.view()

    def cancel(self, job_id: str) -> JobView:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError("任务不存在")
            if job.status in {"completed", "failed", "cancelled"}:
                return job.view()
            job.cancelled.set()
            job.message = "正在安全取消"
            job.updated_at = utc_now()
        self._publish(job)
        return job.view()

    async def events(self) -> AsyncIterator[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._subscribers[queue] = asyncio.get_running_loop()
        try:
            initial = json.dumps(
                {"type": "snapshot", "jobs": [job.model_dump(mode="json") for job in self.list()]},
                ensure_ascii=False,
            )
            yield f"event: snapshot\ndata: {initial}\n\n"
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"event: job\ndata: {message}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            self._subscribers.pop(queue, None)

    def _run(self, job: JobState, record, options: dict[str, Any]) -> None:
        self._update(job, status="running", progress=1, message="任务已启动")
        try:
            result = self.adapter.execute(
                record=record,
                operation=job.operation,
                output_dir=job.output_dir,
                options=options,
                progress=lambda value, message: self._update(job, progress=value, message=message),
                cancelled=job.cancelled,
            )
            self._update(
                job,
                status="completed",
                progress=100,
                message="处理完成",
                result=result,
            )
        except JobCancelled:
            self._update(job, status="cancelled", message="任务已取消")
        except Exception as error:  # task boundary: surface a structured failure to the UI
            self._update(job, status="failed", message=str(error))

    def _update(
        self,
        job: JobState,
        *,
        status: str | None = None,
        progress: int | None = None,
        message: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            if status is not None:
                job.status = status
            if progress is not None:
                job.progress = max(0, min(100, progress))
            if message is not None:
                job.message = message
                timestamp = datetime.now().strftime("%H:%M:%S")
                job.logs.append(f"[{timestamp}] {message}")
            if result is not None:
                job.result = result
            job.updated_at = utc_now()
        self._publish(job)

    def _publish(self, job: JobState) -> None:
        payload = json.dumps(
            {"type": "job", "job": job.view().model_dump(mode="json")},
            ensure_ascii=False,
        )
        for queue, loop in tuple(self._subscribers.items()):
            loop.call_soon_threadsafe(self._enqueue, queue, payload)

    def _enqueue(self, queue: asyncio.Queue[str], payload: str) -> None:
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            self._subscribers.pop(queue, None)
