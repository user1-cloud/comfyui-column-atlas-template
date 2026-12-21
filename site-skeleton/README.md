# {{SITE_TITLE}}

一个纯本地的 ComfyUI 专栏图鉴：从本地归档目录读取 `清单.json`、`专栏.md` 与图片文件，在本机完成元数据解析、模型匹配、WebP 预览图生成与静态构建。除归档中记录的原文与原图链接外，运行过程不访问在线接口、不需要 Cookie。

- 模板仓库：`{{TEMPLATE_REPOSITORY}}`
- 锁定的模板版本：`{{TEMPLATE_REF}}`

## 仓库结构

| 路径 | 用途 |
| --- | --- |
| `atlas.yaml` | 公开配置：本地数据源、输出路径、模型匹配与媒体规则 |
| `site.config.yaml` | 站点公开信息：标题、描述、语言列表、子路径 `base` |
| `template.lock.json` | 站点锁定的模板仓库与版本标签 |
| `content/<locale>/about.md` | 各语言的关于页文案 |
| `data/` | 生成的脱敏公开 JSON（提交） |
| `public/media/` | 生成的 WebP 缩略图与预览图（提交） |
| `state/` | 可公开的增量状态、模型本地状态与专栏摘要（提交） |
| `dist/` | 静态站点构建产物（忽略） |

私有文件不要提交：`atlas.local.yaml`、`.env`、`.cache/`、`.originals/`、`logs/`、`.venv/`、`.atlas-template/`。

## 本机配置

在本机创建被忽略的 `atlas.local.yaml`，填写本地归档目录和 ComfyUI 根目录：

```yaml
sources:
  local:
    root: "D:/path/to/local-archive"
models:
  comfyui_root: "D:/Apps/ComfyUI"
```

`atlas.yaml` 中对应的 `sources.local.root` 保持为空即可；也可以用环境变量 `ATLAS_LOCAL_ROOT` 临时覆盖归档目录。

## 更新与构建

在站点仓库根目录执行（模板检出目录可通过 `--template-dir` 指定）：

```powershell
atlas update --config atlas.yaml
atlas validate --config atlas.yaml
atlas build --config atlas.yaml --template-dir ..\comfyui-column-atlas-template
atlas privacy-scan --root . --config atlas.yaml
```

## GitHub Actions

- `validate.yml`：在 Pull Request 与手动触发时校验配置、公开数据 Schema、媒体引用、前端测试、静态构建与隐私扫描，不引用任何 secrets。
- `deploy-pages.yml`：推送到 `main` 或手动触发时重新校验并构建，仅把 `dist/` 部署到 GitHub Pages。
- Actions 不负责抓取或更新数据；日常数据更新始终在本地完成并提交 `data/`、`state/`、`public/media/`。

## 数据 Schema、隐私与排错

- 模板在 `schemas/v1/` 导出 JSON Schema。
- 详见模板的 `docs/data-schema.md`、`docs/privacy.md` 与 `docs/deployment.md`。
- 首次构建没有合格专栏时会拒绝写入空数据；增量更新会保留最后一份有效数据，并在 `data/report.json` 中报告 `partial` 或 `degraded`。

## 版权

专栏文字、图片与提示词版权归原作者所有。本仓库只保存脱敏元数据、WebP 派生图和归档中记录的原文/原图链接，不声称获得额外授权。详见 `ATTRIBUTION.md` 与关于页。