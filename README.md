# Vision Workbench

基于 [dsetkit](https://github.com/Jasper-T/dsetkit) 的目标检测数据集工作台。React/TypeScript UI 同时用于 Web 与桌面端，FastAPI 提供 HTTP/SSE API，Tauri 2 提供 Windows、Linux 和 macOS 桌面窗口及安装包。

## 主要能力

- 从远程后端挂载目录登记 YOLO、LabelMe、Pascal VOC 或未标注数据集，管理固定属性与用户自定义属性。
- 浏览图片、标注框、类别和实例统计，识别原生 train / val / test 划分。
- 创建逻辑数据集，支持固定物理快照、多源混搭、可复现随机划分和独立版本清单。
- 使用 dsetkit 转换标注格式、划分数据集和检查完整性；训练阶段由 Ultralytics 执行在线数据增强。
- 所有处理结果写入新目录，不直接修改原始数据集。
- 后台任务支持带认证的实时进度流、取消和结果 ZIP 下载。
- Web 与 Tauri 共用 `HttpEngineClient`，客户端只负责界面和状态逻辑。

仓库不保存数据集、划分历史、训练日志、训练结果、权重或生成目录。这些运行时数据由后端工作区和显式配置的数据集根目录管理。

## 数据集记录管理

物理数据集是一条元数据记录，图片与标注保留在后端挂载目录。Compose 将 `VISION_WORKBENCH_DATA_DIR` 指定的宿主机目录只读挂载到容器 `/datasets`，记录及统计写入独立的 `/data` 状态卷。

点击“新建数据集”，填写名称、版本并选择后端目录。系统校验目录布局、读取类别并保存图片与标注统计。支持根目录 `images/` 配合标注目录、`train/images/` 配合 `train/标注目录/`，以及 `images/train/` 配合 `标注目录/train/` 的布局（val/test 同理）。直接放在 train/val/test 下的图片和标注不参与扫描；其他目录及嵌套文件也不纳入处理范围。每条记录具有独立 ID；同一路径不能重复登记，新版本应使用独立目录。

固定属性包括名称、版本、任务类型、路径、标注格式、标注状态、审核状态、使用状态、描述、标签、类别、图片与标注统计、创建时间、更新时间和统计时间。当前任务类型仅支持目标检测；标注状态支持未标注、部分标注和已标注，且必须与所选标注格式一致。自动识别依据标注源存在与否，不依据缺少标签文件的比例判断部分标注，避免将背景图片误判为未标注。

自定义属性支持文本、数字、布尔和日期，日期格式为 `YYYY-MM-DD`。属性名在单条记录内唯一，不能与固定属性重名。编辑属性时可添加、修改或删除自定义属性。

“刷新统计”重新扫描源目录并保存统计。根目录存在 `train/images/`、`val/images/`、`test/images/` 任一布局时，`is_native_split` 为真；`images/train/` 等标准分组布局也按原生划分识别。原生标记只说明目录结构，图片有效性另外校验。详情分别展示总数和 train / val / test 数量。原生划分之外的额外图片不自动纳入扫描或训练划分。

物理扫描按有效成员、类别与划分保存快照，身份未变化时复用原快照；文件内容 SHA-256 指纹为可选项，默认关闭。开启后将有效图片及关联标注的内容加入身份，内容变化会生成新快照；旧快照始终保留。普通列表和属性编辑不重新计算统计。路径不存在、无权限或扫描失败时保留记录及上次统计，路径恢复后可再次刷新。删除只移除记录、快照和未被引用的划分清单，保留源图片和标注；被逻辑版本引用的物理数据集禁止删除。

## 逻辑数据集与版本

在“逻辑数据集”分类点击“创建逻辑数据集”，或从物理详情进入：

1. 选择一个或多个已有的已标注物理数据集，固定引用当前扫描快照。混搭要求类别 ID、名称和顺序一致。
2. 选择划分方式。未划分数据默认随机划分，比例为训练集 80%、验证集 15%、测试集 5%；选择原生已划分来源时默认沿用原生划分，也可重新随机划分。
3. 随机划分种子默认为 22。同一来源快照、比例和种子产生相同的成员分配。图片数按整数分配，最终训练集和验证集必须非空，少量图片可能需要调整比例。

每次创建新版本产生独立 revision，并保存独立 `all.txt`、`train.txt`、`val.txt`、`test.txt`。`all.txt` 是本版本成员按图片绝对路径去重后的合集；随机混搭先按路径去重再划分，沿用原生划分时同集合按路径去重、跨集合路径重复则报错。不同路径下的相同内容图片不会自动合并。修改来源、比例或种子不会覆盖旧版本或物理快照清单，可在详情切换旧版本并下载文件。

所有清单逐行记录后端容器内的图片绝对路径，不复制源图片。布局如下（`/data` 为容器状态卷）：

```text
/data/
  workbench.sqlite3
  physical-datasets/{dataset_id}/snapshots/{snapshot_id}/
    all.txt
    train.txt
    val.txt
    test.txt
  logical-datasets/{logical_id}/revisions/{revision_id}/
    all.txt
    train.txt
    val.txt
    test.txt
  tasks/train/{task_folder}/
    task.json
    input/
      all.txt
      train.txt
      val.txt
      test.txt
      data.yaml
      data-sources.json
```

未原生划分的物理快照只填充 `all.txt`，其余三个清单为空。物理快照记录源目录现状；逻辑版本独立记录数据选择和划分。物理记录、快照、逻辑版本及来源关系存储在 SQLite，文件清单保留在工作区。原单源划分 API 的独立结果存于 `/data/logical-splits`，不会写入物理快照。

物理数据集登记后按不可变来源使用。逻辑版本、划分和训练来源使用已保存的扫描结果；只有快照保存了内容指纹时才额外校验文件内容。版本与 TXT 清单不复制源文件，更新数据应使用独立目录登记新记录。

0.2.0 使用新的 SQLite 记录和完整扫描结果，不兼容旧 JSON 状态或旧版扫描载荷，不提供自动迁移。已有部署升级时应保留原状态目录作为备份，使用新的 `VISION_WORKBENCH_HOME` 或状态卷启动并重新登记数据集；源数据目录可继续沿用。

## 训练任务

训练相关能力暂列为待完善事项，具体问题及验收条件见 [TODO](TODO.md)。当前功能验证以数据集登记、快照、逻辑版本与划分管理为主。

“任务”模块分为“训练任务”和“数据处理任务”。创建训练任务时：

1. 多选已创建的虚拟（逻辑）数据集，并为每个数据集明确选择 revision，可选择历史版本。
2. 选择后端模型权重，或填写 `VISION_WORKBENCH_MODEL_ROOT` 下的相对路径、已发布模型版本 ID。默认模型根目录为 `<workspace>/source-models`。
3. 设置轮数、批大小、输入尺寸、数据加载进程、学习率、增强概率和训练随机种子；额外参数可通过高级 JSON 表单填写。训练随机种子与虚拟数据集的划分种子独立。
4. 选择自动 GPU、手动 GPU 或 CPU，提交后进入训练队列。GPU 资源不足时等待分配，可取消排队或运行中的任务。

训练任务按所选版本分别合并 train / val / test，不再次随机划分。类别 ID、名称和顺序必须一致；同集合按图片绝对路径去重，跨集合路径重复则拒绝创建。任务保存自己的四份 TXT、`data.yaml`、包含所选版本完整元数据的 `data-sources.json`，以及训练参数和资源请求。新逻辑版本发布后，已有任务继续使用最初选定的版本和输入。

虚拟数据集只保存来源、类别和数据清单，不生成或下载训练框架配置。`data.yaml` 仅在训练任务的 `input/` 目录生成，并可从任务详情下载。任务详情每 3 秒更新状态、日志、最新指标和产物，支持下载单个产物及结果 ZIP。训练完成后发布的模型版本记录全部物理来源、虚拟版本和物理快照 ID。

训练创建接口使用 `logical_revision_ids` 数组；旧的 `combination_revision_id` 单值字段已移除，旧训练任务记录不自动迁移。运行训练需要后端安装 Ultralytics/PyTorch 及可用模型文件；数据源和模型根目录应由管理员提前配置。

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

首次打开后在设置页填写 `http://127.0.0.1:8765` 和 `development-token`。后端固定使用已发布的 dsetkit 0.6.1 提交，正常安装不需要相邻 SDK 仓库；可选本地联调见 [依赖集成](docs/dsetkit-upstream.md)。生产环境的前后端是两个独立镜像：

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
from vision_workbench.toolkit import Settings, build_services

# 显式创建工作区和数据库；此时调度器尚未启动。
services = build_services(Settings(_env_file=None, home="./.workbench"))
datasets = services.datasets.list()

# 需要运行任务时启动调度器，退出（包括异常）时自动停止。
with services:
    resources = services.resources.snapshot()
```

`import vision_workbench.toolkit` 不创建工作目录或数据库，也不导入 FastAPI。`build_services()` 显式初始化工作区、数据库和业务依赖；`start()` / `stop()` 控制训练调度器，亦可使用上述上下文管理器。停止调度器不会取消已启动的独立训练进程。HTTP 服务在应用启动时创建并启动容器，在退出时停止调度器。业务入口分别位于 `services.datasets`、`services.logical_datasets`、`services.training`、`services.models`、`services.filesystem` 和 `services.resources`。本地联调与正式依赖发布条件见 [docs/dsetkit-upstream.md](docs/dsetkit-upstream.md)。

逻辑数据集统一通过 `/api/v2/logical-datasets` 和 `services.logical_datasets` 操作。旧 `/api/v2/dataset-combinations` 与 `services.combinations` 已移除，不保留转发别名。新建时同时发布首个版本；`from_splits` 模式可引用已有独立划分。现存 SQLite 版本载荷中的 `combination_id` 字段保持不变，历史版本、快照和训练来源记录不重写。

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

UI 冒烟测试需要先运行后端和前端，再通过 `VISION_WORKBENCH_ENGINE_URL` 与 `VISION_WORKBENCH_API_TOKEN` 执行 `npm run test:ui --prefix frontend`。测试覆盖远程握手、认证预览、任务事件流、结果下载以及桌面/手机布局。设置 `VISION_WORKBENCH_TEST_SERVER_DIRECTORY=1` 可运行登记和删除流程，需要独立测试后端及其 `sample` 数据目录。

`npm run test:logical-ui --prefix frontend` 验证逻辑创建、默认比例与种子、多源混搭、版本切换和独立清单下载；需要独立测试后端，`sample` 提供 20 张未分组的已标注图片，`native` 提供 train/val/test 为 16/3/1 的原生目录，两者使用相同类别。测试会登记这些目录并创建逻辑版本。可通过 `VISION_WORKBENCH_BROWSER_EXECUTABLE` 指定已安装 Chrome 的可执行路径。

训练界面验证使用 `npm run test:training-ui --prefix frontend`。需要独立测试后端、与逻辑测试相同的 sample/native 数据，以及模型根目录下的 `base.pt` 夹具。设置 `VISION_WORKBENCH_TEST_STATE_DIR` 指向测试后端状态目录；测试会创建排队任务、取消任务，并写入日志、指标和权重结果夹具以验证界面与下载，不执行真实 GPU 训练。

## 环境与发布

- Python 使用 `.python-version`、`pyproject.toml` 和 `uv.lock` 管理。
- Node.js 使用 `.node-version` 与 `frontend/package-lock.json` 管理。
- Rust 使用 `rust-toolchain.toml` 与 `frontend/src-tauri/Cargo.lock` 管理。
- `CHANGELOG.md` 保存面向用户的版本变更。
- `.github/workflows/ci.yml` 校验锁文件、测试、前端构建和 Tauri crate。
- 推送 `vMAJOR.MINOR.PATCH` 标签会触发 `.github/workflows/release.yml`，发布跨平台桌面客户端、Web 静态 ZIP 和 SHA-256 校验和；后端由使用者自行部署。

完整发布步骤与签名说明见 [docs/releasing.md](docs/releasing.md)，Web 部署见 [docs/web.md](docs/web.md)，项目结构和数据流见 [docs/architecture.md](docs/architecture.md)。

## 数据集校验与可选内容指纹

Workbench 当前只登记目标检测数据。导入时选择真实标注格式或自动发现；没有标注时，
扫描结果的 `annotation_status` 为 `unannotated`，`source_format` 为 `null`。
未指定检查选项时采用 SDK 默认值：标注检查开启，图片完整解码检查关闭；导入界面可显式设置两项检查。
“检查图片”从持久化扫描结果恢复来源，仅检查已知图片、不重新解析标注，并保存新的统计与可处理成员；“刷新统计”沿用已保存的检查选项重新扫描目录。
列表、预览、转换、划分和快照 all/train/val/test 复用扫描结果。
标签转换只输出标签文件，不复制图片；任务成功后才能下载已有结果 ZIP，下载不会重新转换。
扫描、检查或快照发布失败时直接报错，保留旧完整记录、检查设置和快照引用，并清理本次未发布文件。
错误样本保留错误信息并从处理成员中排除，不能降级为背景图。未检查图片按扫描时的假定状态使用。

VOC／LabelMe 的类别按有效样本中首次出现的顺序生成；YOLO 保留实际类别 ID，
缺少名称时显示“未指定”，不阻止统计和划分。转换到需要类别名称的格式时须补齐映射。

文件内容指纹默认关闭。需要记录并检查有效图片及其关联标注的 SHA256 时，设置
`VISION_WORKBENCH_CONTENT_FINGERPRINTS=true`，或使用
`Settings(content_fingerprints=True)`，然后刷新发布新快照。
已保存内容哈希的历史快照继续进行内容校验。详情见 [dsetkit 集成说明](docs/dsetkit-upstream.md)。
