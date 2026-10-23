# dsetkit 集成与发布边界

Workbench 通过 dsetkit 的通用 API 处理数据，保留物理记录、快照和逻辑版本的持久化、来源追踪及训练业务。

## 本地联调与正式依赖

正式依赖为 dsetkit 0.6.1，固定到已发布提交
`93c0f1704b0a5f34b9bf1ae11c96ec42ac82b5c2`。`pyproject.toml` 与 `uv.lock`
使用同一 Git 引用，正常安装不依赖相邻工作树：

```bash
uv sync --locked --extra test
uv run --no-sync pytest -q
uv run --no-sync vision-workbench-api
```

需要修改 SDK 联调时，可显式替换为本地 editable 安装：

```bash
bash scripts/use-local-dsetkit.sh ../dsetkit
uv run --no-sync vision-workbench-api
```

脚本默认使用 `.venv/bin/python`，可通过 `VISION_WORKBENCH_PYTHON` 指定其他环境。
相邻仓库路径只用于本地联调，不属于发布依赖。后续 `uv sync --locked` 会恢复固定 Git 依赖；
继续联调时使用 `uv run --no-sync`。包版本元数据可能滞后于 editable 源码，排查时须同时检查
`dsetkit.__file__` 和安装来源。发布验证应在独立环境中从锁文件安装，避免覆盖开发环境。

## 扫描与恢复接口

`open_dataset(...).profile()` 返回 `DatasetCollectionProfile`，其 `sources` 为单来源
`DatasetProfile`，`members` 记录有效样本的分区，`partition_stats` 保留分区统计（包括空分区）。
Workbench 将完整 `profile.export()` JSON 文本保存到 SQLite，并通过
`DatasetCollectionProfile.from_json(text)` 恢复；`as_dict()` 仅是统计摘要，不能代替完整状态。

显式图片检查对每个来源调用 `Dataset.from_profile(source).check_images()`，再由
`DatasetCollection(checked_sources, splits=...)` 形成新的集合结果。恢复不读取源文件，
图片检查不重新解析标注。原 Profile 和历史快照保持不变；只有显式刷新统计才重新发现目录并扫描。
Workbench 的物理扫描直接来自 `open_dataset`，每个原生分区对应一个来源。

## Workbench 的调用边界

Workbench 通过适配代码调用所需的数据扫描、格式转换和路径划分接口。
适配代码负责产品错误消息、进度、取消及业务模型转换；依赖内部实现和功能规划由依赖仓库维护。

Workbench 自行维护以下业务状态：

- 物理数据集记录、类别配置、审核与使用状态。
- SQLite 元数据、快照与逻辑版本、来源关系及引用保护。
- all/train/val/test 清单、发布事务及历史版本。
- 训练输入、调度、模型版本、结果归档与 API 认证。

## Workbench 的数据约定

物理数据集登记后按不可变来源使用；更新内容应使用独立目录登记新记录。
Workbench 将检查选项直接传给 SDK，未指定时采用 SDK 默认值。导入界面可设置标注检查和图片检查；
“检查图片”从已有扫描事实生成新结果，刷新统计则重新扫描目录。SQLite 保存扫描状态，普通操作不再扫描源目录。
扫描结果区分原始路径、可处理成员和错误样本。Workbench 的统计、预览、转换及划分使用有效成员，
包括合法背景图；关闭图片检查时图片按正常样本假定使用。错误样本不能降级为背景。已有快照和逻辑版本不重写。

导入仅接受真实标注格式或自动发现。未标注结果使用 `annotation_status="unannotated"` 和空格式。
VOC／LabelMe 类别按有效样本中类别名首次出现的顺序生成，不使用外部 names 重排；YOLO 保存实际 ID 和可空名称，缺少名称只提示。

Workbench 仅登记规定位置的 images 与标注目录，保留原生 train/val/test 归属。
额外未分组图片不自动加入原生划分；跨来源混搭保留明确的来源与类别配置。
数据集树中存在符号链接、特殊文件或无法安全写入清单的路径时拒绝登记。

## 可选文件内容指纹

`VISION_WORKBENCH_CONTENT_FINGERPRINTS` 默认关闭，也可通过
`Settings(content_fingerprints=True)` 为新快照开启。开启时仅计算有效图片及其关联标注的 SHA256。
关闭时不读取文件计算内容哈希，不能保证发现同路径下仍然有效的内容替换。
快照 API 的 `content_fingerprints` 字段说明该快照是否保存了文件内容摘要。
已保存内容哈希的历史快照继续按原强度校验，不受当前全局开关影响。

0.2.0 的物理记录和快照采用新的扫描状态结构，不兼容旧记录；旧工作区应在独立的新工作区重新登记来源。

列表与属性读取使用已保存统计和预览。清单与内容摘要不会复制或冻结源文件；
扫描和内容校验也不是原子文件系统快照。备份需覆盖 SQLite 和 Workbench 清单，源数据另行维护。
