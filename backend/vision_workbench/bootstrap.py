from __future__ import annotations

from dataclasses import dataclass

from .application.datasets import DatasetApplicationService
from .application.filesystem import FilesystemApplicationService
from .application.jobs import JobApplicationService
from .application.logical_datasets import LogicalDatasetApplicationService
from .application.models import ModelApplicationService
from .application.resources import ResourceApplicationService
from .application.training import TrainingApplicationService
from .config import Settings, get_settings
from .dataset_splits import DatasetSplitService
from .infrastructure.dsetkit import DsetkitAdapter
from .infrastructure.filesystem import BackendWorkspace, DatasetRegistry
from .infrastructure.resources import ResourceProbe
from .infrastructure.ultralytics import UltralyticsProcessRunner
from .jobs import JobManager
from .logical_datasets import LogicalDatasetService
from .model_registry import ModelRegistry
from .scheduler import TaskScheduler
from .training_results import TrainingResultService
from .training_tasks import TrainingTaskService


@dataclass(slots=True)
class BackendServices:
    """Typed public services assembled in one composition root."""

    settings: Settings
    datasets: DatasetApplicationService
    logical_datasets: LogicalDatasetApplicationService
    training: TrainingApplicationService
    models: ModelApplicationService
    filesystem: FilesystemApplicationService
    resources: ResourceApplicationService
    jobs: JobApplicationService

    def start(self) -> None:
        self.training.start()

    def stop(self) -> None:
        self.training.stop()

    def __enter__(self) -> BackendServices:
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.stop()


def build_services(settings: Settings | None = None) -> BackendServices:
    """Create the workspace and stores explicitly, without starting the scheduler.

    Call start()/stop() or use the returned services as a context manager.
    Importing this module never constructs a default workspace.
    """
    configured = settings or get_settings()
    workspace = BackendWorkspace(configured)
    workspace.initialize()

    registry = DatasetRegistry(configured.home, content_fingerprints=configured.content_fingerprints)
    adapter = DsetkitAdapter(registry)
    splits = DatasetSplitService(workspace, registry)
    logical_store = LogicalDatasetService(workspace, registry, splits)
    training_tasks = TrainingTaskService(workspace, logical_store)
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
            logical_store,
        ),
        logical_datasets=LogicalDatasetApplicationService(logical_store),
        training=TrainingApplicationService(training_tasks, training_results, scheduler),
        models=ModelApplicationService(model_registry),
        filesystem=FilesystemApplicationService(configured, adapter),
        resources=ResourceApplicationService(configured, scheduler),
        jobs=JobApplicationService(jobs, workspace.temp / "downloads"),
    )
