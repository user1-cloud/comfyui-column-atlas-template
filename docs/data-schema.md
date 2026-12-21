# 公开数据 Schema（v1）

公开数据位于站点仓库的 `data/` 目录，由 `atlas update` 生成、`atlas validate` 校验。所有文件都带 `schema_version: "1.0.0"`；主版本必须为 `1`，前端加载 `manifest.json` 时会校验并在不兼容时让构建失败。

机器可读的 JSON Schema 位于模板仓库 `schemas/v1/`，可重新导出：

```bash
atlas export-schemas --out schemas/v1
```

导出文件：`manifest.schema.json`、`authors.schema.json`、`article-index.schema.json`、`article-detail.schema.json`、`models-index.schema.json`、`search.schema.json`、`report.schema.json`、`build-info.schema.json`。

## 文件布局

| 文件 | 说明 |
| --- | --- |
| `data/manifest.json` | 站点元信息、统计摘要、语言列表、各文件相对路径清单 |
| `data/authors.json` | 作者列表：`uid`、`name`、`profile_url`、`avatar_url` |
| `data/articles.index.json` | 已发布专栏摘要数组（用于首页、构建期静态路由与卡片） |
| `data/articles/<uid>/<article_id>.json` | 单篇专栏完整公开详情（全部正文图及其解析结果） |
| `data/models.index.json` | 模型总表：模型级记录 + 逐条 `usages` 反查 |
| `data/search/<locale>.json` | 构建期生成/前端加载的本地搜索索引文档 |
| `data/report.json` | 本次更新的完整性报告（状态、计数、问题列表） |
| `build-info.json`（站点根） | 构建时写入的模板版本与生成时间，由前端可选读取 |

`manifest.files.search` 是 `locale -> 相对 data/ 的路径` 映射（如 `"zh-CN": "search/zh-CN.json"`）；`manifest.files.article_files` 列出全部详情文件相对 `data/` 的路径。

## 排序规则

- 专栏按发布时间升序（无发布时间时排在前面），同一时间按数字 ID、再按作者 UID 排序，不使用 UID 分组。
- 图片按正文出现顺序编号，`ordinal` 从 `0` 开始；`workflow_image_count` 为含有效工作流的图片数。
- 模型按规范化标记名、`model_key` 排序；使用记录按作者、专栏、图片序号等确定性顺序排列。

## 核心对象

### Manifest

```json
{
  "schema_version": "1.0.0",
  "generated_at": "2026-01-01T00:00:00+08:00",
  "site": {
    "default_locale": "zh-CN",
    "locales": ["zh-CN", "en"],
    "base": "/",
    "title": "My ComfyUI Atlas",
    "description": ""
  },
  "counts": {
    "articles_published": 2,
    "articles_excluded_without_workflow": 1,
    "images_total": 4,
    "images_failed": 0,
    "models_total": 3,
    "models_not_checked": 3
  },
  "files": {
    "search": { "zh-CN": "search/zh-CN.json", "en": "search/en.json" },
    "article_files": ["articles/900000000001/1000001.json"]
  }
}
```

### 专栏详情 `ArticleDetail`

- 顶层：`schema_version`、`article_id`、`author_uid`、`author_name`、`title`、`url`、`published_at`、`updated_at`、`cover_image_id`、`workflow_image_count`、`image_count`、`images`。
- 每张图片 `images[]`：
  - `image_id`：`img_<sha256 前 12 位>`；`ordinal`；`original_url`（B 站托管原图链接）；`width`/`height`（可为 `null`）。
  - `has_workflow`、`parse_status`：`ok`、`no_workflow`、`no_prompt_entries`、`malformed_json`、`corrupt`、`unsupported`。
  - `derivatives`：`{ "thumbnail": {path,width,height}, "preview": {path,width,height} }` 或 `null`。`path` 形如 `media/thumb/<image_id>.webp`、`media/preview/<image_id>.webp`，实际文件在站点 `public/media/...`。
  - `prompt_entries[]`：`role`（`positive`/`negative`/其他）、`text`、`source_node_id`。只有 `has_workflow` 为真时才可能非空；没有工作流时为空数组，不伪造提示词。
  - `lora_usages[]`：`model_key`、`enabled`、`stack_order`、`strength_model`、`strength_clip`、`source_node_id`。
  - `base_models[]`：`kind`、`name`。
- 只有至少一张图片含有效 `prompt` 工作流的专栏会进入公开数据；进入后展示其全部正文图片，无工作流图片也会保留并明确标记。

### 专栏摘要 `ArticleSummary`

用于 `articles.index.json`：`article_id`、`author_uid`、`title`、`url`、`published_at`、`updated_at`、`cover_image_id`、`workflow_image_count`、`image_count`、`thumbnail`、`preview`。`thumbnail`/`preview` 是封面图的衍生图信息或 `null`。

### 模型总表 `ModelRecord`

- `model_key`：匹配到哈希时为 `lora_sha256_<64位>`，否则 `lora_name_<规范化标记>`。
- `marker`：提示词/节点中出现的 LoRA 标记名；`local_filename`、`sha256` 可空。
- `local_status`：`present` | `missing` | `not_checked`。
- `civitai_status`：`exact` | `derived` | `unmatched` | `not_checked` | `query_failed`。
- `civitai`：`{model_name, version_name, model_url, version_url, base_model}` 或 `null`；`base_model` 在模型行中可由 C 站信息或使用图片的底模归并。
- `usages[]`：每条包含 `author_uid`、`article_id`、`image_id`、`strength_model`、`strength_clip`；前端反查时关联作者名、专栏标题与图片序号。

### 搜索索引 `SearchFile`

```json
{
  "schema_version": "1.0.0",
  "locale": "zh-CN",
  "documents": [
    {
      "id": "900000000001:1000001",
      "title": "示例专栏",
      "author": "示例作者",
      "text": "标题 作者 模型标记 底模 提示词摘要",
      "models": ["film-grain-xl"],
      "author_uid": "900000000001",
      "article_id": "1000001",
      "published_at": "2000-01-01T00:00:00+08:00",
      "thumbnail_path": "media/thumb/img_xxx.webp"
    }
  ]
}
```

前端使用 MiniSearch 在浏览器端对 `title`、`author`、`text`、`models` 建立索引；搜索索引文件随 `dist/data/` 一起发布。

### 完整性报告 `Report`

- `status`：`complete` | `partial` | `degraded` | `failed`。
- `counts`：与 `manifest.counts` 相同。
- `issues[]`：`scope`、`code`、`message`、`entity`、`retryable` 等；只包含脱敏后的错误码与说明，不包含 Cookie、请求头、绝对路径或堆栈。

## 隐私不变量

- 不保存原始 `prompt`/`workflow` JSON 全量，只保存解析后的提示词文本、LoRA 用量、栈顺序与底模名。
- 不包含本地绝对路径、Cookie、Token、维护者身份或异常堆栈。
- 图片只发布重新编码并剥离元数据的 WebP 派生图，保留指向 B 站的 `original_url` 外链。
- `atlas validate` 会校验 Schema、内部引用（如 `usage.model_key`、`cover_image_id`、文章文件列表）、`media/` 引用存在性与路径安全。

## 版本升级策略

- 同一主版本 `1.x` 内只做向后兼容的可选字段追加；前端与校验器按主版本判断兼容性。
- 破坏性字段变更必须提升主版本并同步导出新的 `schemas/v2/`，同时更新前端加载器与迁移说明。