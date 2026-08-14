from __future__ import annotations

from dataclasses import dataclass

from .application.combinations import CombinationApplicationService
from .application.datasets import DatasetApplicationService
from .application.filesystem import FilesystemApplicationService
from .application.jobs import JobApplicationService
from .application.models import ModelApplicationService
from .application.resources import ResourceApplicationService
from .application.training import TrainingApplicationService
from .config import Settings, get_settings
from .dataset_combinations import DatasetCombinationService
from .dataset_splits import DatasetSplitService
from .infrastructure.dsetkit import DsetkitAdapter
from .infrastructure.filesystem import BackendWorkspace, DatasetRegistry
from .infrastructure.resources import ResourceProbe
from .infrastructure.ultralytics import UltralyticsProcessRunner
from .jobs import JobManager
from .model_registry import ModelRegistry
from .scheduler import TaskScheduler
from .training_results import TrainingResultService
from .training_tasks import TrainingTaskService


@dataclass(slots=True)
class BackendServices:
    """Typed public services assembled in one composition root."""

    settings: Settings
    datasets: DatasetApplicationService
    combinations: CombinationApplicationService
    training: TrainingApplicationService
    models: ModelApplicationService
    filesystem: FilesystemApplicationService
    resources: ResourceApplicationService
    jobs: JobApplicationService

    def start(self) -> None:
        self.training.start()

    def stop(self) -> None:
        self.training.stop()


def build_services(settings: Settings | None = None) -> BackendServices:
    configured = settings or get_settings()
    workspace = BackendWorkspace(configured)
    workspace.initialize()

    registry = DatasetRegistry(configured.home)
    adapter = DsetkitAdapter(registry)
    splits = DatasetSplitService(workspace, registry, adapter)
    combination_store = DatasetCombinationService(workspace, registry, splits)
    training_tasks = TrainingTaskService(workspace, combination_store)
    training_results = TrainingResultService(workspace, training_tasks)
    model_registry = ModelRegistry(workspace, training_tasks)
    runner = UltralyticsProcessRunner(configured, training_tasks)
    scheduler = TaskScheduler(configured, training_tasks, runner, ResourceProbe())
    jobs = JobManager(adapter, output_root=workspace.tasks / "data")

    return BackendServices(
        settings=configured,
        datasets=DatasetApplicationService(
            configured,
            registry,
            adapter,
            splits,
            combination_store,
        ),
        combinations=CombinationApplicationService(combination_store),
        training=TrainingApplicationService(training_tasks, training_results, scheduler),
        models=ModelApplicationService(model_registry),
        filesystem=FilesystemApplicationService(configured, adapter),
        resources=ResourceApplicationService(configured, scheduler),
        jobs=JobApplicationService(jobs, workspace.temp / "downloads"),
    )


services = build_services()
