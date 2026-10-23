import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, Database, Folder, RefreshCw, Server, X } from "lucide-react";
import { api } from "../api/client";
import type { DatasetFormat, DatasetSourceInput, DirectoryListing } from "../types";

interface ServerDirectoryDialogProps {
  onClose: () => void;
  onSelect: (input: DatasetSourceInput) => void;
}

export function ServerDirectoryDialog({ onClose, onSelect }: ServerDirectoryDialogProps) {
  const [listing, setListing] = useState<DirectoryListing | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sourceFormat, setSourceFormat] = useState<DatasetFormat | "auto">("auto");
  const [names, setNames] = useState("");
  const [checkAnnotations, setCheckAnnotations] = useState<boolean | undefined>();
  const [checkImages, setCheckImages] = useState<boolean | undefined>();

  function select(path: string) {
    onSelect({
      path,
      check_annotations: checkAnnotations,
      check_images: checkImages,
      source_format: sourceFormat === "auto" ? undefined : sourceFormat,
      names: names.split(/[,，\n]/).map((name) => name.trim()).filter(Boolean),
    });
  }

  const load = useCallback(async (path = "") => {
    setLoading(true);
    setError("");
    try {
      setListing(await api.directories(path));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "目录读取失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <section className="directory-dialog" role="dialog" aria-modal="true" aria-labelledby="directory-dialog-title" onMouseDown={(event) => event.stopPropagation()}>
        <header className="dialog-header">
          <div><span className="dialog-icon"><Server size={20} /></span><div><h2 id="directory-dialog-title">选择后端数据集目录</h2><p>只能浏览管理员允许的数据根目录</p></div></div>
          <button className="icon-button" onClick={onClose} aria-label="关闭" type="button"><X size={19} /></button>
        </header>
        <div className="directory-location">
          <button className="icon-button" disabled={!listing?.parent && listing?.parent !== ""} onClick={() => void load(listing?.parent ?? "")} aria-label="返回上级目录" type="button"><ChevronLeft size={18} /></button>
          <span><Server size={15} />{listing ? `${listing.root}${listing.current ? `/${listing.current}` : ""}` : "正在读取…"}</span>
          <button className="icon-button" onClick={() => void load(listing?.current ?? "")} aria-label="刷新目录" type="button"><RefreshCw className={loading ? "spin" : ""} size={16} /></button>
        </div>
        <div className="directory-list" aria-live="polite">
          {error ? <div className="directory-message error"><strong>无法读取目录</strong><span>{error}</span></div> : null}
          {!error && loading ? <div className="directory-message"><RefreshCw className="spin" /><span>正在读取后端目录</span></div> : null}
          {!error && !loading && listing?.entries.length === 0 ? <div className="directory-message"><Folder size={26} /><span>当前目录没有子目录</span></div> : null}
          {!error && !loading ? listing?.entries.map((entry) => (
            <button className="directory-row" key={entry.path} onClick={() => void load(entry.path)} onDoubleClick={() => entry.is_dataset && select(entry.path)} type="button">
              <span className={entry.is_dataset ? "directory-icon dataset" : "directory-icon"}>{entry.is_dataset ? <Database size={20} /> : <Folder size={20} />}</span>
              <span><strong>{entry.name}</strong><small>{entry.is_dataset ? "可选择的数据集目录" : "文件夹"}</small></span>
              {entry.is_dataset ? <em>数据集</em> : null}
            </button>
          )) : null}
        </div>
        <div className="directory-import-options">
          <label><span>标注格式</span><select value={sourceFormat} onChange={(event) => setSourceFormat(event.target.value as DatasetFormat | "auto")}><option value="auto">自动发现</option><option value="yolo">YOLO</option><option value="labelme">LabelMe</option><option value="voc">Pascal VOC</option></select></label>
          <label><span>YOLO 类别名称（可选）</span><input value={names} onChange={(event) => setNames(event.target.value)} placeholder="person, car, bicycle（按类别 ID 排列）" /></label>
          <label className="scan-option"><input type="checkbox" checked={checkAnnotations ?? true} onChange={(event) => setCheckAnnotations(event.target.checked)} /><span>检查标注</span></label>
          <label className="scan-option"><input type="checkbox" checked={checkImages ?? false} onChange={(event) => setCheckImages(event.target.checked)} /><span>检查图片（完整解码）</span></label>
        </div>
        <footer className="dialog-footer directory-footer">
          <span>{listing?.current_is_dataset ? "已识别到标准图片数据集" : "请选择包含 images 或 train / val / test 的数据集根目录"}</span>
          <button className="secondary-button" onClick={onClose} type="button">取消</button>
          <button className="primary-button" disabled={!listing?.current_is_dataset || loading} onClick={() => listing && select(listing.current)} type="button">选择此目录</button>
        </footer>
      </section>
    </div>
  );
}
