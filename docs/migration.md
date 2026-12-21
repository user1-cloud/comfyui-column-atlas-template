# 旧原型数据迁移

`atlas migrate legacy` 把旧版图鉴原型留下的 JSON / SQLite 数据只读导入新 Schema，复用已有模型哈希与 C 站匹配结果，并保持重复执行幂等。

```bash
# 先预览（不写任何文件）
atlas migrate legacy --source ./legacy-data --dry-run

# 正式导入；可重复执行
atlas migrate legacy --source ./legacy-data

# 指定配置/私有配置
atlas migrate legacy --source ./legacy-data --config atlas.yaml --local-config atlas.local.yaml
```

旧目录仅被读取，不会被修改或删除。导入前建议先备份站点仓库的 `data/`、`state/`、`public/media/`。

## 支持的输入

递归扫描 `--source` 下的：

- `*.json`：数组，或对象中的 `articles` / `items` / `columns` / `list` / `records` / `data`，以及 `models`（数组或 `标记名 -> 对象` 映射）。
- `*.sqlite` / `*.sqlite3` / `*.db`：按表名启发式识别：
  - `articles` / 含 `article` 或 `column` 且不含 `image` 的表作为专栏表；
  - 含 `image` 的表作为图片表（通过 `article_id`/`cv_id`/`cvid`/`aid`/`column_id` 关联）；
  - 含 `lora` 且不含 `model` 的表作为 LoRA 用量表；
  - 表名恰为 `models` / `lora_models` / `model_info` 的表作为模型元数据表。
  - 以 `{` 或 `[` 开头的字符串列会尝试解析为 JSON。

无法读取的 JSON/SQLite 会记录 `LEGACY_JSON_UNREADABLE` / `LEGACY_SQLITE_UNREADABLE` 问题并继续，不会中断其他文件。

## 字段映射

### 专栏

- 必需：`article_id`（或 `cv_id`/`cvid`/`aid`/`id`）与作者 UID（`author_uid`/`uid`/`mid`/`author_id`）。缺少 UID 的条目记录 `LEGACY_ARTICLE_MISSING_UID` 并跳过。
- 可选：`title`、`url`（缺省为 `https://www.bilibili.com/read/cv<id>`）、`author_name`、`published_at`/`publish_time`/`ctime`（Unix 时间戳会转换为 `+08:00` ISO 字符串）、`updated_at`/`mtime`。
- 图片列表 `images` / `imgs` / `image_list`，或从 `image_urls` 生成。

### 图片

- `original_url` / `url` / `image_url` / `img_src` / `src`；`width`、`height`。
- 本地文件：`local_path` / `file` / `path`（相对 `--source`，越出目录或绝对路径会被忽略）。存在本地文件时会读取 PNG/WebP 元数据：计算 SHA-256、提取 `prompt` 工作流（提示词、LoRA、基础模型）并在非 dry-run 时渲染脱敏 WebP 缩略图/预览图。
- 已解析字段：`prompt_entries`（`role`/`text`/`source_node_id`），或 `prompt`（字符串/对象）、`positive`、`negative` 等。
- `parse_status`：`ok`、`no_workflow`、`no_prompt_entries`、`malformed_json`、`corrupt`、`unsupported`；只有 `parse_status == "ok"` 且存在提示词条目才视为有效工作流。
- 旧 `derivatives` 仅当目标文件确实存在于新 `public/media/` 下才保留，否则置空等待重新生成。

### LoRA 与模型

- 图片级 `lora_usages` / `loras` / `models`（列表、字符串或 `名称 -> 权重/对象` 映射）；也支持专栏级 `loras` 应用于首张有提示词的图片。
- 权重：`strength_model` / `weight` / `strength`；`strength_clip` / `strengthTwo`；缺省 `strength_clip` 跟随 `strength_model`。`enabled: false` 的记录跳过。
- 模型键与新版一致：
  - 有合法 SHA-256（64 位十六进制）时用 `lora_sha256_<sha>`；
  - 否则优先用旧模型元数据或已有状态中同标记名的哈希生成 `lora_sha256_<sha>`；
  - 再否则用 `lora_name_<规范化标记>`。
- 旧模型元数据（`name`/`marker`/`filename`/`lora_name`，`sha256`、`local_filename`、`local_status`、`civitai_status`、`civitai`）会被复用；非法状态归一为 `not_checked`。已有 `state/models` 中的 C 站结果、哈希与本地文件名不会丢。

## 过滤与幂等

- 没有任何有效工作流图片的专栏不进入公开数据（计入 `articles_excluded_without_workflow`），若此前已存在同 ID 专栏会从公开数据移除。
- 已存在的其他专栏保留并参与模型 `usages` 重建；同 ID 专栏按新解析结果更新。
- 第二次运行若内容一致，报告 `articles_imported: 0`、`articles_unchanged: N`，且 `changed_files` 为空。
- 只有非 dry-run 且 Schema/引用/媒体校验通过时才写 `data/`、`public/media/` 与 `state/`；`state.columns` 中记录 `source_hash: "legacy"`，`adapter_versions.legacy: "1"`。

## 输出报告

CLI 输出 JSON（已脱敏）：

```json
{
  "status": "ok",
  "source_files": 1,
  "articles_imported": 1,
  "articles_unchanged": 0,
  "articles_excluded_without_workflow": 1,
  "images_total": 1,
  "models_total": 1,
  "changed_files": ["manifest.json", "articles/900000000001/2000001.json"],
  "deleted_files": []
}
```

- `status`：`ok` | `dry-run` | `failed`。
- 校验失败时退出码为 `2`，报告包含 `error` 与最多 10 条 `errors`，不写任何文件。
- 报告与公开数据中不会包含旧目录的绝对路径、本地文件名路径（只保留基础文件名）或 Cookie。

## 限制

- 旧数据若缺少真实创作版权信息、作者名或提示词文本，迁移不会补全或臆造，之后可通过重新 `atlas update` 抓取公开专栏补齐。
- 旧版中与新版语义不兼容的自定义字段会被忽略；如需保留请先扩展 Schema 并更新本迁移脚本。
- 迁移完成后建议执行：

  ```bash
  atlas validate
  atlas build
  atlas privacy-scan
  ```