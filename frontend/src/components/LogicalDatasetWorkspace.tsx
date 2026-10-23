import { useEffect, useState } from "react";
import { Plus, Layers3 } from "lucide-react";
import { api } from "../api/client";
import type { DatasetSummary, LogicalDatasetView, LogicalRevision } from "../types";

interface Props {
  datasets: LogicalDatasetView[];
  physical: DatasetSummary[];
  onCreate: () => void;
  onRevision: (logical: LogicalDatasetView) => void;
}

export function LogicalDatasetWorkspace({ datasets, physical, onCreate, onRevision }: Props) {
  const [selectedId, setSelectedId] = useState("");
  const logical = datasets.find((item) => item.dataset.id === selectedId) ?? datasets[0];
  const [history, setHistory] = useState<LogicalRevision[]>([]);
  const [revisionId, setRevisionId] = useState("");
  const [error, setError] = useState("");
  const revision = history.find((item) => item.id === revisionId) ?? logical?.revision;

  useEffect(() => {
    let active = true;
    setHistory([]);
    setRevisionId("");
    setError("");
    if (logical) void api.logicalRevisions(logical.dataset.id).then((revisions) => {
      if (active) setHistory(revisions);
    }).catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : "版本读取失败"); });
    return () => { active = false; };
  }, [logical?.dataset.id, logical?.revision.id]);

  async function download(name: string) {
    if (!logical || !revision) return;
    try {
      const root = `/api/v2/logical-datasets/${logical.dataset.id}/revisions/${revision.id}`;
      const blob = await api.fetchAsset(`${root}/members/${name}`);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${name}.txt`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "下载失败");
    }
  }

  return <main className="workspace-page logical-workspace">
    <header className="workspace-header"><h1>逻辑数据集</h1><button className="primary-button" type="button" onClick={onCreate}><Plus size={17} />创建逻辑数据集</button></header>
    <p className="logical-intro">从固定物理快照组合图片，每个逻辑版本独立保存最终划分，源图片不会被复制。</p>
    <div className="logical-grid">
      <section className="panel-frame logical-list" aria-label="逻辑数据集列表"><div className="section-heading"><h2>逻辑数据集列表</h2><small>{datasets.length} 个</small></div>
        {datasets.map((item) => <button key={item.dataset.id} className={logical?.dataset.id === item.dataset.id ? "dataset-row selected" : "dataset-row"} onClick={() => setSelectedId(item.dataset.id)} type="button"><Layers3 size={22} /><span className="dataset-row-copy"><strong>{item.dataset.display_name}</strong><small>{item.dataset.version} · revision {item.revision.revision_number}</small><small>{Object.values(item.revision.counts).reduce((sum, value) => sum + value, 0)} 张 · {item.revision.dataset_ids.length} 个物理来源</small></span></button>)}
        {!datasets.length ? <p className="empty-datasets">尚无逻辑数据集</p> : null}
      </section>
      {logical && revision ? <section className="panel-frame logical-detail">
        <div className="section-heading"><h2>{logical.dataset.display_name}</h2><button className="secondary-button" type="button" onClick={() => onRevision(logical)}>创建新版本</button></div>
        <div className="logical-detail-body">
          <label className="logical-version-label">查看版本<select aria-label="查看版本" value={revision.id} onChange={(event) => setRevisionId(event.target.value)}>{(history.length ? history : [logical.revision]).map((item) => <option key={item.id} value={item.id}>revision {item.revision_number} · {new Date(item.created_at).toLocaleString()}</option>)}</select></label>
          <div className="logical-counts">{([['all', Object.values(revision.counts).reduce((sum, value) => sum + value, 0)], ...Object.entries(revision.counts)] as [string, number][]).map(([key, count]) => <div key={key}><small>{({ all: "总数", train: "训练集", val: "验证集", test: "测试集" })[key as "all"]}</small><strong>{count.toLocaleString()}</strong></div>)}</div>
          <dl className="logical-facts"><div><dt>数据集版本</dt><dd>{logical.dataset.version}</dd></div><div><dt>划分方式</dt><dd>{({ native: "沿用原生划分", random: "随机划分", from_splits: "已有划分组合" })[revision.mode]}</dd></div><div><dt>随机种子</dt><dd>{revision.seed ?? "不适用"}</dd></div>{revision.rates ? <div><dt>设定比例</dt><dd>{[revision.rates.train, revision.rates.val, revision.rates.test].map((value) => `${Number((value * 100).toFixed(4))}%`).join(" / ")}</dd></div> : null}<div><dt>类别</dt><dd>{revision.classes.join(", ")}</dd></div><div><dt>版本 ID</dt><dd>{revision.id}</dd></div></dl>
          <h3>引用的物理快照</h3><div className="logical-references">{revision.sources.map((source, index) => <div key={`${source.dataset_id}-${index}`}><strong>{physical.find((item) => item.id === source.dataset_id)?.name ?? source.dataset_id}</strong><small>{source.snapshot_id}</small></div>)}</div>
          {revision.description ? <p className="record-hint">{revision.description}</p> : null}
          <h3>下载版本清单</h3><div className="logical-downloads">{["all", "train", "val", "test"].map((name) => <button className="secondary-button" type="button" key={name} onClick={() => void download(name)}>{`${name}.txt`}</button>)}</div>
          <p className="record-hint">清单与版本固定；创建任务和启动前会校验有效成员。文件内容校验为可选项，取决于所引用快照的设置。</p>
        </div>
      </section> : <section className="panel-frame empty-record"><h2>创建第一个逻辑数据集</h2><p>选择物理数据集，设置划分比例和随机种子。</p></section>}
    </div>{error ? <p className="record-error" role="alert">{error}</p> : null}
  </main>;
}
