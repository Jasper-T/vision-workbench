export type DatasetFormat = "yolo" | "labelme" | "voc";
export type AnnotationStatus = "annotated" | "partially_annotated" | "unannotated";
export type ReviewStatus = "pending" | "in_review" | "approved" | "needs_revision";
export type UsageStatus = "draft" | "available" | "archived";
export type AttributeType = "text" | "number" | "boolean" | "date";

export interface CustomAttribute {
  name: string;
  type: AttributeType;
  value: string | number | boolean;
}

export interface DatasetMetadata {
  name: string;
  version: string;
  task_type: "detection";
  description: string;
  tags: string[];
  annotation_status: AnnotationStatus | null;
  review_status: ReviewStatus;
  usage_status: UsageStatus;
  custom_attributes: CustomAttribute[];
}
export type SampleComposition = "positive_only" | "negative_only" | "mixed";
export type JobOperation = "convert" | "split" | "integrity";
export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface BoundingBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  category: string;
  category_id: number | null;
  color: string;
}

export interface SampleView {
  index: number;
  filename: string;
  image_url: string;
  width: number;
  height: number;
  boxes: BoundingBox[];
}

export interface ClassStat {
  id: number;
  name: string | null;
  instances: number;
  color: string;
}

export interface DatasetSummary extends DatasetMetadata {
  id: string;
  name: string;
  root: string;
  source_format: DatasetFormat | null;
  annotation_status: AnnotationStatus;
  sample_composition: SampleComposition | null;
  annotations_checked: boolean;
  images_checked: boolean;
  scan_warnings: string[];
  image_count: number;
  label_count: number;
  positive_image_count: number;
  background_count: number;
  invalid_image_count: number;
  orphan_label_count: number;
  instance_count: number;
  classes: ClassStat[];
  preview: SampleView | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  last_scanned_at: string | null;
  path_status: "accessible" | "missing" | "permission_denied" | "invalid";
  path_message: string;
  is_native_split: boolean;
  split_counts: { train: number; val: number; test: number };
  snapshot_id: string | null;
}

export interface DatasetSourceInput {
  path: string;
  source_format?: DatasetFormat;
  names: string[];
  check_annotations?: boolean;
  check_images?: boolean;
}

export interface DatasetImportInput extends DatasetMetadata, DatasetSourceInput {}

export interface JobView {
  id: string;
  dataset_id: string;
  dataset_name: string;
  operation: JobOperation;
  operation_label: string;
  status: JobStatus;
  progress: number;
  message: string;
  output_dir: string | null;
  created_at: string;
  updated_at: string;
  logs: string[];
  result: Record<string, unknown> | null;
}

export interface Overview {
  datasets: DatasetSummary[];
  jobs: JobView[];
  engine: {
    status: string;
    origin: string;
    dsetkit_version: string;
    app_version: string;
    mode: "remote";
    dataset_root: string;
  };
}

export interface EngineHandshake {
  status: "ok";
  api_version: string;
  app_version: string;
  dsetkit_version: string;
  capabilities: string[];
  authentication: "bearer" | "none";
}

export interface DirectoryEntry {
  name: string;
  path: string;
  is_dataset: boolean;
}

export interface DirectoryListing {
  current: string;
  parent: string | null;
  root: string;
  current_is_dataset: boolean;
  entries: DirectoryEntry[];
}

export interface CreateJobInput {
  dataset_id: string;
  operation: JobOperation;
  output_dir?: string;
  options: Record<string, unknown>;
}

export interface DatasetSourceSelection {
  dataset_id: string;
  snapshot_id: string;
  include?: ("train" | "val" | "test")[];
}

export interface LogicalDatasetInput {
  name: string;
  version: string;
  description: string;
  sources: DatasetSourceSelection[];
  mode: "random" | "native";
  rates: { train: number; val: number; test: number };
  seed: number;
}

export interface LogicalRevision {
  id: string;
  combination_id: string;
  revision_number: number;
  description: string;
  sources: DatasetSourceSelection[];
  dataset_ids: string[];
  snapshot_ids: string[];
  classes: (string | null)[];
  class_ids: number[];
  counts: { train: number; val: number; test: number };
  files: Record<string, string>;
  mode: "random" | "native" | "from_splits";
  rates: { train: number; val: number; test: number } | null;
  seed: number | null;
  created_at: string;
}

export interface LogicalDatasetView {
  dataset: { id: string; name: string; display_name: string; version: string; revision_ids: string[]; created_at: string };
  revision: LogicalRevision;
}

export type TrainingStatus = "queued" | "allocating" | "starting" | "running" | "completed" | "failed" | "cancelling" | "cancelled" | "interrupted";
export interface TrainingSource {
  logical_dataset_id: string;
  name: string;
  version: string;
  revision_id: string;
  revision_number: number;
  snapshot_ids: string[];
}
export interface ResourceRequest {
  allocation: "auto" | "manual";
  gpu_count: number;
  gpu_ids: number[];
  exclusive_gpu: boolean;
}
export interface TrainingTaskInput {
  name: string;
  logical_revision_ids: string[];
  model_id: string;
  parameters: Record<string, unknown>;
  resource_request: ResourceRequest;
}
export interface TrainingTask extends TrainingTaskInput {
  id: string;
  folder_name: string;
  status: TrainingStatus;
  logical_dataset_ids: string[];
  dataset_ids: string[];
  data_sources: TrainingSource[];
  classes: (string | null)[];
  class_ids: number[];
  input_counts: { all: number; train: number; val: number; test: number };
  resource_assignment: { gpu_ids: number[]; pid: number | null } | null;
  queue_message: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  error: string | null;
}
export interface TrainingOptions {
  models: { id: string; name: string }[];
  resources: { cpu_cores: number; gpus: { id: number; name: string; total_memory_mb: number; free_memory_mb: number; status: string }[] };
}
export interface TrainingArtifact {
  path: string;
  name: string;
  kind: string;
  size: number;
}
