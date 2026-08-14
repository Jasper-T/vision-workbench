# dsetkit 0.5.0 集成边界

项目固定使用 dsetkit 0.5.0 的正式发布提交。Workbench 的任务、版本和 API 状态不进入 dsetkit；通用数据集能力优先调用 dsetkit，再由 Application Service 组合成产品用例。

## 已由 dsetkit 提供并接入

### 数据集画像

Workbench 使用 `Dataset.profile()` 获取图片、正样本、背景图、无效图片、标注文件、孤立标注、实例数和逐类别实例数。API 直接暴露这些计数，数据集详情页显示正样本、背景、无效图片和孤立标注。

`annotation_status` 和互斥的 `sample_composition` 仍是 Workbench 产品标签：前者由是否选中标注源决定，后者根据 profile 结果归类为 `positive_only`、`negative_only` 或 `mixed`。

### 类别 schema 检查

逻辑数据集组合直接调用：

```python
result = compare_class_schemas(left_names, right_names, mode="strict")
```

只有类别 ID、名称和顺序完全相同才能组合，不进行隐式排序或类别映射。

### 数据集发现与格式注册表

后端目录浏览和数据集导入使用 `discover_dataset()` 与格式 registry，不再维护 `FORMAT_DIRS` 或图片后缀快照。本地 `python/` 工具不属于产品源码。

数据集采用 dsetkit 0.5.0 的标准布局：根目录下必须存在 `images/`。支持 YOLO `labels/`、VOC `Annotations/`、`xmls/`、`Xmls/`，以及 LabelMe `Jsons/`、`labelme/`、`Labelme/`。发现多个标注目录时不会静默选择，用户必须显式指定格式。

## 仍适合上游：partition 合并与泄漏检查

dsetkit 已支持 `split_paths()` 和 `save_split_txts()`，但尚未提供多个既有 split 的安全合并。Workbench 当前保留：

- 同一 split 内的重复图片检查；
- train、val、test 之间的交叉泄漏检查；
- 多个物理数据集 split 的逻辑合并。

未来适合由 dsetkit 提供无持久化语义的 `combine_partitions(...)`。Workbench 继续负责 combination/revision ID、目录结构、引用保护和 Ultralytics adapter 文件。

## 不应上游的逻辑

- dataset ID、display name 和 `dataset.json`
- split 历史版本及后端绝对路径策略
- combination/revision 持久化
- Ultralytics `data.yaml` 的任务快照
- GPU 分配、训练队列和任务状态机
- FastAPI DTO、HTTP 错误和 Token 权限
- 模型版本、训练结果归档及下载
