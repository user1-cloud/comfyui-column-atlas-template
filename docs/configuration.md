# 配置

配置文件使用 YAML，`schema_version` 必须为 `1.x.y`，校验与加载顺序为：

1. 模板默认值
2. `atlas.yaml`（公开，提交）
3. `site.config.yaml` 的 `site` 块（公开，提交）
4. `atlas.local.yaml`（私有，gitignore，位于 `atlas.yaml` 同级目录）
5. 环境变量
6. 命令行参数

私有配置可以使用 `--local-config PATH` 指定；显式指定的文件不存在时启动报错，默认的 `atlas.local.yaml` 不存在则跳过。敏感值不会出现在日志中，`logs/atlas.log` 会自动脱敏。

## 公开配置示例

```yaml
schema_version: "1.0.0"

sources:
  local:
    # 保持为空；真实本机路径写入 atlas.local.yaml 或 ATLAS_LOCAL_ROOT
    root: ""

paths:
  output_dir: "./data"
  media_dir: "./public/media"
  state_dir: "./state"
  cache_dir: "./.cache"
  originals_dir: "./.originals"
  logs_dir: "./logs"

models:
  comfyui_root: null
  lora_dirs: []
  name_overrides: {}

media:
  thumbnail_max_width: 360
  preview_max_width: 1440
  webp_quality: 82

privacy:
  forbidden_strings: []

update:
  strict_mode: false
```

## 本机私有配置示例

```yaml
sources:
  local:
    root: "D:/Archive/columns"
models:
  comfyui_root: "D:/Apps/ComfyUI"
  # 或显式目录列表（优先于 comfyui_root 的默认扫描）
  # lora_dirs:
  #   - "E:/ComfyUI/models/loras"
  # name_overrides:
  #   "my-lora": "my_lora_v2.safetensors"
```

## 配置项

- `sources.local.root`：本地归档根目录，内含 `清单.json` 及各专栏文件夹（`专栏.md`、`正文_XX.png` 等）。设置后图鉴完全从本地读取，不访问在线接口；可被 `ATLAS_LOCAL_ROOT` 覆盖。
- `paths.*`：输出目录。`data/`、`public/media/`、`state/` 是公开生成物；`.cache/`、`.originals/`、`logs/` 不提交。
- `models.comfyui_root`：ComfyUI 根目录；仅检查 `models/loras`、`models/Lora`、`models/lora`，不递归扫描其他目录。可由 `ATLAS_COMFYUI_ROOT` 覆盖，或使用 `atlas update --comfyui-root`。
- `models.lora_dirs`：显式 LoRA 目录列表（多个目录按顺序合并）；可被 `ATLAS_LORA_DIRS`（路径分隔符分隔）或重复的 `--lora-dir` 覆盖。未提供任何模型目录时模型状态为 `not_checked`，已有公开状态会保留。
- `models.name_overrides`：按 LoRA 标记名覆盖本地匹配文件名；同名文件存在多个候选时不猜测，记录冲突并保持 `not_checked`。
- `media.thumbnail_max_width`、`media.preview_max_width`、`media.webp_quality`：WebP 缩略图与预览图生成参数；不生成多套尺寸。
- `site`：站点标题、描述、默认语言、语言列表与子路径 `base`；通常放在 `site.config.yaml` 中。
- `privacy.forbidden_strings`：额外禁止出现在公开数据、日志和预览图元数据中的字符串。
- `update.strict_mode`：任何 `partial` / `degraded` 或解析/本地读取失败都返回非零退出码，适合 CI。

本工具不进行在线 C 站匹配，也没有 CivitAI 相关配置项；页面上的 C 站搜索链接仅按模型名推算，不保证存在对应模型。

## 环境变量覆盖

| 变量 | 覆盖项 |
| --- | --- |
| `ATLAS_LOCAL_ROOT` | `sources.local.root` |
| `ATLAS_COMFYUI_ROOT` | `models.comfyui_root` |
| `ATLAS_LORA_DIRS` | `models.lora_dirs` |
| `ATLAS_OUTPUT_DIR` / `ATLAS_MEDIA_DIR` / `ATLAS_STATE_DIR` / `ATLAS_CACHE_DIR` / `ATLAS_ORIGINALS_DIR` / `ATLAS_LOGS_DIR` | 对应输出目录 |
| `ATLAS_BASE` | `site.base` |
| `ATLAS_STRICT_MODE` | `update.strict_mode` |
| `ATLAS_TEMPLATE_DIR` | `build` 时模板检出目录回退 |
| `ATLAS_PNPM` | 构建时使用的 pnpm 命令 |

环境变量在 YAML 中也可用 `${VAR}` 或 `${VAR:-default}` 展开；未设置且无默认值的变量会给出 warning。

## 初始路径

`output_dir`、`media_dir`、`state_dir`、`cache_dir`、`originals_dir`、`logs_dir` 默认位于站点目录下的 `data/`、`public/media/`、`state/`、`.cache/`、`.originals/`、`logs/`。

## 校验提示

- `schema_version` 主版本必须为 `1`。
- `media.thumbnail_max_width` 必须在 `16–4096`，`preview_max_width` 在 `64–8192`，`webp_quality` 在 `1–100`。
- `site.locales` 会自动去重；`default_locale` 必须在 `locales` 中。
- `site.base` 会自动补全首尾 `/`。
- 旧配置中残留的未知字段会被拒绝加载，请删除未使用字段。