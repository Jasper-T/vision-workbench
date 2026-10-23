import { useEffect, useState } from "react";
import { Import, Settings } from "lucide-react";
import { api } from "../api/client";
import type { DatasetSummary, JobView, SampleView } from "../types";
import { DatasetBrowser } from "./DatasetBrowser";
import { DatasetInspector, type OperationKind } from "./DatasetInspector";
import { JobsTable } from "./JobsTable";
import { PreviewCanvas } from "./PreviewCanvas";

interface DatasetWorkspaceProps {
  datasets: DatasetSummary[];
  jobs: JobView[];
  selectedId: string;
  onSelect: (id: string) => void;
  onImport: () => void;
  onEdit: (dataset: DatasetSummary) => void;
  onRefresh: (dataset: DatasetSummary) => void;
  onCheckImages: (dataset: DatasetSummary) => void;
  onDelete: (dataset: DatasetSummary) => void;
  busy: boolean;
  onOperation: (operation: OperationKind) => void;
  onOpenJobs: () => void;
  onSettings: () => void;
  onOpenOutput: (job: JobView) => void;
  onCancelJob: (job: JobView) => void;
  onError: (message: string) => void;
}

export function DatasetWorkspace(props: DatasetWorkspaceProps) {
  const dataset = props.datasets.find((item) => item.id === props.selectedId) ?? props.datasets[0];
  const [sample, setSample] = useState<SampleView | null>(dataset?.preview ?? null);
  const [zoom, setZoom] = useState(100);

  useEffect(() => {
    setSample(dataset?.preview ?? null);
    setZoom(100);
  }, [dataset]);

  async function moveSample(delta: number) {
    if (!dataset || !sample) return;
    const next = Math.max(0, Math.min(dataset.image_count - 1, sample.index + delta));
    if (dataset.is_demo) {
      setSample({ ...sample, index: next });
      return;
    }
    try {
      setSample(await api.sample(dataset.id, next));
    } catch (error) {
      props.onError(error instanceof Error ? error.message : "样本加载失败");
    }
  }

  return (
    <main className="workspace-page">
      <header className="workspace-header">
        <h1>数据集工作台</h1>
        <div className="workspace-header-actions">
          <label className="dataset-selector">
            <select value={dataset?.id ?? ""} onChange={(event) => props.onSelect(event.target.value)}>
              {props.datasets.map((item) => <option value={item.id} key={item.id}>{item.name} · {item.version}</option>)}
            </select>
          </label>
          <button className="primary-button import-button" onClick={props.onImport} type="button"><Import size={17} />新建数据集</button>
          <button className="icon-button large-icon-button settings-button" onClick={props.onSettings} aria-label="打开设置" title="设置" type="button"><Settings size={19} /></button>
        </div>
      </header>
      <div className="workspace-grid">
        <DatasetBrowser datasets={props.datasets} selectedId={dataset?.id ?? ""} onSelect={props.onSelect} onImport={props.onImport} />
        <PreviewCanvas sample={sample} total={dataset?.image_count ?? 0} zoom={zoom} onZoom={setZoom} onPrevious={() => moveSample(-1)} onNext={() => moveSample(1)} />
        {dataset ? <DatasetInspector dataset={dataset} onOperation={props.onOperation} busy={props.busy}
          onEdit={() => props.onEdit(dataset)} onRefresh={() => props.onRefresh(dataset)} onCheckImages={() => props.onCheckImages(dataset)} onDelete={() => props.onDelete(dataset)}
        /> : <aside className="panel-frame empty-record"><h2>尚无数据集</h2><p>新建记录并选择后端挂载目录。</p></aside>}
      </div>
      <section className="recent-jobs panel-frame">
        <div className="section-heading"><h2>最近任务</h2><button className="text-action" onClick={props.onOpenJobs} type="button">查看全部</button></div>
        <JobsTable compact jobs={props.jobs} outputAction="download" onOpen={props.onOpenOutput} onCancel={props.onCancelJob} />
      </section>
    </main>
  );
}
