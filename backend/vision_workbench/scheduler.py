from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Protocol

from .config import Settings
from .domain.training.models import GpuResource, ResourceAssignment, ResourceSnapshot, TrainingTaskRecord
from .infrastructure.resources import DetectedGpu, ResourceProbe
from .training_tasks import TrainingTaskService


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TaskRunner(Protocol):
    def start(self, task: TrainingTaskRecord, gpu_ids: list[int], on_exit) -> int: ...
    def cancel(self, task_id: str) -> bool: ...


class TaskScheduler:
    def __init__(
        self,
        settings: Settings,
        tasks: TrainingTaskService,
        runner: TaskRunner,
        probe: ResourceProbe | None = None,
        poll_interval: float = 2.0,
    ) -> None:
        self.settings = settings
        self.tasks = tasks
        self.runner = runner
        self.probe = probe or ResourceProbe()
        self.poll_interval = poll_interval
        self._reservations: dict[int, str] = {}
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            for task in self.tasks.list():
                if task.status in {"allocating", "starting", "running", "cancelling"}:
                    task.status = "interrupted"
                    task.completed_at = utc_now()
                    task.error = "后端重启，原训练进程状态无法安全恢复"
                    self.tasks.save(task)
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True, name="training-scheduler")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=5)

    def notify(self) -> None:
        self._wake.set()

    def tick(self) -> None:
        running = [task for task in self.tasks.list() if task.status in {"starting", "running", "cancelling"}]
        available_slots = max(self.settings.max_train_jobs - len(running), 0)
        if available_slots == 0:
            return
        for task in [value for value in self.tasks.list() if value.status == "queued"][:available_slots]:
            gpu_ids, message = self._allocate(task)
            with self._lock:
                current = self.tasks.get(task.id)
                if current.status != "queued":
                    self._release(task.id)
                    continue
                if gpu_ids is None:
                    if current.queue_message != message:
                        current.queue_message = message
                        self.tasks.save(current)
                    continue
            self._launch(current, gpu_ids)

    def cancel(self, task_id: str) -> TrainingTaskRecord:
        with self._lock:
            task = self.tasks.get(task_id)
            if task.status == "queued":
                task.status = "cancelled"
                task.completed_at = utc_now()
                task.queue_message = "任务已取消"
                self.tasks.save(task)
                return task
            if task.status not in {"allocating", "starting", "running"}:
                return task
            was_starting = task.status in {"allocating", "starting"}
            task.status = "cancelling"
            task.queue_message = "正在终止训练进程"
            self.tasks.save(task)
            if not self.runner.cancel(task.id) and not was_starting:
                task.status = "interrupted"
                task.completed_at = utc_now()
                task.error = "训练进程不存在或无法终止"
                self._release(task.id)
                self.tasks.save(task)
            return task

    def snapshot(self) -> ResourceSnapshot:
        detected = self._visible_gpus()
        with self._lock:
            reservations = dict(self._reservations)
        gpus = [
            GpuResource(
                id=gpu.id,
                name=gpu.name,
                total_memory_mb=gpu.total_memory_mb,
                free_memory_mb=gpu.free_memory_mb,
                status="busy" if gpu.id in reservations else "available",
                task_id=reservations.get(gpu.id),
            )
            for gpu in detected
        ]
        tasks = self.tasks.list()
        return ResourceSnapshot(
            cpu_cores=self.probe.cpu_cores(),
            gpus=gpus,
            running_tasks=sum(task.status in {"starting", "running", "cancelling"} for task in tasks),
            queued_tasks=sum(task.status == "queued" for task in tasks),
            queue_policy=self.settings.queue_policy,
            gpu_exclusive=self.settings.gpu_exclusive,
        )

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                # Keep the scheduler alive; individual task errors are persisted at launch/exit boundaries.
                pass
            self._wake.wait(self.poll_interval)
            self._wake.clear()

    def _allocate(self, task: TrainingTaskRecord) -> tuple[list[int] | None, str]:
        request = task.resource_request
        if request.gpu_count == 0:
            return [], "已分配 CPU"
        gpus = self._visible_gpus()
        by_id = {gpu.id: gpu for gpu in gpus}
        with self._lock:
            free = [gpu for gpu in gpus if gpu.id not in self._reservations]
            if request.allocation == "manual":
                missing = [value for value in request.gpu_ids if value not in by_id]
                if missing:
                    return None, f"等待后端可见 GPU：{', '.join(map(str, missing))}"
                busy = [value for value in request.gpu_ids if value in self._reservations]
                if busy:
                    return None, f"等待指定 GPU：{', '.join(map(str, busy))}"
                selected = list(request.gpu_ids)
            else:
                if len(free) < request.gpu_count:
                    return None, f"等待 {request.gpu_count} 块空闲 GPU"
                selected = [
                    gpu.id
                    for gpu in sorted(free, key=lambda item: item.free_memory_mb, reverse=True)[: request.gpu_count]
                ]
            for gpu_id in selected:
                self._reservations[gpu_id] = task.id
            return selected, "资源已分配"

    def _launch(self, task: TrainingTaskRecord, gpu_ids: list[int]) -> None:
        with self._lock:
            task = self.tasks.get(task.id)
            if task.status != "queued":
                self._release(task.id)
                return
            task.status = "starting"
            task.queue_message = "正在启动 Ultralytics 训练进程"
            task.resource_assignment = ResourceAssignment(gpu_ids=gpu_ids)
            self.tasks.save(task)
        try:
            pid = self.runner.start(task, gpu_ids, self._on_exit)
        except Exception as error:
            with self._lock:
                current = self.tasks.get(task.id)
                if current.status == "cancelling":
                    current.status = "cancelled"
                    current.queue_message = "任务已取消"
                elif current.status == "starting":
                    current.status = "failed"
                    current.error = str(error)
                    current.queue_message = "训练进程启动失败"
                current.completed_at = utc_now()
                self._release(task.id)
                self.tasks.save(current)
            return
        with self._lock:
            current = self.tasks.get(task.id)
            if current.status == "cancelling":
                self.runner.cancel(task.id)
                return
            # The exit callback may have already persisted completion.
            if current.status != "starting":
                return
            current.status = "running"
            current.started_at = utc_now()
            current.queue_message = "训练中"
            current.resource_assignment = ResourceAssignment(gpu_ids=gpu_ids, pid=pid)
            self.tasks.save(current)

    def _on_exit(self, task_id: str, exit_code: int, runner_error: str | None) -> None:
        with self._lock:
            task = self.tasks.get(task_id)
            if task.status == "cancelling":
                task.status = "cancelled"
                task.queue_message = "任务已取消"
            elif exit_code == 0:
                task.status = "completed"
                task.queue_message = "训练完成"
            else:
                task.status = "failed"
                task.queue_message = "训练失败"
                task.error = runner_error or f"Ultralytics 进程退出码：{exit_code}"
            task.completed_at = utc_now()
            self._release(task.id)
            self.tasks.save(task)
        self.notify()

    def _release(self, task_id: str) -> None:
        with self._lock:
            for gpu_id, owner in list(self._reservations.items()):
                if owner == task_id:
                    self._reservations.pop(gpu_id, None)

    def _visible_gpus(self) -> list[DetectedGpu]:
        detected = self.probe.gpus()
        allowed = self.settings.allowed_gpu_ids
        return [gpu for gpu in detected if not allowed or gpu.id in allowed]
