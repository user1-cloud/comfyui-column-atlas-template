# {{SITE_TITLE}}

一个由三层组成的 ComfyUI 专栏图鉴站点：**采集层**下载 B 站账号的专栏图文或导入本地归档，**解析层**解析图片中的 ComfyUI 工作流并写入专栏数据库，**网页层**只读取数据库并静态构建。网页本身不做任何解析，也不显示解析状态或报错；没有数据的字段就是空的。

- 模板仓库：`{{TEMPLATE_REPOSITORY}}`
- 锁定的模板版本：`{{TEMPLATE_REF}}`

## 仓库结构

| 路径 | 用途 |
| --- | --- |
| `atlas.yaml` | 公开配置：B 站账号 UID、输出路径、媒体规则、模型目录（仅解析层使用） |
| `site.config.yaml` | 站点公开信息：标题、描述、语言列表、子路径 `base` |
| `template.lock.json` | 站点锁定的模板仓库与版本标签 |
| `content/<locale>/about.md` | 各语言的关于页文案 |
| `data/articles/<uid>/<id>.json` | **网页数据库**：每个专栏的完整记录（标题、图片、提示词、LoRA、基础模型） |
| `data/authors.json` | 作者表 |
| `data/articles.index.json`、`models.index.json`、`search/`、`manifest.json` | `atlas publish` 从数据库派生的索引与搜索数据 |
| `public/media/` | `atlas publish` 生成的 WebP 缩略图与预览图 |
| `dist/` | 静态站点构建产物（忽略） |

私有文件不要提交：`atlas.local.yaml`、`.env`、`.cache/`、`.originals/`、`logs/`、`.venv/`、`.atlas-template/`。

## 三层命令

```powershell
# 第三层：采集。手动运行时抓取自己 B 站账号的专栏图文并下载原图到本地（需要 Cookie 时设置 BILIBILI_COOKIE）
atlas collect --config atlas.yaml
# 或者导入以前下载好的本地归档（清单.json + 专栏文件夹）
atlas collect --config atlas.yaml --archive-root D:\path\to\archive

# 第二层：解析。解析某专栏的原图并把结果写回该专栏记录（也支持 --image 指定若干图片）
atlas parse column 123456789/53151660 --config atlas.yaml
# 单独解析任意图片并输出 JSON（不读写任何网站数据库）
atlas parse image .\some-image.png

# 第一层：发布与构建。派生索引/搜索/媒体，再构建静态站点
atlas publish --config atlas.yaml
atlas build --config atlas.yaml --template-dir ..\comfyui-column-atlas-template

# 或一键 publish + validate + build + privacy-scan
atlas all --config atlas.yaml --template-dir ..\comfyui-column-atlas-template
```

`atlas sync` 是给维护者手动按的一键命令：运行后自动抓取自己的 B 站账号专栏图文、下载原图，交给解析层解析，并重新发布数据。它只在本地手动执行，不放进 GitHub Actions，也不需要后台常驻或定时任务。登录 Cookie 通过环境变量 `BILIBILI_COOKIE` 提供。

站点骨架自带手动脚本 `sync.ps1`：在站点仓库根目录运行 `.\sync.ps1` 即等价于 `atlas sync` + `atlas all`（采集 → 解析 → 发布 → 校验 → 构建 → 隐私扫描）。

## 数据库与手工编辑

- `data/articles/<uid>/<article_id>.json` 是网页数据库的唯一真源，可以直接手工编辑标题、增加图片、填写提示词、LoRA 用量或基础模型；改完运行 `atlas publish` 即可重新生成索引。
- 字段缺省时写空即可：`prompt_entries: []`、`lora_usages: []`、`base_models: []`、`derivatives: null`。
- 解析层的报错、警告只出现在 `atlas parse ...` 的输出和本地 `logs/` 中，不会写入数据库。
- 原始图片只保存在被忽略的 `.originals/`；解析缓存、模型哈希缓存在 `.cache/`。

## 本机配置

在本机创建被忽略的 `atlas.local.yaml`，填写 ComfyUI 根目录（供解析层匹配本地 LoRA 文件名与 SHA256）：

```yaml
models:
  comfyui_root: "D:/Apps/ComfyUI"
```

## GitHub Actions

- `validate.yml`：在 Pull Request 与手动触发时校验公开数据 Schema、媒体引用、前端测试、静态构建与隐私扫描，不引用任何 secrets。
- `deploy-pages.yml`：推送到 `main` 或手动触发时重新校验并构建，仅把 `dist/` 部署到 GitHub Pages。
- Actions 不负责抓取、解析或更新数据；数据更新只由维护者在本机手动运行命令完成，再提交 `data/` 与 `public/media/`。

## 版权

专栏文字、图片与提示词版权归原作者所有。本仓库只保存整理后的专栏数据、WebP 派生图和原文/原图链接，不声称获得额外授权。详见 `ATTRIBUTION.md` 与关于页。