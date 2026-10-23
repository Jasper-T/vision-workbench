from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable

from ...config import Settings
from ...domain.training.models import TrainingTaskRecord
from ...training_tasks import TrainingTaskService

ExitCallback = Callable[[str, int, str | None], None]


class UltralyticsProcessRunner:
    def __init__(self, settings: Settings, tasks: TrainingTaskService) -> None:
        self.settings = settings
        self.tasks = tasks
        self._processes: dict[str, subprocess.Popen[str]] = {}
        self._lock = threading.RLock()

    def start(
        self,
        task: TrainingTaskRecord,
        gpu_ids: list[int],
        on_exit: ExitCallback,
    ) -> int:
        self.tasks.verify_sources(task)
        task_dir = self.tasks.task_dir(task)
        if (task_dir / "args.yaml").exists():
            raise RuntimeError("任务目录已经包含 args.yaml，拒绝重复启动")
        environment = os.environ.copy()
        environment["CUDA_VISIBLE_DEVICES"] = ",".join(str(value) for value in gpu_ids)
        log_path = task_dir / "task.log"
        log_handle = log_path.open("a", encoding="utf-8")
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "vision_workbench.ml_worker", "train", str(task_dir)],
                cwd=task_dir,
                env=environment,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
        except Exception:
            log_handle.close()
            raise
        with self._lock:
            self._processes[task.id] = process

        def wait_for_exit() -> None:
            error: str | None = None
            try:
                exit_code = process.wait()
            except Exception as reason:  # process boundary
                exit_code = -1
                error = str(reason)
            finally:
                log_handle.close()
                with self._lock:
                    self._processes.pop(task.id, None)
            on_exit(task.id, exit_code, error)

        threading.Thread(target=wait_for_exit, daemon=True, name=f"wait-{task.id}").start()
        return process.pid

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            process = self._processes.get(task_id)
        if process is None or process.poll() is not None:
            return False
        try:
            if os.name == "nt":
                process.terminate()
            else:
                os.killpg(process.pid, signal.SIGTERM)
            return True
        except ProcessLookupError:
            return False
