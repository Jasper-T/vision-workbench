import { useState, type FormEvent } from "react";
import { FolderOpen, Plus, Trash2, X } from "lucide-react";
import type { AttributeType, DatasetImportInput, DatasetMetadata, DatasetSourceInput, DatasetSummary } from "../types";
import { ServerDirectoryDialog } from "./ServerDirectoryDialog";

interface Props {
  dataset?: DatasetSummary;
  onClose: () => void;
  onSave: (input: DatasetImportInput) => Promise<void>;
}

export function DatasetRecordDialog({ dataset, onClose, onSave }: Props) {
  const [metadata, setMetadata] = useState<DatasetMetadata>(() => ({
    name: dataset?.name ?? "", version: dataset?.version ?? "v1.0", task_type: "detection",
    description: dataset?.description ?? "", tags: dataset?.tags ?? [],
    annotation_status: dataset?.annotation_status ?? null,
    review_status: dataset?.review_status ?? "pending", usage_status: dataset?.usage_status ?? "draft",
    custom_attributes: dataset?.custom_attributes.map((attribute) => ({ ...attribute })) ?? [],
  }));
  const [tags, setTags] = useState(metadata.tags.join(", "));
  const [source, setSource] = useState<DatasetSourceInput>({ path: dataset?.root ?? "", names: [] as string[], source_format: dataset?.source_format ?? undefined });
  const [picking, setPicking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  function field<K extends keyof DatasetMetadata>(key: K, value: DatasetMetadata[K]) {
    setMetadata((current) => ({ ...current, [key]: value }));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSaving(true);
    try {
      await onSave({ ...metadata, name: metadata.name.trim(), version: metadata.version.trim(),
        tags: tags.split(/[,，\n]/).map((tag) => tag.trim()).filter(Boolean), ...source });
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "保存失败");
    } finally {
      setSaving(false);
    }
  }

  return <>
    <div className="dialog-backdrop" onMouseDown={() => !saving && onClose()}>
      <form className="record-dialog" role="dialog" aria-modal="true" aria-labelledby="record-title" onSubmit={(event) => void submit(event)} onMouseDown={(event) => event.stopPropagation()}>
        <header className="dialog-header">
          <div><div><h2 id="record-title">{dataset ? "编辑数据集" : "新建数据集"}</h2><p>登记目录及属性，图片与标注保留在后端挂载目录</p></div></div>
          <button className="icon-button" disabled={saving} onClick={onClose} aria-label="关闭" type="button"><X size={19} /></button>
        </header>
        <div className="record-body">
          <fieldset disabled={saving}>
            <div className="record-fields">
              <label>名称<input required maxLength={120} value={metadata.name} onChange={(event) => field("name", event.target.value)} /></label>
              <label>版本<input required maxLength={80} value={metadata.version} onChange={(event) => field("version", event.target.value)} /></label>
              <label>任务类型<select value={metadata.task_type} onChange={() => {}}><option value="detection">目标检测</option></select></label>
              <label>使用状态<select value={metadata.usage_status} onChange={(event) => field("usage_status", event.target.value as DatasetMetadata["usage_status"])}><option value="draft">草稿</option><option value="available">可用</option><option value="archived">已归档</option></select></label>
              <label>审核状态<select value={metadata.review_status} onChange={(event) => field("review_status", event.target.value as DatasetMetadata["review_status"])}><option value="pending">待审核</option><option value="in_review">审核中</option><option value="approved">已通过</option><option value="needs_revision">需修订</option></select></label>
              <label>标注状态<select value={metadata.annotation_status ?? "auto"} onChange={(event) => field("annotation_status", event.target.value === "auto" ? null : event.target.value as DatasetMetadata["annotation_status"])}>{!dataset ? <option value="auto">自动识别</option> : null}<option value="unannotated">未标注</option><option value="partially_annotated">部分标注</option><option value="annotated">已标注</option></select></label>
              <div className="record-wide"><label>数据集路径<input required readOnly value={source.path} placeholder="选择后端数据目录" /></label>{!dataset ? <button className="secondary-button" type="button" onClick={() => setPicking(true)}><FolderOpen size={16} />选择目录</button> : <small>路径与标注格式固定；新版本请使用独立目录登记。</small>}</div>
              <label className="record-wide">标签<input value={tags} onChange={(event) => setTags(event.target.value)} placeholder="夜间, 雨天, 航拍（逗号分隔）" /></label>
              <label className="record-wide">描述<textarea rows={3} maxLength={4000} value={metadata.description} onChange={(event) => field("description", event.target.value)} /></label>
            </div>
            <div className="section-heading custom-heading"><h3>自定义属性</h3><button className="text-action" type="button" onClick={() => field("custom_attributes", [...metadata.custom_attributes, { name: "", type: "text", value: "" }])}><Plus size={15} />添加属性</button></div>
            {metadata.custom_attributes.length === 0 ? <p className="record-hint">可添加采集地点、日期、质量评分等信息。</p> : null}
            {metadata.custom_attributes.map((attribute, index) => {
              function update(changes: Partial<typeof attribute>) {
                field("custom_attributes", metadata.custom_attributes.map((item, current) => current === index ? { ...item, ...changes } : item));
              }
              return <div className="custom-attribute" key={index}>
                <label>属性名<input required maxLength={80} value={attribute.name} onChange={(event) => update({ name: event.target.value })} /></label>
                <label>类型<select aria-label="类型" value={attribute.type} onChange={(event) => {
                  const type = event.target.value as AttributeType;
                  update({ type, value: type === "boolean" ? false : type === "number" ? 0 : "" });
                }}><option value="text">文本</option><option value="number">数字</option><option value="boolean">布尔</option><option value="date">日期</option></select></label>
                <label>属性值{attribute.type === "boolean" ? <select aria-label="属性值" value={String(attribute.value)} onChange={(event) => update({ value: event.target.value === "true" })}><option value="false">否</option><option value="true">是</option></select> : <input required={attribute.type !== "text"} type={attribute.type === "number" ? "number" : attribute.type === "date" ? "date" : "text"} step={attribute.type === "number" ? "any" : undefined} value={String(attribute.value)} onChange={(event) => update({ value: attribute.type === "number" && event.target.value !== "" ? Number(event.target.value) : event.target.value })} />}</label>
                <button className="icon-button" type="button" aria-label={`删除属性 ${index + 1}`} onClick={() => field("custom_attributes", metadata.custom_attributes.filter((_, current) => current !== index))}><Trash2 size={16} /></button>
              </div>;
            })}
          </fieldset>
          {error ? <p className="record-error" role="alert">{error}</p> : null}
        </div>
        <footer className="dialog-footer"><button className="secondary-button" disabled={saving} onClick={onClose} type="button">取消</button><button className="primary-button" disabled={saving || !source.path} type="submit">{saving ? "正在保存…" : dataset ? "保存修改" : "创建数据集"}</button></footer>
      </form>
    </div>
    {picking ? <ServerDirectoryDialog onClose={() => setPicking(false)} onSelect={(input) => {
      setSource({ ...input, source_format: input.source_format });
      if (!metadata.name.trim()) field("name", input.path.split("/").filter(Boolean).at(-1) ?? "数据集");
      setPicking(false);
    }} /> : null}
  </>;
}
