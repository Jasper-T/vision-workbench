import { useMemo, useState } from "react";
import { Database, Folder, MoreVertical, Plus, Search } from "lucide-react";
import type { DatasetSummary } from "../types";

const ANNOTATION_LABELS = {
  annotated: "已标注",
  partially_annotated: "部分标注",
  unannotated: "未标注",
} as const;

const COMPOSITION_LABELS = {
  positive_only: "仅正样本",
  negative_only: "仅负样本",
  mixed: "正负混合",
} as const;

interface DatasetBrowserProps {
  datasets: DatasetSummary[];
  selectedId: string;
  onSelect: (id: string) => void;
  onImport: () => void;
}

export function DatasetBrowser({ datasets, selectedId, onSelect, onImport }: DatasetBrowserProps) {
  const [query, setQuery] = useState("");
  const visibleDatasets = useMemo(() => {
    const normalized = query.trim().toLocaleLowerCase();
    return normalized
      ? datasets.filter((dataset) => [dataset.name, dataset.version, ...dataset.tags].join(" ").toLocaleLowerCase().includes(normalized))
      : datasets;
  }, [datasets, query]);

  return (
    <section className="dataset-browser panel-frame" aria-label="数据集列表">
      <div className="section-heading compact-heading">
        <h2>数据集列表</h2>
        <button className="text-action" onClick={onImport} type="button">
          <Plus size={15} /> 新建数据集
        </button>
      </div>
      <label className="search-field">
        <Search size={16} />
        <input aria-label="搜索数据集" placeholder="搜索数据集" value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>
      <div className="dataset-list">
        {visibleDatasets.map((dataset) => (
          <button
            className={selectedId === dataset.id ? "dataset-row selected" : "dataset-row"}
            key={dataset.id}
            onClick={() => onSelect(dataset.id)}
            type="button"
          >
            <span className="dataset-icon">
              {dataset.is_demo ? <Database size={20} /> : <Folder size={20} />}
            </span>
            <span className="dataset-row-copy">
              <strong>{dataset.name} <em>{dataset.version}</em></strong>
              <small>
                {ANNOTATION_LABELS[dataset.annotation_status]}
                {dataset.sample_composition ? ` · ${COMPOSITION_LABELS[dataset.sample_composition]}` : ""}
                {` · ${dataset.image_count.toLocaleString()} 张图片`}
              </small>
              {dataset.is_native_split ? <small>train:{dataset.split_counts.train} · val:{dataset.split_counts.val} · test:{dataset.split_counts.test}</small> : null}
              <small>{({ draft: "草稿", available: "可用", archived: "已归档" })[dataset.usage_status]} · {dataset.path_status === "accessible" ? "路径可访问" : "路径异常"}</small>
            </span>
            <MoreVertical size={17} className="dataset-menu-icon" />
          </button>
        ))}
        {visibleDatasets.length === 0 ? <div className="empty-datasets">没有匹配的数据集</div> : null}
      </div>
      <div className="dataset-browser-footer">
        共 {datasets.length} 个数据集
      </div>
    </section>
  );
}
