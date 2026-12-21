# 部署

## 仓库分工

- **模板仓库**：Python CLI（采集/解析/发布）、前端源码、站点骨架、测试、文档与自身 CI/Release 工作流；不保存真实站点数据。
- **站点仓库**：由 `atlas init-site` 初始化，保存公开配置、网页数据库与派生数据、站点文案与部署工作流；通过 `template.lock.json` 锁定模板版本。

## 数据更新只在本地手动进行

采集、解析、发布都是维护者在本机手动运行的命令（或站点根目录手动运行 `sync.ps1` / `atlas sync`）：

- 不配置定时任务，不放进 GitHub Actions，也不需要任何后台服务。
- GitHub Actions 只负责校验与部署，**不抓取、不解析、不提交数据、不接触 Cookie/secrets**。
- 更新流程：本机运行采集/解析/发布命令 → `atlas all` 校验并构建 → 提交 `data/` 与 `public/media/` → 推送后由 Pages 工作流部署。

## 模板仓库 Actions

- `ci.yml`：Python 格式/lint/类型检查与 pytest；前端格式/类型检查与 Vitest；用虚构夹具生成数据并构建；Playwright smoke；隐私扫描与工作流检查。
- `release.yml`：有版本标签时复跑测试并导出 `schemas/v2/`；Release 不包含任何站点数据。

## 站点仓库 Actions

`atlas init-site` 会复制两个工作流：

- `validate.yml`：PR / 手动触发时按 `template.lock.json` 检出模板，运行 `atlas validate`、前端测试、`atlas build` 与 `atlas privacy-scan`；不引用 secrets。
- `deploy-pages.yml`：推送到 `main` 或手动触发时重新校验、测试、构建，仅把 `dist/` 发布到 GitHub Pages。

## GitHub Pages 设置

1. 站点仓库 Settings → Pages → Source 选择 **GitHub Actions**。
2. 若模板仓库私有，给站点仓库配置只读访问凭据，使 Actions 能检出模板。
3. 项目子路径部署确认 `site.config.yaml` 的 `base` 为 `/<repo>/`（工作流使用该配置）。

## 排错

- **Pages 子路径资源 404**：检查 `site.config.yaml` 的 `base` 是否首尾带 `/`。
- **构建提示 manifest.json 不存在**：先在本地运行 `atlas publish`（或 `atlas all`）。
- **validate 报 unreferenced article file**：新增专栏后忘记运行 `atlas publish` 更新索引，重新发布即可。
- **parse 报 ORIGINAL_IMAGE_NOT_AVAILABLE**：本地 `.originals/` 中没有该 `original_url` 对应原图；运行一次 `atlas collect`（或 `atlas parse column ... --image ...` 显式提供图片）。