# Web 端与远程后端部署

Web 端是纯静态 React 应用，FastAPI 是独立远程引擎。两者可以运行在不同容器、主机或域名。Web 端不上传数据集；用户只能浏览管理员配置的后端数据根目录，处理结果从任务中心下载为 ZIP。

## 后端数据目录

通过 `VISION_WORKBENCH_DATA_ROOT` 指定允许浏览的唯一根目录。生产环境建议只读挂载源数据：

```text
my-dataset/
├── images/
│   ├── 0001.jpg
│   └── 0002.jpg
└── labels/        # YOLO；也可以是 labelme/ 或 xmls/
    ├── 0001.txt
    └── 0002.txt
```

原生划分也可使用 `dataset/train/images`、`dataset/train/labels`，以及对应的 val/test 目录；也支持 `dataset/images/train` 配合 `dataset/labels/train`。只有识别到有效的分区图片目录布局才记录原生已划分标记；分区统计仅包括扫描后可处理的成员。

数据集和逻辑版本元数据存于状态卷 `/data/workbench.sqlite3`；物理清单位于 `/data/physical-datasets`，逻辑版本清单位于 `/data/logical-datasets`。`/datasets` 始终只读，不写入扫描清单。备份应同时包含 SQLite 数据库的一致性备份和工作区清单；SQLite 使用 WAL，不能在运行中只复制单个数据库文件。0.2.0 不兼容旧 JSON 状态和旧版扫描载荷；升级应保留原状态卷备份，使用新状态卷重新登记来源。

服务端解析真实路径并阻止 `..`、绝对路径和符号链接逃逸。索引与任务结果写入 `VISION_WORKBENCH_HOME`，不会写回只读源目录。

后端依赖已固定到 dsetkit 0.6.1 的已发布提交，正常安装与镜像构建不需要本地 SDK 工作树。

## 本地开发

```bash
uv sync --locked
npm ci --prefix frontend

# 终端 1
VISION_WORKBENCH_DATA_ROOT=/absolute/path/to/datasets \
VISION_WORKBENCH_API_TOKEN=development-token \
VISION_WORKBENCH_CORS_ORIGINS=http://127.0.0.1:5173 \
uv run --no-sync vision-workbench-api

# 终端 2
npm run dev --prefix frontend
```

访问 `http://127.0.0.1:5173`，在连接设置中填写 `http://127.0.0.1:8765` 和 `development-token`。Vite 不代理 `/api`，这样开发环境与前后端分离的生产数据流一致。

## Docker Compose

必须先设置随机 Token，并把后端数据目录挂载进去：

```bash
cp .env.deploy.example .env.deploy
# 编辑 .env.deploy 后部署前后端
scripts/deploy/all.sh
```

默认端口：

- 前端：`http://127.0.0.1:8080`
- 后端：`http://127.0.0.1:8765`

首次打开前端后填写后端地址和 Token。`compose.yaml` 只是本机安全默认值；部署到不同域名时，应分别发布两个服务，并把实际前端 Origin（仅协议、主机和端口）放进后端 CORS 白名单。

也可以分别部署到不同主机：

```bash
# 纯前端，不要求本机存在后端配置
scripts/deploy/frontend.sh --env-file .env.frontend

# 纯后端，要求安全 Token 和有效数据集目录
scripts/deploy/backend.sh --env-file .env.backend
```

三个入口共用 `compose.yaml` 和 `scripts/deploy/common.sh`，因此不会产生三套容易漂移的 Compose 配置。脚本只执行幂等的 `up --build -d`，不会删除容器卷。

后端镜像固定基于 `nvidia/cuda:12.9.2-cudnn-devel-ubuntu24.04`，并使用 PyTorch `cu129` wheel。运行后端的 Linux 主机必须预先安装 NVIDIA 驱动与 NVIDIA Container Toolkit，并完成 Docker runtime 配置：

```bash
nvidia-smi
docker run --rm --gpus all nvidia/cuda:12.9.2-base-ubuntu24.04 nvidia-smi
```

Compose 会把所有可见 GPU 交给后端容器；可以通过 `VISION_WORKBENCH_GPU_IDS=0,1` 限制应用调度器允许分配的 GPU。容器启动后可进一步验证 PyTorch：

```bash
docker compose exec backend python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available(), torch.cuda.device_count())"
```

## 后端配置

| 环境变量 | 默认值 | 作用 |
| --- | --- | --- |
| `VISION_WORKBENCH_HOST` | `127.0.0.1` | API 监听地址；容器中设为 `0.0.0.0` |
| `VISION_WORKBENCH_PORT` | `8765` | API 端口 |
| `VISION_WORKBENCH_HOME` | 平台数据目录 | 注册表、任务结果和下载缓存位置 |
| `VISION_WORKBENCH_DATA_ROOT` | `<state>/datasets` | 用户可以浏览和导入的后端数据根目录 |
| `VISION_WORKBENCH_API_TOKEN` | 空 | 设置后，除健康检查外的 API 均要求 Bearer Token |
| `VISION_WORKBENCH_CORS_ORIGINS` | 本地 Web/Tauri 来源 | 允许的前端 Origin，多个值用逗号分隔 |
| `VISION_WORKBENCH_PUBLIC_ORIGIN` | `configured-by-client` | 设置页显示的后端标识 |
| `VISION_WORKBENCH_GPU_IDS` | 空 | 调度器允许使用的 GPU 编号；空表示使用容器内全部可见 GPU |

## 安全与网络

- 公网部署必须使用 HTTPS；HTTPS 前端不能调用 HTTP 后端。
- Token 保存在当前浏览器或桌面 WebView 的 `localStorage`，适用于受控的单用户部署。它不能替代完整的账号、短期令牌和租户权限系统。
- CORS 只控制浏览器访问，不是服务端认证；必须同时启用 Token，并在反向代理层限制请求体、速率和来源网络。
- `/api/health` 不需要 Token，便于容器健康检查；握手、图片、SSE 与下载接口都受同一认证中间件保护。
- 当前任务与注册表存储在单个后端实例的本地状态目录，不应直接水平扩容多个副本。
