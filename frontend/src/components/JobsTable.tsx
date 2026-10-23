import { Ban, CheckCircle2, CircleDot, Download, FolderOpen, LoaderCircle, XCircle } from "lucide-react";
import type { JobView } from "../types";

interface JobsTableProps {
  jobs: JobView[];
  compact?: boolean;
  outputAction?: "open" | "download";
  onOpen: (job: JobView) => void;
  onCancel: (job: JobView) => void;
}

const STATUS_TEXT: Record<JobView["status"], string> = {
  queued: "等待中",
  running: "运行中",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

function StatusIcon({ status }: { status: JobView["status"] }) {
  if (status === "completed") return <CheckCircle2 size={16} />;
  if (status === "failed") return <XCircle size={16} />;
  if (status === "cancelled") return <Ban size={16} />;
  if (status === "running") return <LoaderCircle size={16} className="spin" />;
  return <CircleDot size={16} />;
}

export function JobsTable({ jobs, compact = false, outputAction = "open", onOpen, onCancel }: JobsTableProps) {
  const visibleJobs = compact ? jobs.slice(0, 4) : jobs;
  return (
    <div className={compact ? "jobs-table compact" : "jobs-table"}>
      <div className="jobs-table-head">
        <span>任务名称</span><span>数据集</span><span>进度</span><span>状态</span><span>开始时间</span><span>操作</span>
      </div>
      {visibleJobs.length === 0 ? (
        <div className="empty-jobs">执行标签转换、数据集划分或完整性检查后，任务会显示在这里。</div>
      ) : visibleJobs.map((job) => (
        <div className="job-row" key={job.id}>
          <strong>{job.operation_label}</strong>
          <span>{job.dataset_name}</span>
          <div className="job-progress"><i><b style={{ width: `${job.progress}%` }} /></i><span>{job.progress}%</span></div>
          <span className={`job-status ${job.status}`}><StatusIcon status={job.status} />{STATUS_TEXT[job.status]}</span>
          <span>{new Date(job.created_at).toLocaleString("zh-CN", { hour12: false })}</span>
          <div className="job-actions">
            {job.status === "completed" && job.output_dir ? (
              <button className={job.operation === "convert" ? "label-save" : undefined} title={job.operation === "convert" ? "转换后的标签另存为" : outputAction === "download" ? "下载处理结果" : "打开输出目录"} onClick={() => onOpen(job)} type="button">{job.operation === "convert" || outputAction === "download" ? <Download size={16} /> : <FolderOpen size={16} />}{job.operation === "convert" ? "转换后的标签另存为" : null}</button>
            ) : null}
            {job.status === "running" || job.status === "queued" ? (
              <button title="取消任务" onClick={() => onCancel(job)} type="button"><Ban size={16} /></button>
            ) : null}
          </div>
        </div>
      ))}
    </div>
  );
}
