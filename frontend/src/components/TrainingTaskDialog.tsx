import { useEffect, useState, type FormEvent } from "react";
import { X } from "lucide-react";
import { api } from "../api/client";
import type { LogicalDatasetView, LogicalRevision, TrainingOptions, TrainingTaskInput } from "../types";

interface Props {
  datasets: LogicalDatasetView[];
  options: TrainingOptions;
  onClose: () => void;
  onSave: (input: TrainingTaskInput) => Promise<void>;
}

export function TrainingTaskDialog({ datasets, options, onClose, onSave }: Props) {
  const [versions, setVersions] = useState<Record<string, LogicalRevision[]>>({});
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [model, setModel] = useState(options.models[0]?.id ?? "");
  const [epochs, setEpochs] = useState(100);
  const [batch, setBatch] = useState(16);
  const [imgsz, setImgsz] = useState(640);
  const [workers, setWorkers] = useState(4);
  const [seed, setSeed] = useState(0);
  const [lr, setLr] = useState(0.01);
  const [fliplr, setFliplr] = useState(0.5);
  const [mosaic, setMosaic] = useState(1);
  const [device, setDevice] = useState("auto");
  const [gpuCount, setGpuCount] = useState(1);
  const [gpuIds, setGpuIds] = useState<number[]>([]);
  const [advanced, setAdvanced] = useState("{}");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all(datasets.map(async (dataset) => [dataset.dataset.id, await api.logicalRevisions(dataset.dataset.id)] as const))
      .then((values) => { if (active) setVersions(Object.fromEntries(values)); })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : "版本加载失败"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [datasets]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSaving(true);
    try {
      const extra: unknown = JSON.parse(advanced);
      if (!extra || Array.isArray(extra) || typeof extra !== "object") throw new Error("高级参数必须是 JSON 对象");
      const configured = { epochs, batch, imgsz, workers, seed, lr0: lr, fliplr, mosaic };
      if (Object.keys(extra).some((key) => key in configured)) throw new Error("高级参数与上方表单重复，请在对应表单修改");
      await onSave({ name: name.trim(), model_id: model.trim(), logical_revision_ids: Object.values(selected),
        parameters: { ...extra, ...configured }, resource_request: {
          allocation: device === "manual" ? "manual" : "auto", gpu_count: device === "cpu" ? 0 : device === "manual" ? gpuIds.length : gpuCount,
          gpu_ids: device === "manual" ? gpuIds : [], exclusive_gpu: true,
        } });
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "创建训练任务失败");
    } finally {
      setSaving(false);
    }
  }

  return <div className="dialog-backdrop" onMouseDown={() => !saving && onClose()}>
    <form className="record-dialog training-dialog" role="dialog" aria-modal="true" aria-labelledby="training-dialog-title" onSubmit={(event) => void submit(event)} onMouseDown={(event) => event.stopPropagation()}>
      <header className="dialog-header"><div><div><h2 id="training-dialog-title">创建训练任务</h2><p>选择固定虚拟版本，训练配置与任务一起保存</p></div></div><button className="icon-button" disabled={saving} onClick={onClose} type="button" aria-label="关闭"><X size={19} /></button></header>
      <div className="record-body"><fieldset disabled={saving}>
        <div className="record-fields"><label>任务名称<input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></label><label>模型<input aria-label="模型" required list="training-models" value={model} onChange={(event) => setModel(event.target.value)} placeholder="如 yolo11n.pt" /><datalist id="training-models">{options.models.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</datalist></label></div>
        <p className="record-hint">模型可选择后端已有权重，或填写模型根目录下的相对路径、已发布的模型版本 ID。</p>
        <h3 className="logical-form-heading">选择虚拟数据集版本</h3>
        <p className="record-hint">可多选。分别合并 train / val / test，保留原划分；同集合按路径去重，跨集合重复则报错。</p>
        {loading ? <p className="record-hint">正在加载版本…</p> : <div className="logical-source-list">{datasets.map((item) => <div className="training-source" key={item.dataset.id}>
          <label><input type="checkbox" checked={!!selected[item.dataset.id]} onChange={(event) => setSelected((current) => {
            const next = { ...current };
            if (event.target.checked) next[item.dataset.id] = item.revision.id;
            else delete next[item.dataset.id];
            return next;
          })} /><span><strong>{item.dataset.display_name}</strong><small>{item.dataset.version}</small></span></label>
          <select aria-label={`${item.dataset.display_name} 的版本`} disabled={!selected[item.dataset.id]} value={selected[item.dataset.id] ?? item.revision.id} onChange={(event) => setSelected((current) => ({ ...current, [item.dataset.id]: event.target.value }))}>{(versions[item.dataset.id] ?? [item.revision]).map((revision) => <option key={revision.id} value={revision.id}>revision {revision.revision_number} · {Object.values(revision.counts).reduce((sum, count) => sum + count, 0)} 张</option>)}</select>
        </div>)}{!datasets.length ? <p className="record-hint">尚无虚拟数据集，请先在数据集模块创建。</p> : null}</div>}
        <h3 className="logical-form-heading">训练参数</h3>
        <div className="record-fields training-parameter-fields">
          <label>训练轮数<input required type="number" min="1" step="1" value={epochs} onChange={(event) => setEpochs(Number(event.target.value))} /></label>
          <label>批大小<input required type="number" min="1" step="1" value={batch} onChange={(event) => setBatch(Number(event.target.value))} /></label>
          <label>输入尺寸<input required type="number" min="32" step="1" value={imgsz} onChange={(event) => setImgsz(Number(event.target.value))} /></label>
          <label>数据加载进程<input required type="number" min="0" step="1" value={workers} onChange={(event) => setWorkers(Number(event.target.value))} /></label>
          <label>训练随机种子<input required type="number" step="1" value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></label>
          <label>初始学习率<input required type="number" min="0.00000001" step="any" value={lr} onChange={(event) => setLr(Number(event.target.value))} /></label>
          <label>水平翻转概率<input required type="number" min="0" max="1" step="any" value={fliplr} onChange={(event) => setFliplr(Number(event.target.value))} /></label>
          <label>Mosaic 概率<input required type="number" min="0" max="1" step="any" value={mosaic} onChange={(event) => setMosaic(Number(event.target.value))} /></label>
        </div><p className="record-hint">训练随机种子只控制训练过程，不改变所选虚拟版本的图片划分。</p>
        <h3 className="logical-form-heading">计算资源</h3>
        <label>分配方式<select aria-label="分配方式" value={device} onChange={(event) => setDevice(event.target.value)}><option value="auto">自动分配 GPU</option><option value="manual" disabled={!options.resources.gpus.length}>手动选择 GPU</option><option value="cpu">CPU</option></select></label>
        {device === "auto" ? <label className="training-gpu-count">GPU 数量<input type="number" required min="1" step="1" value={gpuCount} onChange={(event) => setGpuCount(Number(event.target.value))} /></label> : null}
        {device === "manual" ? <div className="training-gpus">{options.resources.gpus.map((gpu) => <label key={gpu.id}><input type="checkbox" checked={gpuIds.includes(gpu.id)} onChange={(event) => setGpuIds((current) => event.target.checked ? [...current, gpu.id] : current.filter((id) => id !== gpu.id))} />GPU {gpu.id} · {gpu.name} · 空闲 {Math.round(gpu.free_memory_mb / 1024)} GB</label>)}</div> : null}
        {!options.resources.gpus.length && device === "auto" ? <p className="record-hint">当前没有可见 GPU，提交后会等待资源；也可选择 CPU。</p> : null}
        <details className="training-advanced"><summary>高级训练参数</summary><p className="record-hint">使用 JSON 对象填写额外参数，例如 {`{"optimizer":"AdamW","patience":30}`}。</p><label>高级参数<textarea aria-label="高级参数" rows={4} value={advanced} onChange={(event) => setAdvanced(event.target.value)} spellCheck={false} /></label></details>
      </fieldset>{error ? <p className="record-error" role="alert">{error}</p> : null}</div>
      <footer className="dialog-footer"><button className="secondary-button" type="button" disabled={saving} onClick={onClose}>取消</button><button className="primary-button" type="submit" disabled={saving || loading || !Object.keys(selected).length || (device === "manual" && !gpuIds.length)}>{saving ? "正在创建…" : "提交训练任务"}</button></footer>
    </form>
  </div>;
}
