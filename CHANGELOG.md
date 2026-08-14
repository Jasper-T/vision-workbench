# Changelog

本项目的显著变更记录在此文件中。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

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

[Unreleased]: https://github.com/Jasper-T/vision-workbench/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Jasper-T/vision-workbench/releases/tag/v0.1.0
