import {
  FileCheck2,
  FileImage,
  FolderCog,
  Layers3,
  OctagonAlert,
  PieChart,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import type { DatasetSummary } from "../types";

const ANNOTATION_LABELS = {
  annotated: "已标注",
  unannotated: "未标注",
} as const;

const COMPOSITION_LABELS = {
  positive_only: "仅正样本",
  negative_only: "仅负样本",
  mixed: "正负混合",
} as const;

export type OperationKind = "convert" | "split" | "integrity";

interface DatasetInspectorProps {
  dataset: DatasetSummary;
  onOperation: (operation: OperationKind) => void;
}

export function DatasetInspector({ dataset, onOperation }: DatasetInspectorProps) {
  const facts = [
    { label: "数据集格式", value: dataset.source_format.toUpperCase(), icon: FolderCog },
    { label: "标注状态", value: ANNOTATION_LABELS[dataset.annotation_status], icon: FileCheck2 },
    {
      label: "样本构成",
      value: dataset.sample_composition ? COMPOSITION_LABELS[dataset.sample_composition] : "不适用",
      icon: PieChart,
    },
    { label: "图片数量", value: dataset.image_count.toLocaleString(), icon: FileImage },
    { label: "标注文件", value: dataset.label_count.toLocaleString(), icon: FileCheck2 },
    { label: "正样本图片", value: dataset.positive_image_count.toLocaleString(), icon: FileImage },
    { label: "背景图片", value: dataset.background_count.toLocaleString(), icon: PieChart },
    { label: "无效图片", value: dataset.invalid_image_count.toLocaleString(), icon: OctagonAlert },
    { label: "孤立标注", value: dataset.orphan_label_count.toLocaleString(), icon: OctagonAlert },
    { label: "实例数量", value: dataset.instance_count.toLocaleString(), icon: Layers3 },
  ];
  return (
    <aside className="dataset-inspector panel-frame">
      <div className="section-heading"><h2>数据集信息</h2></div>
      <dl className="dataset-facts">
        {facts.map((fact) => {
          const Icon = fact.icon;
          return (
            <div key={fact.label}>
              <dt><Icon size={16} /> {fact.label}</dt>
              <dd>{fact.value}</dd>
            </div>
          );
        })}
      </dl>
      <h3 className="inspector-subheading">类别列表</h3>
      <div className="class-table">
        <div className="class-table-head"><span>ID</span><span>类别名称</span><span>实例数量</span></div>
        {dataset.classes.map((item) => (
          <div className="class-table-row" key={item.id}>
            <span>{item.id}</span>
            <span><i style={{ backgroundColor: item.color }} />{item.name}</span>
            <span>{item.instances.toLocaleString()}</span>
          </div>
        ))}
      </div>
      <h3 className="inspector-subheading operation-title">快速操作</h3>
      <div className="operation-grid">
        <button onClick={() => onOperation("convert")} type="button"><RefreshCw size={18} />格式转换</button>
        <button onClick={() => onOperation("split")} type="button"><PieChart size={18} />数据集划分</button>
        <button onClick={() => onOperation("integrity")} type="button"><ShieldCheck size={18} />完整性检查</button>
      </div>
    </aside>
  );
}
