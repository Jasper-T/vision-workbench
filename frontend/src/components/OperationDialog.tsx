import { useState } from "react";
import {
  ArrowLeftRight,
  CheckCircle2,
  Info,
  Play,
  ShieldCheck,
  Split,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type { CreateJobInput, DatasetFormat, DatasetSummary, JobOperation } from "../types";
import type { OperationKind } from "./DatasetInspector";

const TITLES: Record<OperationKind, string> = {
  convert: "格式转换",
  split: "数据集划分",
  integrity: "完整性检查",
};

interface OperationDialogProps {
  dataset: DatasetSummary;
  operation: OperationKind;
  onClose: () => void;
  onCreated: () => void;
  onError: (message: string) => void;
}

export function OperationDialog({ dataset, operation, onClose, onCreated, onError }: OperationDialogProps) {
  const [targetFormat, setTargetFormat] = useState<DatasetFormat>(dataset.source_format === "yolo" ? "voc" : "yolo");
  const [train, setTrain] = useState(80);
  const [val, setVal] = useState(10);
  const [seed, setSeed] = useState(42);
  const [submitting, setSubmitting] = useState(false);
  const test = Math.max(0, 100 - train - val);

  async function submit() {
    if (dataset.is_demo) {
      onError("演示数据集仅用于展示，请先导入一个本地数据集。 ");
      return;
    }
    setSubmitting(true);
    try {
      let jobOperation: JobOperation = operation as JobOperation;
      let options: Record<string, unknown> = {};
      if (operation === "convert") options = { target_format: targetFormat };
      if (operation === "split") options = { rates: [train / 100, val / 100, test / 100], seed };
      const input: CreateJobInput = {
        dataset_id: dataset.id,
        operation: jobOperation,
        options,
      };
      await api.createJob(input);
      onCreated();
      onClose();
    } catch (error) {
      onError(error instanceof Error ? error.message : "任务创建失败");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <section className="operation-dialog" role="dialog" aria-modal="true" aria-labelledby="operation-title" onMouseDown={(event) => event.stopPropagation()}>
        <header className="dialog-header">
          <div><span className="dialog-icon"><DialogIcon operation={operation} /></span><div><h2 id="operation-title">{TITLES[operation]}</h2><p>{dataset.name}</p></div></div>
          <button className="icon-button" onClick={onClose} aria-label="关闭" type="button"><X size={19} /></button>
        </header>
        <div className="dialog-body">
          <div className="operation-form">
            <FormSection title="输入与输出">
              <FormRow label="源数据集" hint="当前操作的数据集">
                <div className="readonly-field">{dataset.name}</div>
              </FormRow>
              <FormRow label="源格式" hint="自动识别的标注格式">
                <div className="readonly-field">{dataset.source_format.toUpperCase()}</div>
              </FormRow>
              <div className="info-strip"><Info size={16} />处理结果保存在远程后端隔离工作区，完成后可在任务中心下载 ZIP。</div>
            </FormSection>

            {operation === "convert" ? (
              <FormSection title="转换配置">
                <FormRow label="目标格式" hint="转换后的标注格式">
                  <select value={targetFormat} onChange={(event) => setTargetFormat(event.target.value as DatasetFormat)}>
                    {(["yolo", "labelme", "voc"] as const).filter((format) => format !== dataset.source_format).map((format) => <option value={format} key={format}>{format.toUpperCase()}</option>)}
                  </select>
                </FormRow>
                <div className="info-strip"><Info size={16} />原始图片会复制到新目录，源数据不会被修改。</div>
              </FormSection>
            ) : null}

            {operation === "split" ? (
              <FormSection title="划分比例">
                <div className="split-fields">
                  <label>训练集<input type="number" min="1" max="98" value={train} onChange={(event) => setTrain(Number(event.target.value))} /><span>%</span></label>
                  <label>验证集<input type="number" min="1" max="98" value={val} onChange={(event) => setVal(Number(event.target.value))} /><span>%</span></label>
                  <label>测试集<input readOnly value={test} /><span>%</span></label>
                </div>
                <FormRow label="随机种子" hint="相同种子可以复现划分结果"><input type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></FormRow>
              </FormSection>
            ) : null}

            {operation === "integrity" ? (
              <FormSection title="检查范围">
                <ul className="check-list"><li><CheckCircle2 size={16} />图片与标签是否一一对应</li><li><CheckCircle2 size={16} />孤立标签文件</li><li><CheckCircle2 size={16} />空标注与背景图片统计</li></ul>
              </FormSection>
            ) : null}
          </div>
          <aside className="operation-summary">
            <h3>任务摘要</h3>
            <dl>
              <div><dt>输入图片</dt><dd>{dataset.image_count.toLocaleString()}</dd></div>
              <div><dt>预计输出</dt><dd>{operation === "convert" ? `${dataset.image_count.toLocaleString()} 张图片` : "报告文件"}</dd></div>
              <div><dt>类别数量</dt><dd>{dataset.classes.length}</dd></div>
              <div><dt>写入方式</dt><dd>新建目录</dd></div>
            </dl>
            <div className={dataset.is_demo ? "validation-box warning" : "validation-box"}>
              {dataset.is_demo ? <Info size={19} /> : <CheckCircle2 size={19} />}
              <span><strong>{dataset.is_demo ? "当前为演示数据" : "配置有效，可以开始处理"}</strong><small>{dataset.is_demo ? "导入本地数据集后即可运行" : "源数据不会被覆盖"}</small></span>
            </div>
          </aside>
        </div>
        <footer className="dialog-footer">
          <button className="secondary-button" onClick={onClose} type="button">取消</button>
          <button className="primary-button" disabled={submitting} onClick={submit} type="button"><Play size={16} fill="currentColor" />{submitting ? "正在创建" : "开始处理"}</button>
        </footer>
      </section>
    </div>
  );
}

function DialogIcon({ operation }: { operation: OperationKind }) {
  if (operation === "convert") return <ArrowLeftRight size={20} />;
  if (operation === "split") return <Split size={20} />;
  return <ShieldCheck size={20} />;
}

function FormSection({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="form-section"><h3>{title}</h3>{children}</section>;
}

function FormRow({ label, hint, children }: { label: string; hint: string; children: React.ReactNode }) {
  return <div className="form-row"><label><strong>{label}</strong><small>{hint}</small></label><div className="form-control">{children}</div></div>;
}
