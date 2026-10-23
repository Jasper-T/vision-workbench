import type {
  CreateJobInput,
  DatasetImportInput,
  DatasetMetadata,
  LogicalDatasetInput,
  LogicalDatasetView,
  LogicalRevision,
  DatasetSummary,
  DirectoryListing,
  EngineHandshake,
  JobView,
  Overview,
  SampleView,
  TrainingTask,
  TrainingTaskInput,
  TrainingOptions,
  TrainingArtifact,
} from "../types";

export interface EngineConnection {
  baseUrl: string;
  token: string;
}

export interface JobEventHandlers {
  snapshot: (jobs: JobView[]) => void;
  job: (job: JobView) => void;
  error?: (error: Error) => void;
}

export interface EngineClient {
  configure(connection: EngineConnection): void;
  handshake(connection?: EngineConnection): Promise<EngineHandshake>;
  overview(): Promise<Overview>;
  directories(path?: string): Promise<DirectoryListing>;
  importDataset(input: DatasetImportInput): Promise<DatasetSummary>;
  removeDataset(id: string): Promise<{ removed: boolean }>;
  updateDataset(id: string, input: DatasetMetadata): Promise<DatasetSummary>;
  refreshDataset(id: string): Promise<DatasetSummary>;
  checkDatasetImages(id: string): Promise<DatasetSummary>;
  logicalDatasets(): Promise<LogicalDatasetView[]>;
  createLogicalDataset(input: LogicalDatasetInput): Promise<LogicalDatasetView>;
  logicalRevisions(id: string): Promise<LogicalRevision[]>;
  publishLogicalRevision(id: string, input: LogicalDatasetInput): Promise<LogicalRevision>;
  trainingTasks(): Promise<TrainingTask[]>;
  trainingOptions(): Promise<TrainingOptions>;
  createTrainingTask(input: TrainingTaskInput): Promise<TrainingTask>;
  cancelTrainingTask(id: string): Promise<TrainingTask>;
  trainingLogs(id: string): Promise<{ lines: string[] }>;
  trainingArtifacts(id: string): Promise<TrainingArtifact[]>;
  trainingMetrics(id: string): Promise<{ rows: number; series: Record<string, (number | string | null)[]> }>;
  sample(datasetId: string, index: number): Promise<SampleView>;
  createJob(input: CreateJobInput): Promise<JobView>;
  cancelJob(id: string): Promise<JobView>;
  subscribeJobs(handlers: JobEventHandlers): () => void;
  fetchAsset(path: string): Promise<Blob>;
  downloadJob(id: string): Promise<{ blob: Blob; filename: string }>;
}

const RECONNECT_DELAY_MS = 1500;

export function normalizeBaseUrl(value: string): string {
  const normalized = value.trim().replace(/\/+$/, "");
  if (!normalized) return "";
  const url = new URL(normalized);
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("API 地址必须使用 http:// 或 https://");
  }
  return normalized;
}

export class HttpEngineClient implements EngineClient {
  private connection: EngineConnection;

  constructor(connection: EngineConnection) {
    this.connection = this.normalizeConnection(connection);
  }

  configure(connection: EngineConnection): void {
    this.connection = this.normalizeConnection(connection);
  }

  async handshake(connection = this.connection): Promise<EngineHandshake> {
    return this.request<EngineHandshake>("/api/handshake", undefined, connection);
  }

  overview(): Promise<Overview> {
    return this.request<Overview>("/api/overview");
  }

  directories(path = ""): Promise<DirectoryListing> {
    return this.request<DirectoryListing>(`/api/filesystem/directories?${new URLSearchParams({ path })}`);
  }

  importDataset(input: DatasetImportInput): Promise<DatasetSummary> {
    return this.request<DatasetSummary>("/api/v2/datasets", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  removeDataset(id: string): Promise<{ removed: boolean }> {
    return this.request<{ removed: boolean }>(`/api/v2/datasets/${id}`, { method: "DELETE" });
  }

  updateDataset(id: string, input: DatasetMetadata): Promise<DatasetSummary> {
    return this.request<DatasetSummary>(`/api/v2/datasets/${id}`, {
      method: "PUT", body: JSON.stringify(input),
    });
  }

  refreshDataset(id: string): Promise<DatasetSummary> {
    return this.request<DatasetSummary>(`/api/v2/datasets/${id}/refresh`, { method: "POST" });
  }

  checkDatasetImages(id: string): Promise<DatasetSummary> {
    return this.request<DatasetSummary>(`/api/v2/datasets/${id}/check-images`, { method: "POST" });
  }

  logicalDatasets(): Promise<LogicalDatasetView[]> {
    return this.request("/api/v2/logical-datasets");
  }

  createLogicalDataset(input: LogicalDatasetInput): Promise<LogicalDatasetView> {
    return this.request("/api/v2/logical-datasets", { method: "POST", body: JSON.stringify(input) });
  }

  logicalRevisions(id: string): Promise<LogicalRevision[]> {
    return this.request(`/api/v2/logical-datasets/${id}/revisions`);
  }

  publishLogicalRevision(id: string, input: LogicalDatasetInput): Promise<LogicalRevision> {
    const { name: _name, version: _version, ...revision } = input;
    return this.request(`/api/v2/logical-datasets/${id}/revisions`, {
      method: "POST", body: JSON.stringify(revision),
    });
  }

  trainingTasks(): Promise<TrainingTask[]> {
    return this.request("/api/v2/training/tasks");
  }

  trainingOptions(): Promise<TrainingOptions> {
    return this.request("/api/v2/training/tasks/options");
  }

  createTrainingTask(input: TrainingTaskInput): Promise<TrainingTask> {
    return this.request("/api/v2/training/tasks", { method: "POST", body: JSON.stringify(input) });
  }

  cancelTrainingTask(id: string): Promise<TrainingTask> {
    return this.request(`/api/v2/training/tasks/${id}/cancel`, { method: "POST" });
  }

  trainingLogs(id: string): Promise<{ lines: string[] }> {
    return this.request(`/api/v2/training/tasks/${id}/logs?tail=200`);
  }

  trainingArtifacts(id: string): Promise<TrainingArtifact[]> {
    return this.request(`/api/v2/training/tasks/${id}/artifacts`);
  }

  trainingMetrics(id: string): Promise<{ rows: number; series: Record<string, (number | string | null)[]> }> {
    return this.request(`/api/v2/training/tasks/${id}/metrics`);
  }

  sample(datasetId: string, index: number): Promise<SampleView> {
    return this.request<SampleView>(`/api/datasets/${datasetId}/samples/${index}`);
  }

  createJob(input: CreateJobInput): Promise<JobView> {
    return this.request<JobView>("/api/jobs", { method: "POST", body: JSON.stringify(input) });
  }

  cancelJob(id: string): Promise<JobView> {
    return this.request<JobView>(`/api/jobs/${id}/cancel`, { method: "POST", body: "{}" });
  }

  subscribeJobs(handlers: JobEventHandlers): () => void {
    const controller = new AbortController();
    void this.consumeJobEvents(controller, handlers);
    return () => controller.abort();
  }

  async fetchAsset(path: string): Promise<Blob> {
    const response = await this.fetch(path);
    return response.blob();
  }

  async downloadJob(id: string): Promise<{ blob: Blob; filename: string }> {
    const response = await this.fetch(`/api/jobs/${id}/download`);
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    const plain = disposition.match(/filename="?([^";]+)"?/i)?.[1];
    const filename = encoded ? decodeURIComponent(encoded) : plain || `vision-workbench-${id}.zip`;
    return { blob: await response.blob(), filename };
  }

  private normalizeConnection(connection: EngineConnection): EngineConnection {
    return { baseUrl: normalizeBaseUrl(connection.baseUrl), token: connection.token.trim() };
  }

  private async request<T>(path: string, init?: RequestInit, connection = this.connection): Promise<T> {
    const response = await this.fetch(path, init, connection);
    return response.json() as Promise<T>;
  }

  private async fetch(path: string, init?: RequestInit, connection = this.connection): Promise<Response> {
    const normalized = this.normalizeConnection(connection);
    const headers = new Headers(init?.headers);
    if (init?.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (normalized.token) headers.set("Authorization", `Bearer ${normalized.token}`);
    const response = await window.fetch(`${normalized.baseUrl}${path}`, { ...init, headers });
    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as {
        detail?: string | { loc?: (string | number)[]; msg: string }[];
      } | null;
      const detail = Array.isArray(body?.detail)
        ? body.detail.map((issue) => `${issue.loc?.slice(1).join(".") ?? ""}：${issue.msg}`).join("；")
        : body?.detail;
      if (response.status === 401) throw new Error(detail ?? "Token 无效或未配置");
      throw new Error(detail ?? `请求失败 (${response.status})`);
    }
    return response;
  }

  private async consumeJobEvents(controller: AbortController, handlers: JobEventHandlers): Promise<void> {
    while (!controller.signal.aborted) {
      try {
        const response = await this.fetch("/api/jobs/events", { signal: controller.signal });
        if (!response.body) throw new Error("后端没有返回任务事件流");
        await this.readEventStream(response.body, handlers, controller.signal);
      } catch (reason) {
        if (controller.signal.aborted) return;
        handlers.error?.(reason instanceof Error ? reason : new Error("任务事件流连接失败"));
        await new Promise<void>((resolve) => {
          const finish = () => {
            window.clearTimeout(timeout);
            controller.signal.removeEventListener("abort", finish);
            resolve();
          };
          const timeout = window.setTimeout(finish, RECONNECT_DELAY_MS);
          controller.signal.addEventListener("abort", finish, { once: true });
        });
      }
    }
  }

  private async readEventStream(
    stream: ReadableStream<Uint8Array>,
    handlers: JobEventHandlers,
    signal: AbortSignal,
  ): Promise<void> {
    const reader = stream.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (!signal.aborted) {
        const { done, value } = await reader.read();
        if (done) return;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          this.dispatchEventBlock(block, handlers);
          boundary = buffer.indexOf("\n\n");
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  private dispatchEventBlock(block: string, handlers: JobEventHandlers): void {
    let eventName = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (!data.length) return;
    const payload = JSON.parse(data.join("\n")) as { jobs?: JobView[]; job?: JobView };
    if (eventName === "snapshot" && payload.jobs) handlers.snapshot(payload.jobs);
    if (eventName === "job" && payload.job) handlers.job(payload.job);
  }
}
