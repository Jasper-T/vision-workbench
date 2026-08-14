export type DatasetFormat = "yolo" | "labelme" | "voc" | "unannotated";
export type AnnotationStatus = "annotated" | "unannotated";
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
  name: string;
  instances: number;
  color: string;
}

export interface DatasetSummary {
  id: string;
  name: string;
  root: string;
  source_format: DatasetFormat;
  annotation_status: AnnotationStatus;
  sample_composition: SampleComposition | null;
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
}

export interface DatasetImportInput {
  path: string;
  name?: string;
  source_format?: DatasetFormat;
  names: string[];
}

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
