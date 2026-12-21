# 数据库与公开数据 Schema（v2）

`data/` 目录同时是**网页数据库**和前端读取的数据源。所有文件 `schema_version: "2.0.0"`；前端加载 `manifest.json` 时会校验主版本为 `2`。机器可读 JSON Schema 位于 `schemas/v2/`：

```bash
atlas export-schemas --out schemas/v2
```

## 文件布局

| 文件 | 归属 | 说明 |
| --- | --- | --- |
| `data/articles/<uid>/<article_id>.json` | **数据库（真源，可手改）** | 单个专栏完整记录：标题、作者、时间、原文链接、全部正文图片及其提示词/LoRA/基础模型/预览图信息 |
| `data/authors.json` | **数据库（真源，可手改）** | 作者表：`uid`、`name`、`profile_url`、`avatar_url` |
| `data/articles.index.json` | 派生（`atlas publish`） | 专栏摘要数组：首页卡片与构建期路由；附带派生的 `has_workflow`（至少一张图有提示词/LoRA/基础模型）与 `workflow_image_count`（带工作流的图片数），供首页筛选与卡片文案使用；数据库记录本身不存这两个字段 |
| `data/models.index.json` | 派生（`atlas publish`） | 模型总表：从各专栏 `lora_usages` 聚合出的模型记录与 `usages` 反查 |
| `data/search/<locale>.json` | 派生（`atlas publish`） | 浏览器端搜索索引文档 |
| `data/manifest.json` | 派生（`atlas publish`） | 站点元信息、计数、文件清单 |
| `public/media/{thumb,preview}/<image_id>.webp` | 派生（`atlas publish`） | 剥离元数据的 WebP 缩略图/预览图 |
| `build-info.json`（站点根） | 派生 | 模板版本与发布时间（不进入 `data/` 核心数据） |

`atlas publish` 不会生成 `report.json`，数据库中也不存在任何解析状态、错误、警告或“未检测/未检查”字段。

更新日志页 `changelog/` 在 `atlas build` 时读取站点仓库的 GitHub 提交与 Release 记录（仓库从 `git remote origin` 或 `ATLAS_GITHUB_REPO` 识别，可选 `GITHUB_TOKEN` 提高 API 限额），结果只作为构建期输入缓存在 `.cache/github-changelog.json`，不写入 `data/`。

## 核心对象

### 专栏记录 `ArticleDetail`

```json
{
  "schema_version": "2.0.0",
  "article_id": "1000001",
  "author_uid": "900000000001",
  "title": "Synthetic Column",
  "url": "https://www.bilibili.com/read/cv1000001",
  "opus_id": "2000000000000000001",
  "published_at": "2000-01-01T00:00:00+08:00",
  "updated_at": null,
  "cover_image_id": "img_001",
  "image_count": 1,
  "images": [
    {
      "image_id": "img_001",
      "ordinal": 0,
      "original_url": "https://example.invalid/image.png",
      "width": 1024,
      "height": 1024,
      "derivatives": {
        "thumbnail": { "path": "media/thumb/img_001.webp", "width": 360, "height": 360 },
        "preview": { "path": "media/preview/img_001.webp", "width": 1024, "height": 1024 }
      },
      "prompt_entries": [
        { "role": "positive", "text": "synthetic prompt", "source_node_id": "10" },
        { "role": "negative", "text": "", "source_node_id": "11" }
      ],
      "lora_usages": [
        {
          "model_key": "lora_sha256_<64-hex>",
          "marker": "synthetic-lora",
          "filename": "synthetic-lora.safetensors",
          "sha256": "<64-hex>",
          "enabled": true,
          "stack_order": 0,
          "strength_model": 0.8,
          "strength_clip": 0.8,
          "source_node_id": "20"
        }
      ],
      "base_models": [
        { "kind": "checkpoint", "name": "synthetic-checkpoint.safetensors" }
      ]
    }
  ]
}
```

说明：

- **没有解析状态字段**：一张图没有可解析元数据时，`prompt_entries`、`lora_usages`、`base_models` 就是空数组 `[]`，`derivatives` 可以为 `null`。
- LoRA 用量自带模型信息：`model_key`（有本地哈希时为 `lora_sha256_<64位>`，否则 `lora_name_<规范化标记名>`）、`marker`、`filename`（仅文件名，可空）、`sha256`（可空）；权重保留 `strength_model` 与 `strength_clip`，被 bypass/静音的节点不进入启用列表。
- 手工编辑时只需遵守字段名；缺少的数组字段会被当作空数组对待（`atlas publish` 会规范化写回）。
- `cover_image_id` 决定卡片封面；为空时取第一张图。

### 作者 `Author`

`uid`、`name`、`profile_url`、`avatar_url`（可空）。`atlas publish` 会为缺少作者记录的 UID 自动补一条 `UID <uid>` 占位记录。

### 专栏摘要 `ArticleSummary`（articles.index.json）

`article_id`、`author_uid`、`title`、`url`、`published_at`、`updated_at`、`cover_image_id`、`image_count`、`thumbnail`、`preview`。按发布时间降序（最新在前），同一时间按数字 ID、作者 UID 降序。

### 模型总表 `ModelRecord`（models.index.json）

- `model_key`、`kind`（`lora`）、`marker`、`filename`（可空）、`sha256`（可空）。
- `usages[]`：`author_uid`、`article_id`、`image_id`、`stack_order`、`strength_model`、`strength_clip`、`source_node_id`。
- 没有 `local_status` 字段；页面只展示已知的文件名/哈希，并按 SHA256 哈希生成 CivitAI 模型版本查询链接（无有效哈希时才退回按 `marker` 搜索），附免责声明，不做在线匹配。
- 模型排序：`marker` 小写字典序、`model_key`。

### 搜索索引 `SearchFile`

`locale` + `documents[]`：`id`（`uid:article_id`）、`title`、`author`、`text`（标题/作者/模型标记/底模/提示词摘要）、`models`、`author_uid`、`article_id`、`published_at`、`thumbnail_path`。

### 清单 `Manifest`

```json
{
  "schema_version": "2.0.0",
  "site": { "default_locale": "zh-CN", "locales": ["zh-CN", "en"], "base": "/", "title": "...", "description": "..." },
  "counts": { "articles": 2, "images": 3, "models": 2, "authors": 1 },
  "files": {
    "authors": "authors.json",
    "articles_index": "articles.index.json",
    "models_index": "models.index.json",
    "search": { "zh-CN": "search/zh-CN.json", "en": "search/en.json" },
    "article_files": ["articles/900000000001/1000001.json"]
  }
}
```

## 隐私不变量

- 不保存原始 `prompt`/`workflow` JSON 全量；只保存解析后的提示词文本、LoRA 用量、栈顺序与底模名。
- 不包含本地绝对路径、凭证、Token、维护者身份或异常堆栈。
- `original_url` 只是来源外链；原图只保存在本地忽略目录 `.originals/`，站点仅发布剥离元数据的 WebP 派生图。
- `atlas validate` 校验 Schema、引用完整性（`model_key`、`cover_image_id`、文件列表）与 `media/` 引用存在性；`atlas publish` 在写入前执行校验与隐私扫描。