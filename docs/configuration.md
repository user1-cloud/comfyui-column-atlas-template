# 配置

配置文件使用 YAML，`schema_version` 必须为 `2.x.y`。加载优先级从高到低：

1. 命令行参数
2. 环境变量
3. `atlas.local.yaml`（私有，gitignore，位于 `atlas.yaml` 同级目录）
4. `site.config.yaml` 的 `site` 块（公开）
5. `atlas.yaml`（公开）
6. 模板默认值

私有配置可用 `--local-config PATH` 指定；显式指定的文件不存在时启动报错，默认的 `atlas.local.yaml` 不存在则跳过。日志写入 `logs/atlas.log` 并自动脱敏。

## 公开配置示例（atlas.yaml）

```yaml
schema_version: "2.0.0"

sources:
  bilibili:
    uids: ["123456789"]          # 自己的 B 站 UID；可用 ATLAS_UIDS / --uid 覆盖
    request_interval_ms: 1200    # 请求间隔
    max_retries: 3               # HTTP 重试次数（风控退避另有上限）
    cookie_env: "BILIBILI_COOKIE" # 可选登录 Cookie 的环境变量名（不写入仓库）
    timeout_s: 20.0
    page_size: 30
    max_images_per_article: 10   # 每个图文最多下载的图片数，超出不下载，优先保留含工作流的图
    api_base: "https://api.bilibili.com"
    web_base: "https://www.bilibili.com"

paths:
  output_dir: "./data"           # 网页数据库与派生索引
  media_dir: "./public/media"    # WebP 预览图
  cache_dir: "./.cache"          # 私有缓存（忽略）
  originals_dir: "./.originals"  # 原图库，按 SHA-256 存放（忽略）
  logs_dir: "./logs"             # 日志（忽略）

models:
  comfyui_root: null             # 解析层用；真实值写 atlas.local.yaml
  lora_dirs: []
  name_overrides: {}

media:
  image_max_width: 960
  webp_quality: 82

privacy:
  forbidden_strings: []
```

## 本机私有配置示例（atlas.local.yaml）

```yaml
models:
  comfyui_root: "D:/Apps/ComfyUI"
  # 或显式目录列表（优先于 comfyui_root 的默认扫描）
  # lora_dirs:
  #   - "E:/ComfyUI/models/loras"
  # name_overrides:
  #   "my-lora": "my_lora_v2.safetensors"
```

## 配置项说明

- `sources.bilibili.uids`：采集层要抓取的 B 站账号 UID 列表（字符串）。采集层会抓取该账号的全部动态：主页动态流（`/x/polymer/web-dynamic/v1/feed/space`，WBI 签名，覆盖投稿视频、cv 专栏、opus 图文、转发、纯文字等），并用 cv 专栏接口（`/x/space/wbi/article` + `/x/article/view`）与 opus 图文接口（`/x/polymer/web-dynamic/v1/opus/feed/space` + `/x/polymer/web-dynamic/v1/opus/detail`）补齐与去重；对应关系通过专栏记录里的 `opus_id` 去重，纯 opus 记录的 `article_id` 即其 `opus_id`。
- `sources.bilibili.max_images_per_article`：单个图文/专栏/动态最多下载并收录的图片数（默认 10）。超过上限时只挑出上限张，优先保留开头字节疑似含 ComfyUI 工作流元数据的图片（`class_type`），其余按原始顺序补足；未选中的图片不会下载。
- `sources.bilibili.cookie_env`：环境变量名；当该环境变量存在时，采集层把它作为 Cookie 请求头发送。Cookie 不会被写入任何配置、数据或日志。
- `paths.output_dir`：`data/`，既是网页数据库（`articles/<uid>/<id>.json`、`authors.json`），也存放 `atlas publish` 派生的索引。
- `paths.media_dir`、`media.*`：WebP 派生图输出目录与尺寸/质量参数。
- `paths.cache_dir`、`paths.originals_dir`、`paths.logs_dir`：私有目录，不提交。
- `models.comfyui_root`：ComfyUI 根目录；只检查 `models/loras`、`models/Lora`、`models/lora`，不递归扫描其他位置。
- `models.lora_dirs`：显式 LoRA 目录（优先于 `comfyui_root`）。
- `models.name_overrides`：按 LoRA 标记名指定本地文件名。同名多文件且无法区分时不猜测，保留已知缓存或退化为名称模型键。
- `site`：站点标题、描述、默认语言、语言列表与 `base`；通常写在 `site.config.yaml`。
- `privacy.forbidden_strings`：额外禁止出现在公开数据、日志和预览图中的字符串。

## 环境变量

| 变量 | 覆盖项 |
| --- | --- |
| `ATLAS_UIDS` | `sources.bilibili.uids`（逗号分隔） |
| `ATLAS_COMFYUI_ROOT` | `models.comfyui_root` |
| `ATLAS_LORA_DIRS` | `models.lora_dirs`（路径分隔符分隔） |
| `ATLAS_OUTPUT_DIR` / `ATLAS_MEDIA_DIR` / `ATLAS_CACHE_DIR` / `ATLAS_ORIGINALS_DIR` / `ATLAS_LOGS_DIR` | 对应目录 |
| `ATLAS_BASE` | `site.base` |
| `ATLAS_TEMPLATE_DIR` | `build` 时模板检出目录回退 |
| `ATLAS_PNPM` | 构建时使用的 pnpm 命令 |
| `BILIBILI_COOKIE` | 采集层可选登录 Cookie（变量名由 `cookie_env` 决定） |

YAML 中也可使用 `${VAR}` / `${VAR:-default}` 展开；未设置且无默认值会给出 warning。

## 默认路径

未显式配置时相对 `atlas.yaml` 所在目录：`data/`、`public/media/`、`.cache/`、`.originals/`、`logs/`。

## 校验

- `schema_version` 主版本必须为 `2`；旧版 `1.x` 配置（含 `sources.local`、`state_dir`、`update`）会被拒绝，请按 docs/migration.md 调整。
- `media.image_max_width` 64–8192（单张 WebP 的最大宽度，默认 960），`webp_quality` 1–100。
- `site.locales` 自动去重，`default_locale` 必须在其中，`site.base` 自动补全首尾 `/`。
- 未知字段会被拒绝加载。