# Vision Workbench

基于 [dsetkit](https://github.com/Jasper-T/dsetkit) 的目标检测数据集工作台。React/TypeScript UI 同时用于 Web 与桌面端，FastAPI 提供 HTTP/SSE API，Tauri 2 提供 Windows、Linux 和 macOS 桌面窗口及安装包。

## 第一版能力

- 从远程后端目录选择 YOLO、LabelMe 或 Pascal VOC 数据集。
- 浏览图片、标注框、类别和实例统计。
- 使用 dsetkit 转换标注格式、划分数据集和检查完整性；训练阶段由 Ultralytics 执行在线数据增强。
- 所有处理结果写入新目录，不直接修改原始数据集。
- 后台任务支持带认证的实时进度流、取消和结果 ZIP 下载。
- Web 与 Tauri 共用 `HttpEngineClient`，客户端只负责界面和状态逻辑。

仓库不保存数据集、划分历史、训练日志、训练结果、权重或生成目录。这些运行时数据由后端工作区和显式配置的数据集根目录管理。

## 启动 Web 版

```bash
# 首次安装或依赖更新后
uv python install
uv sync --locked
npm ci --prefix frontend

# 终端 1：远程后端开发实例
VISION_WORKBENCH_DATA_ROOT=/absolute/path/to/datasets \
VISION_WORKBENCH_API_TOKEN=development-token \
VISION_WORKBENCH_CORS_ORIGINS=http://127.0.0.1:5173 \
uv run --no-sync vision-workbench-api

# 终端 2：纯前端
npm run dev --prefix frontend
```

访问 `http://127.0.0.1:5173`。

首次打开后在设置页填写 `http://127.0.0.1:8765` 和 `development-token`。生产环境的前后端是两个独立镜像：

```bash
cp .env.deploy.example .env.deploy
# 修改 Token、数据集目录和 CORS 后：
scripts/deploy/all.sh
```

前端位于 `http://127.0.0.1:8080`，后端位于 `http://127.0.0.1:8765`。详细部署方式和安全边界见 [docs/web.md](docs/web.md)。

后端 Docker 镜像固定使用 CUDA 12.9.2、cuDNN 和 PyTorch `cu129`。宿主机必须安装 NVIDIA 驱动及 NVIDIA Container Toolkit，Compose 会为后端申请所有可见 GPU。

## 启动桌面开发版

先安装 [Tauri 2 当前系统的前置依赖](https://v2.tauri.app/start/prerequisites/)，然后：

```bash
cd frontend
npm ci
npm run desktop:dev
```

Tauri 不再包含或启动 Python sidecar。首次打开客户端后填写远程后端 URL 与 Token。正式构建：

```bash
cd frontend
npm run desktop:build
```

安装包必须分别在对应的 macOS、Windows、Linux 系统上构建。客户端不包含 Python、dsetkit 或数据处理算法，因此桌面包仅负责远程 UI。旧训练/检测脚本如果需要 Ultralytics，可执行 `uv sync --locked --extra ml` 安装 CUDA 12.9 环境。

Linux 上只需要 Debian 包时可使用 `npm run desktop:build:deb`，避免同时压缩 RPM 与 AppImage。

## 本地 Python 工具

一次性数据处理、实验训练和检测脚本放在本地 `python/` 目录。该目录整体被 Git 忽略，不属于产品源码，也不会出现在干净克隆或 Release 中。需要共享的能力应迁移到 `backend/vision_workbench/`、dsetkit 或正式 CLI 后再提交。

`scripts/` 只保存可复现的项目自动化和 Docker 部署入口。

## Python 工具包调用

后端业务能力可以不启动 FastAPI，直接通过统一装配入口使用：

```python
from backend.vision_workbench.toolkit import Settings, build_services

services = build_services(Settings(_env_file=None))
datasets = services.datasets.list()
resources = services.resources.snapshot()
```

`build_services()` 只负责创建并注入各模块依赖；业务入口分别位于 `services.datasets`、`services.combinations`、`services.training`、`services.models`、`services.filesystem` 和 `services.resources`。适合进一步贡献到 dsetkit 的通用数据集能力见 [docs/dsetkit-upstream.md](docs/dsetkit-upstream.md)。

## 验证

```bash
uv sync --locked --extra test
uv run --no-sync ruff check backend tests
uv run --no-sync pytest -q
cd frontend
npm ci
npm run build
cd src-tauri && cargo clippy --locked -- -D warnings
```

UI 冒烟测试需要先运行后端和前端，再通过 `VISION_WORKBENCH_ENGINE_URL` 与 `VISION_WORKBENCH_API_TOKEN` 执行 `npm run test:ui --prefix frontend`。测试覆盖远程握手、认证预览、任务事件流、结果下载以及桌面/手机布局。

## 环境与发布

- Python 使用 `.python-version`、`pyproject.toml` 和 `uv.lock` 管理。
- Node.js 使用 `.node-version` 与 `frontend/package-lock.json` 管理。
- Rust 使用 `rust-toolchain.toml` 与 `frontend/src-tauri/Cargo.lock` 管理。
- `CHANGELOG.md` 保存面向用户的版本变更。
- `.github/workflows/ci.yml` 校验锁文件、测试、前端构建和 Tauri crate。
- 推送 `vMAJOR.MINOR.PATCH` 标签（首次发布为 `v0.1.0`）会触发 `.github/workflows/release.yml`，发布跨平台桌面客户端、Web 静态 ZIP 和 SHA-256 校验和；后端由使用者自行部署。

完整发布步骤与签名说明见 [docs/releasing.md](docs/releasing.md)，Web 部署见 [docs/web.md](docs/web.md)，项目结构和数据流见 [docs/architecture.md](docs/architecture.md)。
