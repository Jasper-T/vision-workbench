# Changelog

本项目的显著变更记录在此文件中。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.2.0] - 2026-10-23

### Added

- 物理数据集元数据管理、不可变扫描快照、来源追踪及可选文件内容指纹。
- SQLite 事务保存数据集、快照和逻辑版本，并保护已被引用的物理来源。
- 独立逻辑数据集 API、多源固定快照、历史 revision 和独立 all/train/val/test 清单。
- 训练任务支持选择多个固定逻辑版本，保存独立输入、来源元数据和训练配置；真实训练的待完善项见 TODO.md。

### Changed

- 固定使用 dsetkit 0.6.1 已发布提交，正常安装不再需要本地 SDK 工作树。
- 使用 DatasetCollectionProfile 的完整 JSON 保存和恢复扫描结果；统计、预览、转换和划分复用有效成员。
- 显式图片检查从保存的来源 Profile 恢复扫描器，不重新解析标注；刷新沿用已保存检查选项。
- VOC／LabelMe 类别按有效样本首次出现顺序生成；YOLO 保留稀疏真实 ID，未命名类别仍可统计和划分，需名称的转换要求显式映射。
- 标签转换只输出标签，成功后提供已有结果 ZIP 下载，不复制图片或重新转换。

### Fixed

- 扫描、图片检查、快照文件或数据库发布失败时保留旧完整记录、检查设置和历史引用，清理未发布文件。
- 原生划分保留有效成员、空分区和跨分区同名样本，历史快照不随新扫描改变。

### Removed

- 旧 dataset-combinations API、单值训练来源字段及过时 SDK 扫描接口，不提供兼容转发。
- 旧 JSON 工作区和旧扫描载荷的兼容读取；升级须使用新状态目录重新登记来源，保留原工作区备份。

## [0.1.0] - 2026-08-14

### Added

- React、TypeScript、Vite 与 Tauri 2 共用的一套远程客户端 UI，覆盖桌面与 Web。
- 统一 `HttpEngineClient`、后端能力握手、Bearer Token 认证、SSE 任务事件、结果下载及受限的后端目录浏览。
- 数据集注册、画像与 split 历史，支持已标注/未标注以及正样本、负样本、混合样本分类。
- 标签严格兼容、可复用且带只读 revision 的逻辑数据集组合，并可派生 Ultralytics `data.yaml`。
- 文件持久化训练队列、CPU/GPU 资源探测、自动或手动 GPU 分配、任务执行快照和模型版本注册。
- 独立前端与后端 Docker 镜像、Compose 持久卷，以及前端、后端和一体化部署脚本。
- Windows、Linux、macOS 客户端和 Web 静态包的 GitHub Release 自动构建及 SHA-256 校验。
- uv、npm、Rust 锁定环境和持续集成检查。

### Changed

- 后端采用 Domain、Application、Infrastructure、API 四层模块化单体，并通过 `build_services()` 统一装配。
- dsetkit 升级到 0.5.0，统一使用公开的数据集发现、画像与类别 schema API。
- Web 与 Tauri 只负责界面和远程 API 访问，不包含本地算法引擎或 Python sidecar。
- 数据集、划分历史、任务结果、日志、模型权重和本地 Python 工具全部移出代码仓库。
- Release 只发布客户端与 Web 静态资源；后端由使用者独立部署。
- 后端镜像固定使用 CUDA 12.9.2/cuDNN 开发环境及匹配的 PyTorch `cu129` 构建。

### Removed

- 旧 Python sidecar、本机目录操作以及旧框架兼容模块。
- 旧单文件数据集索引、重复实现的 dsetkit 能力和 `data/history` 演示运行时文件。
- 已失效的离线翻转/旋转增强入口；数据增强统一由 Ultralytics 在训练阶段在线执行。

[Unreleased]: https://github.com/Jasper-T/vision-workbench/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Jasper-T/vision-workbench/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Jasper-T/vision-workbench/releases/tag/v0.1.0
