import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, Settings, X } from "lucide-react";
import { api, downloadJobResult, getEngineConnection, saveEngineConnection } from "./api/client";
import { DatasetWorkspace } from "./components/DatasetWorkspace";
import type { OperationKind } from "./components/DatasetInspector";
import { OperationDialog } from "./components/OperationDialog";
import { TrainingWorkspace } from "./components/TrainingWorkspace";
import { LogicalDatasetDialog } from "./components/LogicalDatasetDialog";
import { LogicalDatasetWorkspace } from "./components/LogicalDatasetWorkspace";
import { DatasetRecordDialog } from "./components/DatasetRecordDialog";
import { JobsPage, OverviewPage, SettingsPage, ToolsPage } from "./components/SecondaryPages";
import { Sidebar, type PageId } from "./components/Sidebar";
import type { DatasetImportInput, DatasetSummary, JobView, Overview, LogicalDatasetInput, LogicalDatasetView } from "./types";

export default function App() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [datasetKind, setDatasetKind] = useState<"physical" | "logical">("physical");
  const [logicalDatasets, setLogicalDatasets] = useState<LogicalDatasetView[]>([]);
  const [logicalDialog, setLogicalDialog] = useState<{ initialId?: string; logical?: LogicalDatasetView } | null>(null);
  const [taskKind, setTaskKind] = useState<"training" | "data">("training");
  const [page, setPage] = useState<PageId>("datasets");
  const [selectedId, setSelectedId] = useState("");
  const [operation, setOperation] = useState<Exclude<OperationKind, "split"> | null>(null);
  const [loading, setLoading] = useState(true);
  const [datasetBusy, setDatasetBusy] = useState(false);
  const [editingDataset, setEditingDataset] = useState<DatasetSummary | undefined>();
  const [deletingDataset, setDeletingDataset] = useState<DatasetSummary | null>(null);
  const [directoryPickerOpen, setDirectoryPickerOpen] = useState(false);
  const [fatalError, setFatalError] = useState("");
  const [recoveryConnection, setRecoveryConnection] = useState(() => getEngineConnection());
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      const handshake = await api.handshake();
      if (handshake.api_version !== "v1") throw new Error(`不兼容的 API 版本：${handshake.api_version}`);
      const requiredCapabilities = ["directory-browser", "dataset-preview", "dataset-profile", "jobs", "authenticated-sse", "result-download"];
      const missingCapabilities = requiredCapabilities.filter((capability) => !handshake.capabilities.includes(capability));
      if (missingCapabilities.length) throw new Error(`后端缺少必要能力：${missingCapabilities.join("、")}`);
      const [next, logical] = await Promise.all([api.overview(), api.logicalDatasets()]);
      setLogicalDatasets(logical);
      setOverview(next);
      setSelectedId((current) => current && next.datasets.some((item) => item.id === current) ? current : next.datasets[0]?.id ?? "");
      setFatalError("");
      setLoading(false);
    } catch (error) {
      setFatalError(error instanceof Error ? error.message : "无法连接远程引擎");
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    if (!overview) return;
    const updateJob = (job: JobView) => {
      setOverview((current) => current ? {
        ...current,
        jobs: [job, ...current.jobs.filter((item) => item.id !== job.id)].sort(
          (left, right) => new Date(right.created_at).getTime() - new Date(left.created_at).getTime(),
        ),
      } : current);
    };
    return api.subscribeJobs({
      snapshot: (jobs) => setOverview((current) => current ? { ...current, jobs } : current),
      job: updateJob,
      error: (error) => setToast({ kind: "error", message: error.message }),
    });
  }, [overview !== null]);

  useEffect(() => {
    if (!toast) return;
    const timeout = window.setTimeout(() => setToast(null), 4200);
    return () => window.clearTimeout(timeout);
  }, [toast]);

  const selectedDataset = useMemo(
    () => overview?.datasets.find((item) => item.id === selectedId) ?? overview?.datasets[0],
    [overview, selectedId],
  );

  function beginImport() {
    setEditingDataset(undefined);
    setDirectoryPickerOpen(true);
  }

  function applyDataset(dataset: DatasetSummary) {
    setOverview((current) => current ? {
      ...current, datasets: [dataset, ...current.datasets.filter((item) => item.id !== dataset.id)],
    } : current);
    setSelectedId(dataset.id);
  }

  async function saveDataset(input: DatasetImportInput) {
    const { path: _path, names: _names, source_format: _format, check_annotations: _annotations, check_images: _images, ...metadata } = input;
    const dataset = editingDataset
      ? await api.updateDataset(editingDataset.id, metadata)
      : await api.importDataset(input);
    applyDataset(dataset);
    setPage("datasets");
    setToast({ kind: "success", message: editingDataset ? "数据集属性已更新" : `已创建 ${dataset.name}` });
  }

  async function refreshDataset(dataset: DatasetSummary, imagesOnly = false) {
    setDatasetBusy(true);
    try {
      const updated = await (imagesOnly ? api.checkDatasetImages(dataset.id) : api.refreshDataset(dataset.id));
      applyDataset(updated);
      setToast(updated.path_status === "accessible"
        ? { kind: "success", message: imagesOnly ? "图片检查已完成，统计已更新" : "数据集统计已刷新" }
        : { kind: "error", message: updated.path_message });
    } catch (error) {
      setToast({ kind: "error", message: error instanceof Error ? error.message : "刷新失败" });
    } finally {
      setDatasetBusy(false);
    }
  }

  async function deleteDataset() {
    if (!deletingDataset) return;
    setDatasetBusy(true);
    try {
      await api.removeDataset(deletingDataset.id);
      setOverview((current) => current ? {
        ...current, datasets: current.datasets.filter((item) => item.id !== deletingDataset.id),
      } : current);
      setDeletingDataset(null);
      setToast({ kind: "success", message: "记录已删除，源图片与标注已保留" });
    } catch (error) {
      setToast({ kind: "error", message: error instanceof Error ? error.message : "删除失败" });
    } finally {
      setDatasetBusy(false);
    }
  }

  async function saveLogical(input: LogicalDatasetInput) {
    if (logicalDialog?.logical) {
      await api.publishLogicalRevision(logicalDialog.logical.dataset.id, input);
      setLogicalDatasets(await api.logicalDatasets());
    } else {
      const created = await api.createLogicalDataset(input);
      setLogicalDatasets((current) => [created, ...current]);
    }
    setDatasetKind("logical");
    setToast({ kind: "success", message: "逻辑数据集版本已创建，物理快照保持不变" });
  }

  async function cancelJob(job: JobView) {
    try {
      const next = await api.cancelJob(job.id);
      setOverview((current) => current ? { ...current, jobs: current.jobs.map((item) => item.id === next.id ? next : item) } : current);
    } catch (error) {
      setToast({ kind: "error", message: error instanceof Error ? error.message : "任务取消失败" });
    }
  }

  async function openJobOutput(job: JobView) {
    try {
      await downloadJobResult(job.id);
    } catch (error) {
      setToast({ kind: "error", message: error instanceof Error ? error.message : "结果下载失败" });
    }
  }

  if (loading) {
    return <div className="boot-screen"><span className="boot-mark">VW</span><strong>Vision Workbench</strong><small>正在连接数据引擎…</small></div>;
  }

  if (!overview || fatalError) {
    return <div className="engine-error"><AlertTriangle size={34} /><h1>远程引擎连接失败</h1><p>{fatalError}</p><label className="recovery-field"><span>后端 API 地址</span><input value={recoveryConnection.baseUrl} onChange={(event) => setRecoveryConnection((current) => ({ ...current, baseUrl: event.target.value }))} placeholder="https://api.example.com" /></label><label className="recovery-field"><span>访问 Token</span><input type="password" value={recoveryConnection.token} onChange={(event) => setRecoveryConnection((current) => ({ ...current, token: event.target.value }))} placeholder="未启用认证时可留空" /></label><div className="engine-error-actions"><button className="primary-button" onClick={() => void loadOverview()} type="button"><RefreshCw size={17} />重新连接</button><button className="secondary-button" onClick={() => { try { saveEngineConnection(recoveryConnection); window.location.reload(); } catch (error) { setFatalError(error instanceof Error ? error.message : "连接配置无效"); } }} type="button"><Settings size={16} />保存连接设置</button></div></div>;
  }

  return (
    <div className="app-shell">
      <Sidebar page={page} onChange={setPage} />
      <div className="app-content">
        {page === "datasets" ? <nav className="dataset-kind-tabs" aria-label="数据集类型">
          <button className={datasetKind === "physical" ? "active" : ""} type="button" onClick={() => setDatasetKind("physical")}>物理数据集</button>
          <button className={datasetKind === "logical" ? "active" : ""} type="button" onClick={() => setDatasetKind("logical")}>逻辑数据集</button>
        </nav> : null}
        {page === "datasets" && datasetKind === "logical" ? <LogicalDatasetWorkspace datasets={logicalDatasets} physical={overview.datasets}
          onCreate={() => setLogicalDialog({})} onRevision={(logical) => setLogicalDialog({ logical })} /> : null}
        {page === "datasets" && datasetKind === "physical" ? (
          <DatasetWorkspace
            datasets={overview.datasets}
            jobs={overview.jobs}
            selectedId={selectedDataset?.id ?? ""}
            onSelect={setSelectedId}
            busy={datasetBusy}
            onEdit={(dataset) => { setEditingDataset(dataset); setDirectoryPickerOpen(true); }}
            onRefresh={(dataset) => void refreshDataset(dataset)}
            onCheckImages={(dataset) => void refreshDataset(dataset, true)}
            onDelete={setDeletingDataset}
            onImport={() => void beginImport()}
            onOperation={(kind) => {
              if (kind === "split") {
                if (selectedDataset) setLogicalDialog({ initialId: selectedDataset.id });
              } else setOperation(kind);
            }}
            onOpenJobs={() => { setTaskKind("data"); setPage("jobs"); }}
            onSettings={() => setPage("settings")}
            onOpenOutput={openJobOutput}
            onCancelJob={(job) => void cancelJob(job)}
            onError={(message) => setToast({ kind: "error", message })}
          />
        ) : null}
        {page === "overview" ? <OverviewPage datasets={overview.datasets} jobs={overview.jobs} onDatasets={() => setPage("datasets")} onJobs={() => { setTaskKind("data"); setPage("jobs"); }} /> : null}
        {page === "jobs" ? <nav className="dataset-kind-tabs" aria-label="任务类型">
          <button type="button" className={taskKind === "training" ? "active" : ""} onClick={() => setTaskKind("training")}>训练任务</button>
          <button type="button" className={taskKind === "data" ? "active" : ""} onClick={() => setTaskKind("data")}>数据处理任务</button>
        </nav> : null}
        {page === "jobs" && taskKind === "training" ? <TrainingWorkspace datasets={logicalDatasets} /> : null}
        {page === "jobs" && taskKind === "data" ? <JobsPage jobs={overview.jobs} outputAction="download" onOpen={(job) => void openJobOutput(job)} onCancel={(job) => void cancelJob(job)} /> : null}
        {page === "tools" ? <ToolsPage /> : null}
        {page === "settings" ? <SettingsPage engine={overview.engine} /> : null}
      </div>
      <footer className="status-bar">
        <span><i />数据引擎已连接</span>
        <span className="engine-origin">远程引擎：{getEngineConnection().baseUrl || window.location.origin}</span>
        <span>dsetkit {overview.engine.dsetkit_version}</span>
      </footer>
      {operation && selectedDataset ? (
        <OperationDialog
          dataset={selectedDataset}
          operation={operation}
          onClose={() => setOperation(null)}
          onCreated={() => setToast({ kind: "success", message: "任务已创建，可在任务中心查看进度" })}
          onError={(message) => setToast({ kind: "error", message })}
        />
      ) : null}
      {directoryPickerOpen ? <DatasetRecordDialog
        dataset={editingDataset}
        onClose={() => setDirectoryPickerOpen(false)}
        onSave={saveDataset}
      /> : null}
      {logicalDialog ? <LogicalDatasetDialog datasets={overview.datasets} initialId={logicalDialog.initialId} logical={logicalDialog.logical} onClose={() => setLogicalDialog(null)} onSave={saveLogical} /> : null}
      {deletingDataset ? <div className="dialog-backdrop">
        <section className="record-dialog delete-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-title">
          <div className="record-body"><h2 id="delete-title">删除数据集记录</h2><p>确认删除“{deletingDataset.name}”？记录及其划分历史将被删除，源图片与标注文件保留。</p></div>
          <footer className="dialog-footer"><button className="secondary-button" disabled={datasetBusy} onClick={() => setDeletingDataset(null)} type="button">取消</button><button className="primary-button danger-button" disabled={datasetBusy} onClick={() => void deleteDataset()} type="button">确认删除记录</button></footer>
        </section>
      </div> : null}
      {toast ? (
        <div className={`toast ${toast.kind}`} role="status">
          {toast.kind === "success" ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}
          <span>{toast.message}</span>
          <button onClick={() => setToast(null)} aria-label="关闭通知" type="button"><X size={16} /></button>
        </div>
      ) : null}
    </div>
  );
}
