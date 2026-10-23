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
  partially_annotated: "部分标注",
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
  onEdit: () => void;
  onRefresh: () => void;
  onCheckImages: () => void;
  onDelete: () => void;
  busy: boolean;
}

export function DatasetInspector({ dataset, onOperation, onEdit, onRefresh, onCheckImages, onDelete, busy }: DatasetInspectorProps) {
  const facts = [
    { label: "原生已划分", value: dataset.is_native_split ? "是" : "否", icon: Layers3 },
    { label: "版本", value: dataset.version, icon: Layers3 },
    { label: "任务类型", value: "目标检测", icon: FolderCog },
    { label: "审核状态", value: ({ pending: "待审核", in_review: "审核中", approved: "已通过", needs_revision: "需修订" })[dataset.review_status], icon: ShieldCheck },
    { label: "使用状态", value: ({ draft: "草稿", available: "可用", archived: "已归档" })[dataset.usage_status], icon: FileCheck2 },
    { label: "路径状态", value: ({ accessible: "可访问", missing: "不存在", permission_denied: "无权限", invalid: "数据异常" })[dataset.path_status], icon: FolderCog },
    { label: "数据集格式", value: dataset.source_format?.toUpperCase() ?? "—", icon: FolderCog },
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
    { label: "标注检查", value: dataset.annotations_checked ? "已检查" : "未检查", icon: ShieldCheck },
    { label: "图片检查", value: dataset.images_checked ? "已检查" : "未检查", icon: ShieldCheck },
    { label: "类别数", value: String(dataset.classes.length), icon: Layers3 },
    { label: "实例数量", value: dataset.instance_count.toLocaleString(), icon: Layers3 },
  ];
  return (
    <aside className="dataset-inspector panel-frame">
      <div className="section-heading"><h2>数据集信息</h2></div>
      {!dataset.is_demo ? <div className="record-actions">
        <button className="secondary-button" disabled={busy} onClick={onEdit} type="button">编辑属性</button>
        <button className="secondary-button" disabled={busy} onClick={onRefresh} type="button">{busy ? "处理中…" : "刷新统计"}</button>
        <button className="secondary-button" disabled={busy} onClick={onCheckImages} type="button">检查图片</button>
        <button className="text-action danger-text" disabled={busy} onClick={onDelete} type="button">删除记录</button>
      </div> : null}
      {dataset.path_message ? <p className="record-error">{dataset.path_message}。显示上次扫描统计。</p> : null}
      <div className="record-details"><p><strong>{dataset.name}</strong></p><p>{dataset.description || "暂无描述"}</p><p className="record-path">{dataset.root}</p><div className="record-tags">{dataset.tags.map((tag) => <span key={tag}>{tag}</span>)}</div></div>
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
      {dataset.is_native_split ? <dl className="dataset-facts"><div><dt>train 图片</dt><dd>{dataset.split_counts.train}</dd></div><div><dt>val 图片</dt><dd>{dataset.split_counts.val}</dd></div><div><dt>test 图片</dt><dd>{dataset.split_counts.test}</dd></div></dl> : <p className="record-hint physical-hint">源数据未原生划分</p>}
      <dl className="dataset-facts record-timestamps">
        <div><dt>物理快照</dt><dd>{dataset.snapshot_id ?? "尚未扫描"}</dd></div>
        <div><dt>ID</dt><dd>{dataset.id}</dd></div>
        <div><dt>创建时间</dt><dd>{dataset.created_at ? new Date(dataset.created_at).toLocaleString() : "—"}</dd></div>
        <div><dt>更新时间</dt><dd>{dataset.updated_at ? new Date(dataset.updated_at).toLocaleString() : "—"}</dd></div>
        <div><dt>统计时间</dt><dd>{dataset.last_scanned_at ? new Date(dataset.last_scanned_at).toLocaleString() : "—"}</dd></div>
      </dl>
      {dataset.custom_attributes.length ? <><h3 className="inspector-subheading">自定义属性</h3><dl className="dataset-facts custom-values">{dataset.custom_attributes.map((attribute) => <div key={attribute.name}><dt>{attribute.name}</dt><dd>{typeof attribute.value === "boolean" ? attribute.value ? "是" : "否" : String(attribute.value)}</dd></div>)}</dl></> : null}
      {dataset.classes.some((item) => item.name === null) ? <p className="record-hint">类别 {dataset.classes.filter((item) => item.name === null).map((item) => item.id).join("、")} 未指定名称</p> : null}
      <h3 className="inspector-subheading">类别列表</h3>
      <div className="class-table">
        <div className="class-table-head"><span>ID</span><span>类别名称</span><span>实例数量</span></div>
        {dataset.classes.map((item) => (
          <div className="class-table-row" key={item.id}>
            <span>{item.id}</span>
            <span><i style={{ backgroundColor: item.color }} />{item.name ?? `${item.id} 未指定`}</span>
            <span>{item.instances.toLocaleString()}</span>
          </div>
        ))}
      </div>
      <h3 className="inspector-subheading operation-title">快速操作</h3>
      <div className="operation-grid">
        <button disabled={busy || dataset.path_status !== "accessible"} onClick={() => onOperation("convert")} type="button"><RefreshCw size={18} />标签转换</button>
        <button disabled={busy || dataset.path_status !== "accessible"} onClick={() => onOperation("split")} type="button"><PieChart size={18} />创建逻辑数据集</button>
        <button disabled={busy || dataset.path_status !== "accessible"} onClick={() => onOperation("integrity")} type="button"><ShieldCheck size={18} />完整性检查</button>
      </div>
    </aside>
  );
}
