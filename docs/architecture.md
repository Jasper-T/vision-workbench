# Vision Workbench 架构

## 当前边界

Web 与 Tauri 桌面端复用同一套 React/TypeScript UI。两者都是纯客户端，只负责连接配置、交互状态、结果展示与下载；Python、dsetkit 和数据处理任务全部运行在独立 FastAPI 后端。

```text
Web 浏览器 ─┐
            ├─ React UI → HttpEngineClient → HTTP / authenticated SSE
Tauri 2  ───┘                                  ↓
                                       FastAPI remote engine
                                                ↓
                                  dsetkit / OpenCV / isolated jobs
```

- `frontend/src/`：共享 UI、状态管理和统一的 `HttpEngineClient`。
- `frontend/src-tauri/`：只提供桌面窗口与安装包，不包含 Python sidecar。
- `backend/vision_workbench/`：API 握手、Token 认证、目录浏览、数据集索引、任务和 SSE。
- `scripts/`：可提交的 Release 与 Docker 部署 Shell 自动化。
- `python/`：开发者本地的一次性 Python 工具，整体被 Git 忽略，不属于产品运行依赖。
- `deploy/`：相互独立的前端 Nginx 镜像与后端 Python 镜像。

后端采用模块化单体分层：

```text
api/             HTTP、认证、DTO 与响应适配
application/     数据集、组合、训练、模型等完整用例
domain/          不依赖 FastAPI 和文件系统的业务规则
infrastructure/  文件系统、dsetkit、Ultralytics 与资源探测适配器
bootstrap.py     唯一的依赖装配入口 build_services()
toolkit.py       不启动 FastAPI 时的公共 Python 调用入口
```

所有 API 路由都只调用 Application Service，不直接组合 workspace、repository、dsetkit adapter 或 scheduler。当前 UI 仍使用的 API v1 作为传输协议保留，并由独立的 Application Service 适配；它不再暴露旧框架对象。`runtime.py`、聚合 `application/services.py` 等 Python 兼容模块和别名已经删除，不提供回退导入。适合贡献到 dsetkit 的能力及边界见 [dsetkit-upstream.md](dsetkit-upstream.md)。

## 连接协议

客户端保存一个版本化连接配置：后端基础 URL 与可选 Bearer Token。启动时先请求 `/api/handshake`，校验 API 版本和能力列表，再加载 `/api/overview`。普通请求、受保护图片、任务 ZIP 和 SSE 都由同一个客户端携带 Token，避免不同运行壳产生分叉逻辑。

API 健康检查 `/api/health` 保持公开，其他 `/api/*` 在设置 `VISION_WORKBENCH_API_TOKEN` 后统一要求 `Authorization: Bearer ...`。SSE 使用带认证的 `fetch` 流实现，因为浏览器原生 `EventSource` 不能设置 Authorization 请求头。

## 数据与任务边界

- 用户只能浏览 `VISION_WORKBENCH_DATA_ROOT` 内的后端目录，不向浏览器或桌面端上传数据集。可导入数据集遵循 dsetkit 标准布局，根目录下必须包含 `images/`。
- 导入只创建索引，不修改源数据；生产部署建议将数据根目录只读挂载。
- 数据集注册使用 dsetkit 0.5.0 的无副作用目录发现和格式注册表，多个标注源必须显式选择。注册后自动标记为 `annotated` 或 `unannotated`。
- 已标注数据集通过 `Dataset.profile()` 统计正样本、背景、无效图片、孤立标注及逐类别实例数，并互斥标记为 `positive_only`、`negative_only` 或 `mixed`；未标注数据集不设置样本构成。
- 物理数据集的历史划分保存在 `VISION_WORKBENCH_HOME/datasets`，其中 TXT 记录源图片的绝对路径，不复制图片和标签。
- 可复用逻辑数据集保存在 `VISION_WORKBENCH_HOME/combinations`。每次发布形成只读 revision，包含 `members/train.txt`、`val.txt`、可选 `test.txt` 以及派生的 `adapters/ultralytics/data.yaml`。
- 第一版只允许类别 ID、类别名称及顺序完全一致的物理数据集参与同一个组合，不执行类别映射。
- 训练任务通过 `combination_revision_id` 引用固定组合版本，并把成员 TXT、`data.yaml` 和组合元数据复制为任务输入快照；源图片和标签仍留在后端数据根目录。
- Ultralytics 训练产物直接写入 `VISION_WORKBENCH_HOME/tasks/train/<task>`。
- 已完成任务通过认证接口打包为 ZIP，由 Web 或 Tauri 下载。
- 后端拒绝 `..`、绝对路径越界和符号链接逃逸。

核心 API v2 层级如下：

```text
/api/v2/datasets/{dataset_id}/splits
/api/v2/dataset-combinations/{combination_id}/revisions
/api/v2/training/tasks
/api/v2/models/{model_id}/versions
```

当前数据集注册表与任务队列面向单实例、单用户自托管使用。横向扩容前需要把状态迁移到共享数据库/对象存储，并引入用户级授权。

## 部署方式

前端和后端可以部署在不同机器：

```text
https://workbench.example.com  → frontend container
https://engine.example.com     → backend container
```

后端必须把前端来源加入 `VISION_WORKBENCH_CORS_ORIGINS`；客户端配置 `https://engine.example.com` 和对应 Token。HTTPS 页面不能连接普通 HTTP 后端，否则会被浏览器 Mixed Content 策略阻止。

Tauri 的 CSP 允许连接 HTTP/HTTPS 远程引擎。生产环境仍建议只使用 HTTPS，因为 Bearer Token 会随每次请求发送。

## 跨平台约束

- 浏览器和 Tauri WebView 使用同一份构建产物和 API 实现。
- 桌面安装包仍需在 Windows、Linux、macOS 对应系统上分别构建。
- 桌面包不再携带 Python、dsetkit、Ultralytics 或模型权重，因此体积和运行环境与后端解耦。
- macOS 正式分发需要签名与 notarization；Windows 建议签名。

## 本地开发

```bash
# 后端（终端 1）
VISION_WORKBENCH_API_TOKEN=development-token \
VISION_WORKBENCH_CORS_ORIGINS=http://127.0.0.1:5173 \
uv run --no-sync vision-workbench-api

# Web UI（终端 2）
npm run dev --prefix frontend

# 或 Tauri UI（终端 2）
npm run desktop:dev --prefix frontend
```

首次打开 UI 后配置后端 URL `http://127.0.0.1:8765` 与 Token。Tauri 的开发和构建命令不会自动启动后端。
