import { useEffect, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { LogicalDatasetView, TrainingArtifact, TrainingOptions, TrainingStatus, TrainingTask, TrainingTaskInput } from "../types";
import { TrainingTaskDialog } from "./TrainingTaskDialog";

const STATUS: Record<TrainingStatus, string> = { queued: "等待中", allocating: "分配资源", starting: "启动中", running: "训练中", completed: "已完成", failed: "失败", cancelling: "取消中", cancelled: "已取消", interrupted: "已中断" };
const CANCELLABLE: TrainingStatus[] = ["queued", "allocating", "starting", "running"];

export function TrainingWorkspace({ datasets }: { datasets: LogicalDatasetView[] }) {
  const [tasks, setTasks] = useState<TrainingTask[]>([]);
  const [options, setOptions] = useState<TrainingOptions | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const task = tasks.find((item) => item.id === selectedId) ?? tasks[0];
  const [logs, setLogs] = useState<string[]>([]);
  const [artifacts, setArtifacts] = useState<TrainingArtifact[]>([]);
  const [metrics, setMetrics] = useState<Record<string, number | string | null>>({});
  const [detailError, setDetailError] = useState("");

  useEffect(() => {
    let active = true;
    let refreshing = false;
    async function refresh() {
      if (refreshing || document.hidden) return;
      refreshing = true;
      try {
        const [next, configuration] = await Promise.all([api.trainingTasks(), api.trainingOptions()]);
        if (active) { setTasks(next); setOptions(configuration); setError(""); }
      } catch (reason) { if (active) setError(reason instanceof Error ? reason.message : "任务读取失败"); }
      finally { refreshing = false; if (active) setLoading(false); }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    let active = true;
    let refreshing = false;
    setLogs([]); setArtifacts([]); setMetrics({}); setDetailError("");
    async function refresh() {
      if (!task || refreshing || document.hidden) return;
      refreshing = true;
      try {
        const [nextLogs, nextArtifacts] = await Promise.all([api.trainingLogs(task.id), api.trainingArtifacts(task.id)]);
        let nextMetrics: Record<string, number | string | null> = {};
        if (nextArtifacts.some((item) => item.path === "results.csv")) {
          const result = await api.trainingMetrics(task.id);
          nextMetrics = Object.fromEntries(Object.entries(result.series).map(([name, values]) => [name, values.at(-1) ?? null]));
        }
        if (active) { setLogs(nextLogs.lines); setArtifacts(nextArtifacts); setMetrics(nextMetrics); setDetailError(""); }
      } catch (reason) { if (active) setDetailError(reason instanceof Error ? reason.message : "结果读取失败"); }
      finally { refreshing = false; }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [task?.id]);

  async function create(input: TrainingTaskInput) {
    const created = await api.createTrainingTask(input);
    setTasks((current) => [created, ...current.filter((item) => item.id !== created.id)]);
    setSelectedId(created.id);
  }

  async function cancel() {
    if (!task) return;
    setBusy(true); setError("");
    try {
      const cancelled = await api.cancelTrainingTask(task.id);
      setTasks((current) => current.map((item) => item.id === cancelled.id ? cancelled : item));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "取消失败"); }
    finally { setBusy(false); }
  }

  async function download(url: string, filename: string) {
    setError("");
    try {
      const blob = await api.fetchAsset(url);
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = objectUrl; anchor.download = filename; anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "下载失败"); }
  }

  return <main className="workspace-page training-workspace">
    <header className="workspace-header"><h1>训练任务</h1><button className="primary-button" disabled={!options} type="button" onClick={() => setCreating(true)}><Plus size={17} />创建训练任务</button></header>
    <p className="logical-intro">选择一个或多个固定虚拟版本。任务独立保存输入清单、模型、训练参数与资源配置。状态每 3 秒刷新。</p>
    {error ? <p className="record-error" role="alert">{error}</p> : null}
    <div className="logical-grid">
      <section className="panel-frame training-list" aria-label="训练任务列表"><div className="section-heading"><h2>训练任务列表</h2><small>{tasks.length} 个</small></div>
        {tasks.map((item) => <button className={task?.id === item.id ? "dataset-row selected" : "dataset-row"} key={item.id} type="button" onClick={() => setSelectedId(item.id)}><RefreshCw size={19} className={item.status === "running" ? "spin" : ""} /><span className="dataset-row-copy"><strong>{item.name}</strong><small>{STATUS[item.status]} · {item.data_sources.length} 个虚拟版本</small><small>{item.input_counts.all} 张 · {item.model_id}</small></span></button>)}
        {!tasks.length ? <p className="empty-datasets">{loading ? "正在读取任务…" : "尚无训练任务"}</p> : null}
      </section>
      {task ? <section className="panel-frame training-detail" aria-label="训练任务详情">
        <div className="section-heading"><h2>{task.name}</h2><span className={`training-state ${task.status}`}>{STATUS[task.status]}</span></div>
        <div className="logical-detail-body">
          <div className="training-task-actions">{CANCELLABLE.includes(task.status) ? <button className="secondary-button" type="button" disabled={busy} onClick={() => void cancel()}>取消训练任务</button> : null}<button className="secondary-button" disabled={["queued", "allocating", "starting", "running", "cancelling"].includes(task.status)} type="button" onClick={() => void download(`/api/v2/training/tasks/${task.id}/download`, `${task.folder_name}.zip`)}>下载任务结果</button></div>
          {task.error ? <p className="record-error">{task.error}</p> : <p className="record-hint">{task.queue_message}</p>}
          <div className="logical-counts">{Object.entries(task.input_counts).map(([key, count]) => <div key={key}><small>{({ all: "总数", train: "训练集", val: "验证集", test: "测试集" })[key as "all"]}</small><strong>{count.toLocaleString()}</strong></div>)}</div>
          <dl className="logical-facts"><div><dt>模型</dt><dd>{task.model_id}</dd></div><div><dt>资源</dt><dd>{task.resource_request.gpu_count === 0 ? "CPU" : task.resource_assignment ? `GPU ${task.resource_assignment.gpu_ids.join(", ")}` : task.resource_request.allocation === "manual" ? `GPU ${task.resource_request.gpu_ids.join(", ")}（等待）` : `${task.resource_request.gpu_count} 张 GPU（自动）`}</dd></div><div><dt>类别</dt><dd>{task.classes.join(", ")}</dd></div><div><dt>创建时间</dt><dd>{new Date(task.created_at).toLocaleString()}</dd></div><div><dt>任务 ID</dt><dd>{task.id}</dd></div></dl>
          <h3>所选虚拟版本</h3><div className="logical-references">{task.data_sources.map((source) => <div key={source.revision_id}><strong>{source.name} · {source.version} · revision {source.revision_number}</strong><small>{source.revision_id}</small></div>)}</div>
          <h3>训练参数</h3><dl className="logical-facts training-parameters">{Object.entries(task.parameters).map(([key, value]) => <div key={key}><dt>{({ epochs: "训练轮数", batch: "批大小", imgsz: "输入尺寸", workers: "数据加载进程", seed: "训练随机种子", lr0: "初始学习率", fliplr: "水平翻转概率", mosaic: "Mosaic 概率" })[key as "epochs"] ?? key}</dt><dd>{typeof value === "object" ? JSON.stringify(value) : String(value)}</dd></div>)}</dl>
          <h3>任务输入快照</h3><div className="logical-downloads">{["all.txt", "train.txt", "val.txt", "test.txt", "data.yaml", "data-sources.json"].map((name) => <button className="secondary-button" key={name} type="button" onClick={() => void download(`/api/v2/training/tasks/${task.id}/inputs/${name}`, name)}>{name}</button>)}</div>
          <h3>训练指标（最新一行）</h3>{Object.keys(metrics).length ? <dl className="logical-facts">{Object.entries(metrics).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value ?? "—"}</dd></div>)}</dl> : <p className="record-hint">训练尚未生成指标。</p>}
          <h3>训练产物</h3>{artifacts.length ? <div className="training-artifacts">{artifacts.map((artifact) => <button className="secondary-button" key={artifact.path} type="button" onClick={() => void download(`/api/v2/training/tasks/${task.id}/artifacts/${artifact.path.split("/").map(encodeURIComponent).join("/")}`, artifact.name)}>{artifact.path} · {Math.ceil(artifact.size / 1024)} KB</button>)}</div> : <p className="record-hint">暂无训练产物。</p>}
          <h3>最近日志</h3><pre className="training-logs" aria-label="训练日志">{logs.length ? logs.join("\n") : "暂无训练日志"}</pre>
          {detailError ? <p className="record-error" role="alert">{detailError}</p> : null}
        </div>
      </section> : <section className="panel-frame empty-record"><h2>创建第一个训练任务</h2><p>先选择已创建的虚拟数据集版本，再配置模型与训练参数。</p></section>}
    </div>
    {creating && options ? <TrainingTaskDialog datasets={datasets} options={options} onClose={() => setCreating(false)} onSave={create} /> : null}
  </main>;
}
