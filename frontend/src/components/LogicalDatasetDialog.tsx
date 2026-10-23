import { useState, type FormEvent } from "react";
import { X } from "lucide-react";
import type { DatasetSummary, LogicalDatasetInput, LogicalDatasetView } from "../types";

interface Props {
  datasets: DatasetSummary[];
  initialId?: string;
  logical?: LogicalDatasetView;
  onClose: () => void;
  onSave: (input: LogicalDatasetInput) => Promise<void>;
}

export function LogicalDatasetDialog({ datasets, initialId, logical, onClose, onSave }: Props) {
  const eligible = datasets.filter((dataset) => dataset.snapshot_id && dataset.path_status === "accessible" && dataset.source_format !== null && dataset.classes.length > 0);
  const [selected, setSelected] = useState<string[]>(() => logical
    ? logical.revision.dataset_ids.filter((id) => eligible.some((dataset) => dataset.id === id))
    : initialId ? [initialId] : []);
  const [name, setName] = useState(logical?.dataset.display_name ?? "");
  const [version, setVersion] = useState(logical?.dataset.version ?? "v1.0");
  const [description, setDescription] = useState("");
  const [mode, setMode] = useState<"native" | "random">(() => logical ? logical.revision.mode === "native" ? "native" : "random" : initialId && eligible.find((dataset) => dataset.id === initialId)?.is_native_split ? "native" : "random");
  const [train, setTrain] = useState((logical?.revision.rates?.train ?? 0.8) * 100);
  const [val, setVal] = useState((logical?.revision.rates?.val ?? 0.15) * 100);
  const [test, setTest] = useState((logical?.revision.rates?.test ?? 0.05) * 100);
  const [seed, setSeed] = useState(logical?.revision.seed ?? 22);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const canUseNative = selected.length > 0 && selected.every((id) => eligible.find((dataset) => dataset.id === id)?.is_native_split);
  const actualMode = mode === "native" && canUseNative ? "native" : "random";
  const ratesValid = [train, val, test].every(Number.isFinite) && train > 0 && val >= 0 && test >= 0 && Math.abs(train + val + test - 100) < 1e-6;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSaving(true);
    try {
      await onSave({ name: name.trim(), version: version.trim(), description,
        sources: selected.map((id) => ({ dataset_id: id, snapshot_id: eligible.find((dataset) => dataset.id === id)!.snapshot_id! })),
        mode: actualMode, rates: { train: train / 100, val: val / 100, test: test / 100 }, seed });
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "创建失败");
    } finally {
      setSaving(false);
    }
  }

  return <div className="dialog-backdrop" onMouseDown={() => !saving && onClose()}>
    <form className="record-dialog" role="dialog" aria-modal="true" aria-labelledby="logical-title" onSubmit={(event) => void submit(event)} onMouseDown={(event) => event.stopPropagation()}>
      <header className="dialog-header"><div><div><h2 id="logical-title">{logical ? "创建逻辑数据集新版本" : "创建逻辑数据集"}</h2><p>引用固定物理快照，独立保存图片清单</p></div></div><button className="icon-button" disabled={saving} onClick={onClose} aria-label="关闭" type="button"><X size={19} /></button></header>
      <div className="record-body"><fieldset disabled={saving}>
        <div className="record-fields"><label>名称<input required maxLength={120} readOnly={!!logical} value={name} onChange={(event) => setName(event.target.value)} /></label><label>版本<input required readOnly={!!logical} maxLength={80} value={logical ? `${version} / revision ${logical.revision.revision_number + 1}` : version} onChange={(event) => setVersion(event.target.value)} /></label></div>
        <h3 className="logical-form-heading">1. 选择物理数据集</h3>
        <p className="record-hint">可多选进行混搭，类别 ID、名称和顺序必须一致。每个来源固定引用当前扫描快照。</p>
        <div className="logical-source-list">{eligible.map((dataset) => <label key={dataset.id} className="logical-source">
          <input type="checkbox" checked={selected.includes(dataset.id)} onChange={(event) => {
            const next = event.target.checked ? [...selected, dataset.id] : selected.filter((id) => id !== dataset.id);
            setSelected(next);
            if (!selected.length && next.length && next.every((id) => eligible.find((item) => item.id === id)?.is_native_split)) setMode("native");
          }} />
          <span><strong>{dataset.name} · {dataset.version}</strong><small>{dataset.image_count} 张 · {dataset.is_native_split ? "原生已划分" : "未划分"}</small><small>快照 {dataset.snapshot_id}</small></span>
        </label>)}{!eligible.length ? <p className="record-hint">暂无可用的已标注物理数据集，请先登记并完成扫描。</p> : null}</div>
        <h3 className="logical-form-heading">2. 设置划分</h3>
        <label>划分方式<select aria-label="划分方式" value={actualMode} onChange={(event) => setMode(event.target.value as "native" | "random")}><option value="random">重新随机划分</option><option value="native" disabled={!canUseNative}>沿用原生划分</option></select></label>
        {actualMode === "random" ? <><div className="logical-rates">
          <label>训练集 (%)<input type="number" required min="0.01" max="100" step="any" value={train} onChange={(event) => setTrain(Number(event.target.value))} /></label>
          <label>验证集 (%)<input type="number" required min="0" max="99.99" step="any" value={val} onChange={(event) => setVal(Number(event.target.value))} /></label>
          <label>测试集 (%)<input type="number" required min="0" max="99.99" step="any" value={test} onChange={(event) => setTest(Number(event.target.value))} /></label>
        </div><p className={ratesValid ? "record-hint" : "record-error"}>比例合计 {Number((train + val + test).toFixed(4))}%，需等于 100%。图片数量按整数分配，训练集与验证集须非空。</p>
        <h3 className="logical-form-heading">3. 随机种子</h3><label>随机种子<input type="number" required step="1" value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></label></> : <p className="record-hint">保留各来源的原生 train / val / test。未归入原生划分的图片不会自动加入；跨集合重复图片会报错。</p>}
        <label className="logical-form-description">版本说明<textarea rows={2} value={description} onChange={(event) => setDescription(event.target.value)} /></label>
      </fieldset>{error ? <p className="record-error" role="alert">{error}</p> : null}</div>
      <footer className="dialog-footer"><button className="secondary-button" disabled={saving} onClick={onClose} type="button">取消</button><button className="primary-button" disabled={saving || !selected.length || (actualMode === "random" && (!ratesValid || !Number.isInteger(seed)))} type="submit">{saving ? "正在创建…" : logical ? "创建新版本" : "创建逻辑数据集"}</button></footer>
    </form>
  </div>;
}
