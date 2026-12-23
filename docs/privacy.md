# 隐私

## 边界

- **私有（绝不提交）**：`atlas.local.yaml`、`.env`、`.cache/`、`.originals/`、`logs/`、`.venv/`、`.atlas-template/`、`BILIBILI_COOKIE`。
- **公开（提交并发布）**：`data/`（网页数据库与派生索引）、`public/media/`（剥离元数据的 WebP 派生图）、`content/`、站点配置、`dist/`（部署产物）。

## 数据最小化

- 公开数据不保存原始 `prompt`/`workflow` JSON 全量、绝对路径、Cookie、Token、异常堆栈或解析错误文本；只保存规范化的提示词文本、LoRA 用量、权重、栈顺序与底模名。
- 原图只保存在本地 `.originals/`，按 SHA-256 命名；站点只发布重新编码并剥离元数据的单张 WebP 预览图。
- 解析层的诊断输出只写到终端与本地 `logs/atlas.log`，日志经过脱敏过滤器（隐藏 Cookie、查询参数中的敏感字段、本机路径等）。

## 自动扫描

`atlas publish` 写入前与 `atlas privacy-scan` 都会检查 `data/` JSON、构建产物与媒体文件：

- Windows 盘符路径、UNC 路径、`file` 协议 URL、常见用户主目录路径。
- 当前机器环境值（用户名、主目录、计算机名）与 `privacy.forbidden_strings`。
- Cookie/SESSDATA/Authorization/Bearer/API Token 等凭据模式与敏感查询参数。
- WebP/PNG 衍生图中的 EXIF、文本块等附加元数据。

`atlas privacy-scan` 跳过 `.git`、`.cache`、`.originals`、`logs`、`node_modules`、`.venv`、`.astro`、`.atlas-template` 与 `atlas.local.yaml`、`.env`。

## 凭据

- B 站登录 Cookie 只通过环境变量（默认 `BILIBILI_COOKIE`）注入；不写入配置、数据、命令行参数或构建产物。
- 无 Cookie 时采集层使用公开匿名接口；遇到风控时换匿名会话并退避重试，失败会记录在采集报告里并保留已缓存数据。

## 模板仓库自身

模板源码、文档、测试、夹具、站点骨架与 Actions 中不出现真实作者 UID、真实专栏数据、本机绝对路径、Cookie、邮箱或维护者身份信息；所有测试使用虚构 UID（`9000000000xx`）与 `*.invalid` 域名。