# ComfyUI Column Atlas Template

通用模板仓库：把 B 站专栏中带 ComfyUI `prompt` 工作流元数据的图片整理成可静态部署的「专栏图鉴」。

模板仓库只包含通用能力：采集脚本、工作流解析、模型匹配、静态前端源码、Schema、i18n、测试、虚构夹具、站点骨架和 GitHub Actions 工作流。它**不包含**任何真实 UP 主 UID、真实专栏数据、真实图片、本机路径、Cookie 或维护者身份信息。

## 架构

- **模板仓库（本仓库）**：`src/comfyui_column_atlas/` Python CLI + `frontend/` Astro/Svelte 前端 + `site-skeleton/` 站点骨架。
- **真实网页仓库**：只保存公开配置（`atlas.yaml`、`site.config.yaml`）、`template.lock.json`、生成后的脱敏数据 `data/`、缩略图/预览图 `public/media/`、脱敏状态 `state/`、站点文案与部署工作流。通过 `template.lock.json` 锁定模板版本，不复制模板源码。

## 环境准备

需要 Python 3.11+（推荐 3.12）、[uv](https://docs.astral.sh/uv/)、Node.js 20+ 与 pnpm。

```bash
uv sync --extra dev
pnpm --dir frontend install --frozen-lockfile
```

Windows PowerShell 下可用 `uv run atlas ...` 或 `.venv\Scripts\atlas.exe ...`。

## 初始化真实网页仓库

```bash
uv run atlas init-site ../my-atlas-site --uid 900000000001
```

站点骨架包含：`atlas.yaml`、`site.config.yaml`、`template.lock.json`、`content/{zh-CN,en}/about.md`、`.github/workflows/{validate,update-data,deploy-pages}.yml`、`.gitignore`、`README.md`、`ATTRIBUTION.md`。

`init-site` 会把 `--uid` 写入公开配置；不传时保留 `${BILIBILI_UID}` 环境变量占位符。请把 `template.lock.json` 的 `repository` 改成你实际发布的模板仓库地址。

## 配置

完整说明见 [docs/configuration.md](docs/configuration.md)。优先级从高到低：

1. 命令行参数
2. 环境变量（`ATLAS_UIDS`、`ATLAS_COMFYUI_ROOT`、`ATLAS_LORA_DIRS`、`ATLAS_OUTPUT_DIR` 等）
3. `atlas.local.yaml`（被 `.gitignore` 忽略的私有本地配置）
4. `atlas.yaml`（可公开配置）
5. 模板默认值

- UID 使用字符串，数组配置重复传参：`--uid 900000000001 --uid 900000000002`，或 CLI/环境变量覆盖配置文件。
- ComfyUI：`--comfyui-root DIR` 或重复的 `--lora-dir DIR`；只给根目录时只检查 `models/loras`、`models/Lora`、`models/lora`，不递归扫描整盘。没有 ComfyUI 时模型状态为 `not_checked`，已有公开状态保持不变。
- Cookie：仅通过 `BILIBILI_COOKIE`（或 `sources.bilibili.cookie_env` 指定变量）注入；未配置时尝试公开访问，失败则保留旧数据并标记降级。
- CivitAI 查询基址通过 `models.civitai_base_url` 配置（示例为 `https://civitai.red`），留空即不查询。

## 一键更新

```bash
# 完整更新：抓取 B 站 -> 解析工作流 -> 本地模型匹配 -> C 站查询 -> 生成数据
uv run atlas update

# 多 UID 覆盖配置文件
uv run atlas update --uid 900000000001 --uid 900000000002

# 只预览变化，不写公开数据、状态、媒体和缓存
uv run atlas update --dry-run

# 完全离线：只用本地缓存和已有查询结果
uv run atlas update --offline

# 跳过 B 站抓取，仍允许 C 站查询
uv run atlas update --skip-fetch

# 按阶段强制重建：metadata / hash / civitai / media / export
uv run atlas update --force metadata --force civitai

# 校验数据、引用完整性、媒体文件
uv run atlas validate

# 构建纯静态站点（可指定 Pages 子路径）
uv run atlas build --base /my-atlas-site/

# 一次完成 update + validate + build + privacy-scan
uv run atlas all

# 独立隐私扫描（扫描站点公开文件与构建目录 dist）
uv run atlas privacy-scan

# 从旧原型迁移（只读旧目录，重复执行幂等）
uv run atlas migrate legacy --source ./legacy-data
```

`--dry-run` 可读取网络与本地缓存进行计算，但不写任何持久文件，并输出脱敏变更预览。

## 前端

- Astro 静态生成 + Svelte 5 islands（搜索、筛选、灯箱、模型总表）。
- Tailwind CSS v4，浅色圆角风格。
- `frontend/src/i18n/{zh-CN,en}/index.ts` 通过类型与运行时双校验保证键/占位符一致，缺键在构建/测试阶段失败。
- 首页、专栏详情（全部正文图 + 提示词折叠 + 逐图 LoRA 卡片）、模型总表（模型级一行、使用记录子行、权重单列）、关于页。
- 默认语言位于根路径，其他语言位于 `/<locale>/`；所有资源经 `withBase()` 适配 GitHub Pages 子路径。
- 本地预览构建产物：`pnpm --dir frontend preview`，或 `node frontend/scripts/serve-static.mjs`（默认托管 `.fixture-site/dist`，仅监听 `127.0.0.1`）。

## 数据与隐私

- 公开数据 schema 见 [docs/data-schema.md](docs/data-schema.md)，JSON Schema 导出在 `schemas/v1/`。
- 原图只保存在本地忽略目录 `.originals/`，站点只发布清除元数据后的 WebP 缩略图与预览图，并保留 B 站原图外链。
- 只发布至少有一张图片含有效 `prompt` 工作流的专栏；合格专栏展示全部正文图，无工作流图片明确标记且不伪造提示词。
- 公开 JSON 不保存原始工作流全文、绝对路径、Cookie 或异常堆栈。
- 隐私扫描覆盖公开 JSON、HTML、JS、CSS、source map、构建日志及衍生图片元数据，详见 [docs/privacy.md](docs/privacy.md)。
- 单个 UID/专栏/图片/模型失败不会中断其他任务；有旧数据时保留最后有效版本。

## 测试

```bash
uv run pytest          # 全部使用虚构夹具与临时目录，不访问网络
pnpm --dir frontend test
pnpm --dir frontend build
```

端到端夹具脚本（仅用于测试/演示，全部为虚构数据）：

```bash
python scripts/build_fixture_site.py --out .fixture-site --build   # 新建夹具站点并构建
python scripts/build_fixture_site.py --into ../my-atlas-site       # 向已有站点写入夹具数据（不改 atlas.yaml）
pnpm --dir frontend test          # Vitest：i18n/格式化/模型/搜索/数据加载/组件
pnpm --dir frontend typecheck     # astro check
pnpm --dir frontend e2e           # Playwright 冒烟（需先构建夹具并安装浏览器）
```

## 模板升级

真实网页仓库只修改 `template.lock.json` 的 `ref`（Release 标签或提交 SHA），重新运行 `validate`、`update`、`privacy-scan` 与 `build` 即可，不需要合并模板源码。

## 旧原型迁移

见 [docs/migration.md](docs/migration.md)：只读盘点 → 新 Schema 过滤 → 模型哈希/C 站结果复用 → 幂等导入。

## 部署

见 [docs/deployment.md](docs/deployment.md)：模板 CI/Release、站点 `validate.yml`、`update-data.yml`、`deploy-pages.yml`，最小权限与机器人提交身份。

## 版权

专栏文字、图片与提示词版权归原作者所有。站点仅保留来源标识与 B 站原链接，不声称获得额外授权；如需下架或纠错请通过站点公开的纠错入口联系维护者。