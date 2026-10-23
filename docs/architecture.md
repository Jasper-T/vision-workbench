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

所有 API 路由都只调用 Application Service，不直接组合 workspace、repository、dsetkit adapter 或 scheduler。当前 UI 仍使用的 API v1 作为传输协议保留，并由独立的 Application Service 适配；它不再暴露旧框架对象。`runtime.py`、聚合 `application/services.py` 等 Python 兼容模块和别名已经删除，不提供回退导入。Workbench 通过适配代码调用数据处理依赖，并维护产品错误消息与业务模型转换。Workbench 业务调用通过 `toolkit.build_services()` 显式创建容器。SDK 导入不初始化工作区或 SQLite；创建容器不会启动调度器，`start()` / `stop()` 或上下文管理器控制调度生命周期。HTTP lifespan 在启动时创建和启动容器，退出时停止调度器。停止调度器不会终止已经启动的训练子进程。

接口与依赖集成边界见 [dsetkit-upstream.md](dsetkit-upstream.md)。

## 连接协议

客户端保存一个版本化连接配置：后端基础 URL 与可选 Bearer Token。启动时先请求 `/api/handshake`，校验 API 版本和能力列表，再加载 `/api/overview`。普通请求、受保护图片、任务 ZIP 和 SSE 都由同一个客户端携带 Token，避免不同运行壳产生分叉逻辑。

API 健康检查 `/api/health` 保持公开，其他 `/api/*` 在设置 `VISION_WORKBENCH_API_TOKEN` 后统一要求 `Authorization: Bearer ...`。SSE 使用带认证的 `fetch` 流实现，因为浏览器原生 `EventSource` 不能设置 Authorization 请求头。

## 数据与任务边界

- 用户只能浏览 `VISION_WORKBENCH_DATA_ROOT` 内的后端目录，不向浏览器或桌面端上传数据集。只登记根目录 `images/` 配合标注目录、`train/images/` 配合分区标注目录，以及 `images/train/` 配合 `labels/train/` 的布局（val/test 同理）。不接受直接在分区目录中混放图片与标注；未识别的目录、嵌套文件及非所选格式文件不参与扫描或快照指纹。每个布局固定图片和标注的扫描位置，只读取直接子文件，不递归搜索；标签关联不能跨分区或目录深度回退。
- 新建数据集登记独立 ID 的元数据记录，不复制或修改源数据；同一真实路径禁止重复登记。生产部署建议将数据根目录只读挂载。
- 记录保存名称、版本、任务类型、审核与使用状态、描述、标签和带类型的自定义属性；当前仅支持目标检测。路径和标注格式在登记后固定。
- 统计在登记和显式刷新时保存为快照；普通列表与属性编辑不重新计算画像。路径异常不会移除记录，列表继续显示上次统计与路径状态。删除只移除记录及划分历史，被组合版本引用时拒绝删除。
- 扫描选项直接传给 SDK，Workbench 不定义另一套默认检查规则。SQLite 保存集合 Profile 的完整 JSON 文本，浏览与处理通过 `DatasetCollectionProfile.from_json()` 恢复；显式检查图片更新统计与有效成员，新快照保留自身扫描状态。图片检查使用 `Dataset.from_profile()` 恢复各来源扫描器，复用标注缓存，不修改旧 Profile。
- 数据集注册使用 dsetkit 的无副作用目录发现和格式注册表，多个标注源必须显式选择。导入格式仅包含 YOLO／VOC／LabelMe 或自动发现，未标注结果的格式为 null。注册时自动标记为 `annotated` 或 `unannotated`，也可显式确认 `partially_annotated`。部分标注必须选择已有标注格式；标注状态不由缺失标签比例推断。
- 已标注数据集通过 `open_dataset(...).profile()` 返回的 `DatasetCollectionProfile` 统计正样本、背景、无效图片、孤立标注及逐类别实例数，并互斥标记为 `positive_only`、`negative_only` 或 `mixed`；未标注数据集不设置样本构成。
- SDK 构建时区分原始路径清单、错误样本和有效处理视图；统计、预览、转换及快照成员只使用有效样本。损坏图片和不支持的标注不计为背景，错误信息单独保存。
- SQLite 数据库存于 `VISION_WORKBENCH_HOME/workbench.sqlite3`，使用 WAL、唯一约束、外键和事务保存物理记录、快照、逻辑版本及来源引用；按 ID 查询不再遍历 JSON 文件。
- 物理快照保存在 `physical-datasets/{dataset_id}/snapshots/{snapshot_id}`，包含 all/train/val/test 四个 TXT，逐行记录图片在后端的绝对路径；非原生数据的 train/val/test 清单为空。有效成员、类别 schema 和原生分组参与快照身份；文件内容指纹默认关闭，开启后仅对有效图片和关联标注计算 SHA256。身份未变化时复用快照。
- 原单源划分 API 的结果保存在独立的 `logical-splits/{dataset_id}/{split_id}`，固定引用物理快照，不修改物理清单。
- 逻辑数据集统一使用 `/api/v2/logical-datasets` 和 `services.logical_datasets`。创建操作同时发布记录与首个版本；`from_splits` 模式按已有独立划分组合来源。元数据读取、显示名称更新及版本读取也使用同一路径，旧 `/dataset-combinations` 入口已移除。已有版本载荷的 `combination_id` 字段保留原名，避免改写 SQLite 及冻结来源。
- 可复用逻辑数据集文件保存在 `logical-datasets/{logical_id}/revisions/{revision_id}`，每次发布独立的 all/train/val/test TXT；来源固定引用 snapshot ID。逻辑数据集可混搭多个类别 schema 一致的来源；随机模式按图片绝对路径去重后划分，原生模式对同集合按路径去重并拒绝跨集合路径交叉。
- 逻辑版本和物理快照的清单互不共享可变文件。创建逻辑版本、训练任务提交及实际启动前读取固定快照；快照保存了内容指纹时校验其已记录文件的内容，不重新发现成员或解析标注；源文件本身不复制、不冻结。数据库只提交完整发布的版本，文件生成或数据库提交失败时清理本次版本目录。
- 第一版只允许类别 ID、类别名称及顺序完全一致的物理数据集参与同一个组合，不执行类别映射。
- 训练任务通过 `logical_revision_ids` 数组引用多个固定逻辑版本，校验类别兼容后按原 train/val/test 归属合并。同集合按绝对路径去重，跨集合交叉拒绝，不重新随机分配。
- 训练任务独立生成 input/all.txt、train.txt、val.txt、test.txt、`data.yaml` 和包含各版本完整元数据的 `data-sources.json`。逻辑模块不依赖训练框架，不生成或暴露 YAML。训练随机种子、模型、超参数、增强与 GPU 请求均归训练任务所有。
- 任务创建在临时目录写入完整输入和任务记录后一次重命名发布，失败时清理临时目录。启动前从任务冻结的来源元数据校验物理快照，不追随逻辑数据集的最新版本。模型版本追踪所有所选逻辑 revision 和物理 snapshot。
- 训练任务列表、配置选项、输入快照、日志、指标与产物均通过认证 API 获取；前端任务页每 3 秒轮询任务和结果。
- Ultralytics 训练产物直接写入 `VISION_WORKBENCH_HOME/tasks/train/<task>`。
- 已完成任务通过认证接口打包为 ZIP，由 Web 或 Tauri 下载。
- 后端拒绝 `..`、绝对路径越界以及数据集树中的全部符号链接（包括失效链接）。

核心 API v2 层级如下：

```text
/api/v2/datasets                         POST 新建 / GET 列表
/api/v2/datasets/{dataset_id}            GET 详情 / PUT 更新属性 / DELETE 删除
/api/v2/datasets/{dataset_id}/refresh    POST 刷新统计
/api/v2/datasets/{dataset_id}/snapshots
/api/v2/datasets/{dataset_id}/splits
/api/v2/logical-datasets
/api/v2/logical-datasets/{logical_id}/revisions
/api/v2/training/tasks                   POST 创建 / GET 列表
/api/v2/training/tasks/options
/api/v2/training/tasks/{task_id}/inputs/{name}
/api/v2/models/{model_id}/versions
```

当前数据集注册表与任务队列面向单实例、单用户自托管使用。横向扩容前需要把状态迁移到共享数据库/对象存储，并引入用户级授权。

## 训练扩展目标（待实现）

数据集管理与训练采用两个业务模块，训练侧包含轻量的数据适配代码。数据集模块应能单独初始化而不创建训练调度器；训练执行应能消费外部准备的输入。当前 `TrainingTaskService` 仍直接查询逻辑版本、校验快照并生成 YAML，尚未完成职责拆分。

```text
数据集管理：物理记录、快照、逻辑版本、类别与划分
                         ↓ 公开查询与校验接口
训练输入准备：选择固定版本、组合来源、适配后端数据格式
                         ↓ 后端可消费的输入
任务管理与执行：排队、资源、启动、取消、状态与结果
```

数据集模块提供固定版本读取和快照一致性校验；训练输入准备通过这些公开接口获取数据，不直接访问数据集数据库。组合来源、格式转换与后端配置生成归训练侧适配代码。准备完成后，训练执行不再查询数据集模块；来源说明作为追溯信息保存，不成为运行依赖。

扩展时分别描述以下维度：

| 维度 | 当前支持 | 后续扩展示例 |
| --- | --- | --- |
| 视觉任务 | 目标检测 | 分类、实例分割、语义分割 |
| 训练后端 | Ultralytics | 选定的 DETR 训练实现或其他工具 |
| 模型配置 | 当前 YOLO 模型配置 | 各后端支持的模型与配置 |
| 作业类型 | 训练 | 评估、预测、模型导出 |

后端适配代码负责输入格式、启动方式、参数、指标和产物解析，并明确支持的视觉任务与作业类型。`data.yaml` 仅作为 Ultralytics 的标准输入入口，不作为所有后端的统一数据契约。训练准备既可从逻辑版本导出，也可接受外部准备的输入。

导出必须明确使用实时源文件还是复制后的稳定输入。固定版本和清单不会自动冻结图片与标注，所有引用文件仍需在执行环境中可访问。先实现 Ultralytics 的输入准备与执行边界，在接入第二个后端后再提取共用接口，不建立独立中间服务或预置通用插件系统。具体事项见 [TODO](../TODO.md)。

## 部署方式

训练输入适配、worker 配置和调度生命周期的待完善事项见 [TODO](../TODO.md)。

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

当前源码需要本地 dsetkit 的新增集合接口；安装或同步依赖后，运行 `bash scripts/use-local-dsetkit.sh ../dsetkit`。现有固定上游提交仍是旧基线，正式发布前必须更新为包含新接口的可获取提交，详见 [dsetkit-upstream.md](dsetkit-upstream.md)。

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
