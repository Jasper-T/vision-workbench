import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, Settings, X } from "lucide-react";
import { api, downloadJobResult, getEngineConnection, saveEngineConnection } from "./api/client";
import { DatasetWorkspace } from "./components/DatasetWorkspace";
import type { OperationKind } from "./components/DatasetInspector";
import { OperationDialog } from "./components/OperationDialog";
import { ServerDirectoryDialog } from "./components/ServerDirectoryDialog";
import { JobsPage, OverviewPage, SettingsPage, ToolsPage } from "./components/SecondaryPages";
import { Sidebar, type PageId } from "./components/Sidebar";
import type { DatasetImportInput, JobView, Overview } from "./types";

export default function App() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [page, setPage] = useState<PageId>("datasets");
  const [selectedId, setSelectedId] = useState("");
  const [operation, setOperation] = useState<OperationKind | null>(null);
  const [loading, setLoading] = useState(true);
  const [importing, setImporting] = useState(false);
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
      const next = await api.overview();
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

  async function beginImport() {
    setDirectoryPickerOpen(true);
  }

  async function importDataset(input: DatasetImportInput) {
    setImporting(true);
    try {
      const dataset = await api.importDataset(input);
      await loadOverview();
      setSelectedId(dataset.id);
      setPage("datasets");
      setToast({ kind: "success", message: `已导入 ${dataset.name}` });
    } catch (error) {
      setToast({ kind: "error", message: error instanceof Error ? error.message : "数据集导入失败" });
    } finally {
      setImporting(false);
    }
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
        {page === "datasets" ? (
          <DatasetWorkspace
            datasets={overview.datasets}
            jobs={overview.jobs}
            selectedId={selectedDataset?.id ?? ""}
            onSelect={setSelectedId}
            onImport={() => void beginImport()}
            onOperation={setOperation}
            onOpenJobs={() => setPage("jobs")}
            onSettings={() => setPage("settings")}
            onOpenOutput={openJobOutput}
            onCancelJob={(job) => void cancelJob(job)}
            onError={(message) => setToast({ kind: "error", message })}
          />
        ) : null}
        {page === "overview" ? <OverviewPage datasets={overview.datasets} jobs={overview.jobs} onDatasets={() => setPage("datasets")} onJobs={() => setPage("jobs")} /> : null}
        {page === "jobs" ? <JobsPage jobs={overview.jobs} outputAction="download" onOpen={(job) => void openJobOutput(job)} onCancel={(job) => void cancelJob(job)} /> : null}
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
      {directoryPickerOpen ? (
        <ServerDirectoryDialog
          onClose={() => setDirectoryPickerOpen(false)}
          onSelect={(input) => {
            setDirectoryPickerOpen(false);
            void importDataset(input);
          }}
        />
      ) : null}
      {toast ? (
        <div className={`toast ${toast.kind}`} role="status">
          {toast.kind === "success" ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}
          <span>{toast.message}</span>
          <button onClick={() => setToast(null)} aria-label="关闭通知" type="button"><X size={16} /></button>
        </div>
      ) : null}
      {importing ? <div className="busy-overlay"><RefreshCw className="spin" /><strong>正在索引数据集</strong><small>正在读取远程后端目录中的图片和标注</small></div> : null}
    </div>
  );
}
