# 构建、CI 与部署

整体分两个仓库：

- **模板仓库**：Python CLI、前端源码、站点骨架、测试、Actions 与文档；不保存真实站点数据。
- **站点仓库**：由 `atlas init-site` 初始化，保存公开配置、生成数据、站点文案与站点 Actions；通过 `template.lock.json` 锁定模板版本。

## 模板仓库本地验证

```bash
# Python：lint / 格式 / 类型 / 测试
uv pip install --system -e ".[dev]"     # 或在已有 venv 中执行
ruff check src tests scripts
ruff format --check src tests scripts
mypy src
pytest -q

# 前端：类型检查、单元测试、构建
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend typecheck
pnpm --dir frontend test

# 工作流静态检查与隐私扫描
python scripts/check_workflows.py
atlas privacy-scan --root .

# 合成夹具站点端到端（无网络、全部虚构数据）
python scripts/build_fixture_site.py --out .fixture-site --build
atlas validate --config .fixture-site/atlas.yaml
atlas privacy-scan --root .fixture-site

# Playwright 冒烟测试（需先准备夹具站点与浏览器）
pnpm --dir frontend exec playwright install chromium
pnpm --dir frontend e2e
```

本地没有对应 Playwright Chromium 版本时，可复用系统浏览器通道：设置 `PLAYWRIGHT_CHANNEL=msedge`（Windows 自带 Edge）或 `chrome`。CI 中固定安装 Chromium。

夹具脚本支持：

```bash
python scripts/build_fixture_site.py --out DIR [--title "..."] [--build]
python scripts/build_fixture_site.py --into <site-repo> [--build]   # 不覆盖站点 atlas.yaml
```

脚本只使用虚构 UID（`9000000000xx`）、虚构作者与 `*.invalid` 域名，生成两篇有效专栏、一篇无工作流被排除的专栏及 3 个模型，用于测试筛选、详情灯箱、模型总表与报告页。

## 模板仓库 Actions

### `.github/workflows/ci.yml`

触发：`pull_request`、推送到 `main`、`workflow_call`。顶层权限仅 `contents: read`。

- `python`：安装 `.[dev]`，运行 ruff、ruff format --check、mypy、pytest。
- `frontend`：pnpm 12.3.4 + Node 22，`install --frozen-lockfile`、`typecheck`、`test`。
- `e2e`：生成 `.fixture-site` 并构建，安装 Playwright Chromium，执行 `pnpm --dir frontend e2e`，上传 `data/` 与 `dist/` 作为临时产物（保留 7 天）。
- `hygiene`：运行 `scripts/check_workflows.py` 与 `atlas privacy-scan --root .`。

### `.github/workflows/release.yml`

触发：推送 `v*` 标签（标签必须等于包版本 `v{__version__}`）。发布时校验工作流、构建 wheel/sdist，导出 `schemas/v1/*.json`，用 `softprops/action-gh-release@v2` 创建 Release 并生成发布说明。

### `scripts/check_workflows.py`

检查模板与站点骨架的全部工作流 YAML：

- 仅允许受控触发器，禁止 `pull_request_target`、`workflow_run`；
- 必须有顶层 `permissions`，`actions/*` 引用必须固定版本或 40 位 SHA；
- 触发 `pull_request` 的工作流不得引用 `secrets`；
- `deploy-pages.yml` 必须使用 `github-pages` environment、并发组、`upload-pages-artifact` 且 `path: dist`，且不引用 `secrets`。

## 站点仓库 Actions

`atlas init-site` 会复制以下两个工作流（无需手写）。站点 Actions 只负责校验与 Pages 部署，**不抓取数据、不提交数据、不需要任何 secrets**；数据更新始终在本地完成并提交生成物。

### `validate.yml`

- 触发：`pull_request`、`workflow_dispatch`。
- 顶层权限仅 `contents: read`，无任何 secrets。检出站点与模板（按 `template.lock.json` 的 `repository`/`ref` 检出到 `.atlas-template`），安装模板 CLI 与前端依赖。
- 依次运行 `atlas validate`、前端测试、`atlas build`、`atlas privacy-scan`，用于 PR 兜底。

### `deploy-pages.yml`

- 触发：推送到 `main`、`workflow_dispatch`。
- 顶层权限仅 `contents: read`，`build` job 运行 `validate`、前端测试、`build`、`privacy-scan`，然后用 `actions/configure-pages` 与 `actions/upload-pages-artifact` 上传 `dist`。
- `deploy` job 依赖 `build`，environment 为 `github-pages`，仅授予 `pages: write` 与 `id-token: write`，使用 `actions/deploy-pages@v4` 发布。

## 首次上线步骤

1. 将模板仓库发布到 GitHub（或内部 Git 服务），创建标签（如 `v1.3.0`），确保 `release.yml` 产出 Release。
2. 在本地初始化站点仓库：

   ```bash
   atlas init-site ../my-atlas-site \
     --title "我的 ComfyUI 专栏图鉴" \
     --local-root "D:/Archive/columns" \
     --comfyui-root "D:/Apps/ComfyUI" \
     --template-repo <owner>/comfyui-column-atlas-template \
     --ref v1.3.0
   ```

3. 编辑 `content/zh-CN/about.md` 与 `content/en/about.md`（纠错联系方式、数据说明）。
4. 在本地运行 `atlas update`，确认 `data/`、`state/`、`public/media/` 已生成，再运行 `atlas validate` 与 `atlas privacy-scan`；只提交这些公开生成物与公开配置，不提交 `atlas.local.yaml`、`.cache/`、`.originals/`、`logs/`。
5. 配置 GitHub 仓库：
   - Settings → Pages → Source 选择 **GitHub Actions**；
   - 不需要配置任何 Cookie 或抓取相关 secrets；
   - 若模板仓库是私有的，给站点仓库配置只读部署密钥/Token，使 Actions 能检出模板；
   - 若站点使用项目子路径，确认 `site.config.yaml` 的 `base` 为 `/<repo>/`（Actions 使用仓库配置的 `base`）。
6. 推送到 `main`，等待/运行 `deploy-pages.yml` 发布。
7. 查看站点「关于 → 数据完整性报告」，确认状态为“完整”或了解已知降级项。

## 日常更新与模板升级

- 数据更新：在本地保存新的归档内容后运行 `atlas update --config <site>/atlas.yaml`，依次执行 `validate`、`build`、`privacy-scan`，提交 `data/ state/ public/media/` 并推送；`deploy-pages.yml` 会自动重新构建并发布。GitHub Actions 不会定时抓取数据。
- 模板升级：修改站点 `template.lock.json` 的 `ref` 为新的 Release 标签或提交 SHA，提交 PR；`validate.yml` 会用新模板验证数据与构建。无需把模板源码复制进站点。

## 常见问题

- **Pages 子路径资源 404**：检查 `site.config.yaml` 的 `base` 是否与实际路径一致（首尾都会自动补 `/`）。
- **前端构建失败提示缺少数据/文案**：先运行 `atlas update`，并确认 `content/<locale>/about.md` 存在且非空。
- **Windows 安装依赖报句柄无效**：确认 `frontend/pnpm-workspace.yaml`（`nodeLinker: hoisted`、`packageImportMethod: copy`）与 `allowBuilds` 未被删改。
- **隐私扫描失败**：查看 JSON 输出中的 `rule`、`file`、`line`，清理对应公开产物或日志后重新生成；不要通过把敏感文件加入忽略列表来绕过公开目录的扫描。