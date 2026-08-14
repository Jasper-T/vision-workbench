import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Expand, Minus, Plus, ScanSearch } from "lucide-react";
import { api } from "../api/client";
import type { SampleView } from "../types";

interface PreviewCanvasProps {
  sample: SampleView | null;
  total: number;
  zoom: number;
  onZoom: (zoom: number) => void;
  onPrevious: () => void;
  onNext: () => void;
}

export function PreviewCanvas({
  sample,
  total,
  zoom,
  onZoom,
  onPrevious,
  onNext,
}: PreviewCanvasProps) {
  const [imageSource, setImageSource] = useState("");
  const [imageError, setImageError] = useState("");

  useEffect(() => {
    if (!sample) {
      setImageSource("");
      return;
    }
    if (!sample.image_url.startsWith("/api/")) {
      setImageSource(sample.image_url);
      setImageError("");
      return;
    }
    let active = true;
    let objectUrl = "";
    setImageSource("");
    setImageError("");
    void api.fetchAsset(sample.image_url).then((blob) => {
      if (!active) return;
      objectUrl = URL.createObjectURL(blob);
      setImageSource(objectUrl);
    }).catch((error) => {
      if (active) setImageError(error instanceof Error ? error.message : "预览图片加载失败");
    });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [sample?.image_url]);

  return (
    <section className="preview-panel panel-frame">
      <div className="preview-toolbar">
        <div className="preview-nav">
          <button className="toolbar-button" onClick={onPrevious} type="button">
            <ChevronLeft size={17} /> 上一张
          </button>
          <button className="toolbar-button" onClick={onNext} type="button">
            下一张 <ChevronRight size={17} />
          </button>
        </div>
        <strong>{sample ? sample.index + 1 : 0} / {total.toLocaleString()}</strong>
        <div className="preview-tools">
          <button className="icon-button" aria-label="适应画布" onClick={() => onZoom(100)} type="button">
            <ScanSearch size={17} />
          </button>
          <button className="icon-button" aria-label="缩小" onClick={() => onZoom(Math.max(50, zoom - 10))} type="button">
            <Minus size={16} />
          </button>
          <span className="zoom-value">{zoom}%</span>
          <button className="icon-button" aria-label="放大" onClick={() => onZoom(Math.min(160, zoom + 10))} type="button">
            <Plus size={16} />
          </button>
          <button className="icon-button" aria-label="全屏预览" type="button"><Expand size={17} /></button>
        </div>
      </div>
      <div className="canvas-viewport">
        {sample && imageSource ? (
          <div
            className="annotation-stage"
            style={{
              aspectRatio: `${sample.width} / ${sample.height}`,
              width: `${zoom}%`,
            }}
          >
            <img src={imageSource} alt={sample.filename} draggable={false} />
            {sample.boxes.map((box, index) => (
              <div
                className="bounding-box"
                key={`${box.category}-${index}`}
                style={{
                  borderColor: box.color,
                  left: `${(box.x1 / sample.width) * 100}%`,
                  top: `${(box.y1 / sample.height) * 100}%`,
                  width: `${((box.x2 - box.x1) / sample.width) * 100}%`,
                  height: `${((box.y2 - box.y1) / sample.height) * 100}%`,
                }}
              >
                <span style={{ backgroundColor: box.color }}>{box.category}</span>
              </div>
            ))}
          </div>
        ) : (
          <div className="empty-preview"><ScanSearch size={28} /><span>{imageError || (sample ? "正在加载远程预览…" : "数据集中暂无可预览图片")}</span></div>
        )}
      </div>
      <div className="preview-caption">
        <span>{sample?.filename ?? "未选择样本"}</span>
        <span>{sample ? `${sample.width} × ${sample.height}` : "—"}</span>
      </div>
    </section>
  );
}
