# ComfyUI Column Atlas Template

通用模板仓库：把 B 站账号的 ComfyUI 专栏图文整理成可静态部署的「专栏图鉴」。架构按三层解耦：

```text
第三层 采集层   atlas collect / atlas sync（本地手动运行）
        抓取自己 B 站账号的所有动态（投稿视频、cv 专栏、opus 图文、转发、纯文字等）→ 下载原图/封面到 .originals/ → 更新 data/articles/ 里的标题、时间与图片清单
            │  只给原图与专栏骨架，不解析
            ▼
第二层 解析层   atlas parse column|all|image
        解析图片中的 ComfyUI prompt/workflow → 提示词、LoRA（含本地文件/SHA256）、基础模型 → 写回该专栏数据库记录
            │  解析报错/警告只停留在本层输出与本地日志；数据库里空就是空
            ▼
第一层 网页层   atlas publish / atlas build
        只读取 data/ 数据库 → 派生 articles.index.json、models.index.json、search/、manifest.json 与 WebP 预览图 → 构建 Astro 静态站
        首页有默认开启的“仅显示含工作流的”筛选，卡片显示“x 张带工作流 / 共 x 张”；另有基于 GitHub 提交记录的更新日志页
        网页不做任何解析，也不显示解析状态、错误或“未检测/未检查”等字样
```

模板仓库只包含通用能力：采集器、解析器、站点数据发布器、前端源码、Schema、i18n、测试、虚构夹具与站点骨架；**不包含**任何真实 UID、真实专栏数据、真实图片、本机路径或维护者身份信息。

## 三层命令

| 层 | 命令 | 说明 |
| --- | --- | --- |
| 采集 | `atlas collect` | 抓取配置 UID 的 B 站所有动态（视频、cv 专栏、opus 图文、转发、纯文字等，按动态/opus id 自动去重），下载原图或封面到 `.originals/`，更新专栏记录中的标题/时间/图片清单（不解析） |
| 采集 | `atlas collect --archive-root DIR` | 导入以前下载好的本地归档（`清单.json` + 专栏文件夹），同样只登记元数据和原图 |
| 解析 | `atlas parse column UID/ARTICLE_ID [--image FILE ...]` | 解析该专栏的原图（或显式传入按顺序对应的图片文件），把结果写回该专栏 JSON |
| 解析 | `atlas parse all [--force]` | 解析数据库中全部专栏 |
| 解析 | `atlas parse image FILE ...` | 独立解析任意图片并输出 JSON，不读写任何网站数据库；无需站点配置 |
| 网页 | `atlas publish [--dry-run] [--no-media] [--force-media]` | 从数据库派生索引/搜索/清单、渲染缺失的 WebP 预览图、校验并隐私扫描 |
| 网页 | `atlas build` | 基于已发布的 `data/` 构建静态站到 `dist/` |
| 组合 | `atlas validate` / `atlas privacy-scan` / `atlas all` | 校验、隐私扫描、`publish + validate + build + privacy-scan` |
| 组合 | `atlas sync` | **手动一键**：采集（B 站账号）→ 解析有变化的专栏 → 发布。仅在本地手动运行，**不放进 GitHub Actions，也不安排定时任务** |

站点骨架自带手动脚本 `sync.ps1`（在站点根目录运行 `.\sync.ps1`，等价于 `atlas sync` + `atlas all`）。

## 环境准备

需要 Python 3.11+（推荐 3.12）、[uv](https://docs.astral.sh/uv/)、Node.js 22.23.4+（Astro 7 要求，推荐 24）与 pnpm。

```bash
uv sync --extra dev
pnpm --dir frontend install --frozen-lockfile
```

Windows PowerShell 下可用 `uv run atlas ...` 或 `.venv\Scripts\atlas.exe ...`。

## 初始化站点仓库

```bash
uv run atlas init-site ../my-atlas-site \
  --title "我的 ComfyUI 专栏图鉴" \
  --comfyui-root "D:/Apps/ComfyUI" \
  --template-repo <owner>/comfyui-column-atlas-template \
  --ref v2.1.1
```

- `--comfyui-root` 写入被 `.gitignore` 忽略的 `atlas.local.yaml` 的 `models.comfyui_root`（仅解析层使用）。
- 站点 `atlas.yaml` 的 `sources.bilibili.uids` 填写自己的 B 站 UID；登录 Cookie 只从环境变量 `BILIBILI_COOKIE` 读取。
- 请把 `template.lock.json` 的 `repository` 改成实际发布的模板仓库地址。

## 网页数据库与手工编辑

- `data/articles/<uid>/<article_id>.json` 是数据库唯一真源：标题、作者 UID、发布时间、原文链接、图片列表，以及每张图的 `prompt_entries`、`lora_usages`（含 `model_key`/`marker`/`filename`/`sha256`/权重/栈顺序）、`base_models`、`derivatives`。
- 可以直接手工编辑这些 JSON（比如自己写提示词、补 LoRA 或增加图片），然后运行 `atlas publish`（或 `atlas all`）重新派生索引与预览图。
- 没有数据的字段直接留空：`prompt_entries: []`、`lora_usages: []`、`base_models: []`、`derivatives: null`。数据库里**不存在**解析状态、错误、警告、`has_workflow`、`local_status` 或 `report.json`。
- 解析层的诊断（损坏图片、JSON 损坏、原图缺失等）只出现在 `atlas parse ...` 的命令输出、退出码与本地 `logs/atlas.log` 中。

## 解析层说明

- `atlas parse column UID/ARTICLE_ID`：
  - 不带 `--image` 时，按专栏中每张图的 `original_url` 到 `.originals/` 本地原图库查找原图并解析；
  - 带 `--image FILE` 时，按顺序对应专栏中的图片（数量必须与专栏图片数一致），可解析任意本地图片；
  - 每张图的结果写入：`width`/`height`、`prompt_entries`、`lora_usages`、`base_models`；未能解析的图片写空数组，不写错误。
- LoRA 解析：在 `models.comfyui_root` 的 `models/loras|Lora|lora` 或显式 `--lora-dir` 中按标记名找文件并计算 SHA-256，得到 `lora_sha256_<hash>`；找不到本地文件时用 `lora_name_<规范化标记>` 且 `filename`/`sha256` 为空。模型标识缓存在 `.cache/parser_models.json`，未配置 ComfyUI 目录时沿用缓存。
- 解析缓存按图片内容 SHA-256 + `PARSER_VERSION` 存放在 `.cache/metadata_cache.json`；`--force` 可忽略缓存重解析。

## 前端

- Astro 静态生成 + Svelte 5 islands（搜索、筛选、灯箱、模型总表）；Tailwind CSS v4 浅色圆角风格。
- 首页：统计（专栏/图片/模型/作者）、搜索、作者筛选、专栏卡片；不显示任何解析统计。
- 专栏详情：全部正文图、提示词折叠、逐图 LoRA 卡片（标记、文件名、SHA256、权重、C 站按哈希搜索链接，无有效哈希时退回模型名搜索）、基础模型；无数据的区块显示中性的空提示。
- 模型总表：模型 / 文件名 / SHA256 / 使用次数 / 使用记录（子行可展开），支持关键字与作者筛选；无“本地状态”列。
- 默认语言位于根路径，其他语言位于 `/<locale>/`；所有资源经 `withBase()` 适配 GitHub Pages 子路径。
- 时间统一按访客本机时区显示：静态 HTML 用固定回退时区（`Asia/Shanghai`）渲染，保证构建产物与构建机器所在时区无关；浏览器加载后由 `localizeTimes()` 和岛屿组件按访客设备时区重绘提交时间、发布日期、构建时间，更新日志与首页的“按月分组”也随之切换。

## 测试

```bash
uv run pytest          # 全部使用虚构夹具与临时目录，不访问网络
pnpm --dir frontend test
pnpm --dir frontend build
```

端到端夹具脚本（仅用于测试/演示，全部为虚构数据，包含一个无任何元数据的专栏）：

```bash
python scripts/build_fixture_site.py --out .fixture-site --build
pnpm --dir frontend e2e
```

## 文档

- [docs/configuration.md](docs/configuration.md)：配置项与环境变量
- [docs/data-schema.md](docs/data-schema.md)：数据库与公开数据 Schema v2
- [docs/deployment.md](docs/deployment.md)：GitHub Actions 与 Pages 部署（仅校验/部署，不采集不解析）
- [docs/migration.md](docs/migration.md)：从旧版（v1）站点/本地归档迁移
- [docs/privacy.md](docs/privacy.md)：隐私边界与扫描规则

## 版权

专栏文字、图片与提示词版权归原作者所有。站点仅整理公开信息并保留来源与原图链接，不声称获得额外授权；如需下架或纠错请通过站点公开的纠错入口联系维护者。