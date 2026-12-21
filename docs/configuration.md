# 配置参考

站点仓库只需要两个公开配置文件：`atlas.yaml`（抓取、路径、模型、媒体、更新策略）与 `site.config.yaml`（站点标题、语言、`base`）。私有设置放在 `atlas.local.yaml` 或环境变量中，前者已被站点 `.gitignore` 忽略。

## 配置层与优先级

从高到低依次合并，高优先级覆盖低优先级：

1. 命令行参数（`--uid`、`--comfyui-root`、`--lora-dir`、`--output-dir`、`--cache-dir`、`--strict`、`--base`）
2. 环境变量
3. `atlas.local.yaml`（默认读取站点目录下的同名文件；也可用 `--local-config` 指定）
4. `site.config.yaml` 的 `site` 块（标题、描述、默认语言、语言列表、`base`）
5. `atlas.yaml`
6. 模板默认值

路径类配置若写成相对路径，一律相对**配置文件所在目录**解析。

## `atlas.yaml` 示例

```yaml
schema_version: "1.0.0"
sources:
  bilibili:
    uids:
      - "900000000001"      # 占位示例；真实站点初始化时写入自己的 UID
    page_size: 30
    request_interval_ms: 1200
    timeout_s: 20
    max_retries: 3
    cookie_env: BILIBILI_COOKIE
paths:
  output_dir: ./data
  media_dir: ./public/media
  state_dir: ./state
  cache_dir: ./.cache
  originals_dir: ./.originals
  logs_dir: ./logs
models:
  comfyui_root: null
  lora_dirs: []
  civitai_base_url: https://civitai.red
  civitai_cache_days: 7
  name_overrides: {}
media:
  thumbnail_max_width: 360
  preview_max_width: 1440
  webp_quality: 82
site:
  default_locale: zh-CN
  locales: [zh-CN, en]
  base: /
  title: My ComfyUI Atlas
  description: ""
privacy:
  forbidden_strings: []
update:
  strict_mode: false
  civitai_query_enabled: true
```

### 字段说明

- `sources.bilibili.uids`：字符串数组。支持 `${BILIBILI_UID}` 占位符：未设置环境变量时不会报错，只会给出警告并把该 UID 视为未配置；初始化后请写入真实 UID，或通过 `ATLAS_UIDS` / `--uid` 注入。
- `sources.bilibili.cookie_env`：保存 Cookie 的环境变量名，默认 `BILIBILI_COOKIE`。Cookie 只从环境读取，**不要**写入任何配置文件。
- `paths`：公开输出目录与私有缓存/原图/状态/日志目录。日志、`.cache`、`.originals` 必须保持忽略；`data/` 与 `public/media/` 可提交。
- `models.comfyui_root`：ComfyUI 根目录。留空则不做本地模型匹配，已有状态不变，新模型标记为 `not_checked`。
- `models.lora_dirs`：显式 LoRA 目录列表，会覆盖根目录推导。只检查 `models/loras`、`models/Lora`、`models/lora`，不会递归扫描整块磁盘。
- `models.civitai_base_url`：CivitAI 兼容的 by-hash API 基址；留空则完全跳过查询（状态 `not_checked`）。`name_overrides` 可为标记名配置展示覆盖。
- `media`：缩略图/预览图最大宽度与 WebP 质量；原图永不发布。
- `privacy.forbidden_strings`：额外禁止出现在公开产物中的字符串（额外隐私扫描规则）。
- `update.strict_mode`：为 `true` 时，任何降级/部分失败都会让 `update` 返回非零退出码；`--strict` 可临时开启。

## `site.config.yaml` 示例

```yaml
site:
  default_locale: zh-CN
  locales: [zh-CN, en]
  base: /
  title: 我的 ComfyUI 专栏图鉴
  description: 公开专栏中的 ComfyUI 工作流与 LoRA 用量索引
```

- 默认语言页面位于根路径，其余语言位于 `/<locale>/`；`locales` 必须包含 `default_locale`。
- `base` 用于 GitHub Pages 项目子路径，例如 `/my-atlas-site/`。构建时会同步到 Astro 的 `base`，前端所有内部链接与媒体地址都经过 `withBase()`。
- `about.md` 文案按语言放在 `content/<locale>/about.md`，缺失或为空会导致构建失败。

## 环境变量

| 变量 | 作用 |
| --- | --- |
| `BILIBILI_UID` | 替换配置中的 `${BILIBILI_UID}` |
| `BILIBILI_COOKIE` | B 站 Cookie（或 `cookie_env` 指定的变量） |
| `ATLAS_UIDS` | 逗号分隔的 UID 列表，覆盖配置 |
| `ATLAS_COMFYUI_ROOT` | 覆盖 ComfyUI 根目录 |
| `ATLAS_LORA_DIRS` | 使用系统路径分隔符（Windows 为 `;`）连接多个 LoRA 目录 |
| `ATLAS_OUTPUT_DIR` / `ATLAS_MEDIA_DIR` / `ATLAS_STATE_DIR` / `ATLAS_CACHE_DIR` / `ATLAS_ORIGINALS_DIR` / `ATLAS_LOGS_DIR` | 覆盖对应路径 |
| `ATLAS_BASE` | 覆盖站点 `base` |
| `ATLAS_STRICT_MODE` | 覆盖严格模式 |
| `ATLAS_CIVITAI_BASE_URL` | 覆盖 CivitAI 兼容查询基址 |
| `ATLAS_TEMPLATE_DIR` | 模板仓库检出目录（找不到 `site/.atlas-template` 时使用） |
| `ATLAS_PNPM` | 指定执行前端构建的 pnpm 可执行文件 |
| `ATLAS_SITE_DIR` / `ATLAS_OUT_DIR` / `ATLAS_TEMPLATE_VERSION` | 通常由 `atlas build` 注入前端，不需要手工设置 |

## 私有本地配置 `atlas.local.yaml`

适合放本机路径，例如：

```yaml
models:
  comfyui_root: "D:/Apps/ComfyUI"
  lora_dirs:
    - "D:/Apps/ComfyUI/models/loras"
```

不要把 Cookie 写入该文件；即使它被忽略，也仍建议只使用环境变量。

## Windows / pnpm 提示

- 前端目录的 `pnpm-workspace.yaml` 固定了 `nodeLinker: hoisted`、`packageImportMethod: copy` 并允许 `esbuild`/`sharp` 的安装脚本，避免 Windows 上 pnpm 创建符号链接出现“句柄无效”错误；Linux CI 同样适用。
- 若通过代理或镜像安装依赖，可在本机设置 `npm_config_registry`，不要提交个人 `.npmrc` 中的私有 registry/token。
- 本地验证构建：`atlas build --config <site>/atlas.yaml --template-dir <template>`。