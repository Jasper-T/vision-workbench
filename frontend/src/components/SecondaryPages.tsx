import { useState } from "react";
import { CheckCircle2, Database, FolderSearch, HardDrive, RefreshCw, ShieldCheck, SlidersHorizontal, Wrench, XCircle } from "lucide-react";
import { api, getEngineConnection, normalizeBaseUrl, saveEngineConnection, type EngineConnection } from "../api/client";
import type { DatasetSummary, JobView } from "../types";
import { JobsTable } from "./JobsTable";

export function OverviewPage({ datasets, jobs, onDatasets, onJobs }: { datasets: DatasetSummary[]; jobs: JobView[]; onDatasets: () => void; onJobs: () => void }) {
  const images = datasets.reduce((sum, item) => sum + item.image_count, 0);
  const active = jobs.filter((job) => job.status === "running" || job.status === "queued").length;
  return <main className="secondary-page"><header><h1>概览</h1><p>数据集与处理任务的运行概况</p></header><div className="overview-metrics"><button onClick={onDatasets} type="button"><Database /><span><strong>{datasets.length}</strong><small>已导入数据集</small></span></button><button onClick={onDatasets} type="button"><HardDrive /><span><strong>{images.toLocaleString()}</strong><small>索引图片</small></span></button><button onClick={onJobs} type="button"><SlidersHorizontal /><span><strong>{active}</strong><small>运行中任务</small></span></button></div><section className="getting-started panel-frame"><FolderSearch size={34} /><div><h2>从后端数据目录开始</h2><p>从管理员配置的数据根目录中选择包含 images 与 labels、labelme 或 xmls 的数据集。</p></div><button className="primary-button" onClick={onDatasets} type="button">打开数据集工作台</button></section></main>;
}

export function JobsPage({ jobs, outputAction, onOpen, onCancel }: { jobs: JobView[]; outputAction: "open" | "download"; onOpen: (job: JobView) => void; onCancel: (job: JobView) => void }) {
  return <main className="secondary-page"><header><h1>任务中心</h1><p>查看处理进度、输出结果与最近日志</p></header><section className="full-table panel-frame"><JobsTable jobs={jobs} outputAction={outputAction} onOpen={onOpen} onCancel={onCancel} /></section></main>;
}

export function ToolsPage() {
  return <main className="secondary-page"><header><h1>工具</h1><p>第一版保留的辅助工具入口</p></header><section className="tool-list panel-frame"><div><span><ShieldCheck /></span><div><h2>YOLO 边界框检查</h2><p>检查归一化坐标、越界框与空标签。</p></div><small>通过数据集的“完整性检查”使用</small></div><div><span><Wrench /></span><div><h2>历史脚本</h2><p>训练、推理、抽帧等高级脚本已迁移到 scripts 目录。</p></div><small>命令行工具</small></div></section></main>;
}

interface SettingsEngine {
  origin: string;
  dsetkit_version: string;
  app_version: string;
  mode: "remote";
  dataset_root: string;
}

export function SettingsPage({ engine }: { engine: SettingsEngine }) {
  const [connection, setConnection] = useState<EngineConnection>(() => getEngineConnection());
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);

  async function testConnection() {
    setTesting(true);
    setTestResult(null);
    try {
      const handshake = await api.handshake({
        baseUrl: normalizeBaseUrl(connection.baseUrl),
        token: connection.token,
      });
      setTestResult({ ok: true, message: `连接成功 · API ${handshake.api_version} · Vision Workbench ${handshake.app_version}` });
    } catch (error) {
      setTestResult({ ok: false, message: error instanceof Error ? error.message : "连接失败" });
    } finally {
      setTesting(false);
    }
  }

  function saveConnection() {
    try {
      saveEngineConnection(connection);
      window.location.reload();
    } catch (error) {
      setTestResult({ ok: false, message: error instanceof Error ? error.message : "API 地址无效" });
    }
  }

  return (
    <main className="secondary-page settings-page">
      <header><h1>设置</h1><p>连接、后端工作区和应用信息</p></header>
      <section className="settings-panel panel-frame">
        <h2>后端连接</h2>
        <p className="settings-description">Web 与桌面客户端都通过 HTTP 连接独立 FastAPI 服务；跨域部署时需在后端配置 CORS。</p>
        <label className="settings-field">
          <span><strong>API 地址</strong><small>Web 与桌面客户端共用；例如 https://datasets.example.com</small></span>
          <input value={connection.baseUrl} onChange={(event) => { setConnection((current) => ({ ...current, baseUrl: event.target.value })); setTestResult(null); }} placeholder="https://api.example.com" />
        </label>
        <label className="settings-field">
          <span><strong>访问 Token</strong><small>对应后端 VISION_WORKBENCH_API_TOKEN；未启用认证时留空</small></span>
          <input type="password" autoComplete="off" value={connection.token} onChange={(event) => { setConnection((current) => ({ ...current, token: event.target.value })); setTestResult(null); }} placeholder="Bearer Token" />
        </label>
        <div className="settings-actions">
          <button className="secondary-button" onClick={() => void testConnection()} disabled={testing} type="button"><RefreshCw className={testing ? "spin" : ""} size={16} />测试连接</button>
          <button className="primary-button" onClick={saveConnection} type="button">保存并重新连接</button>
          {testResult ? <span className={testResult.ok ? "connection-result success" : "connection-result error"}>{testResult.ok ? <CheckCircle2 size={16} /> : <XCircle size={16} />}{testResult.message}</span> : null}
        </div>
      </section>
      <section className="settings-panel panel-frame">
        <h2>后端与工作区</h2>
        <dl>
          <div><dt>运行模式</dt><dd>远程后端</dd></div>
          <div><dt>数据根目录</dt><dd>{engine.dataset_root}</dd></div>
          <div><dt>dsetkit</dt><dd>{engine.dsetkit_version}</dd></div>
          <div><dt>Vision Workbench</dt><dd>{engine.app_version}</dd></div>
          <div><dt>数据安全</dt><dd>源目录只读，结果写入服务端工作区</dd></div>
        </dl>
      </section>
    </main>
  );
}
