# 隐私、安全与版权

模板仓库与站点仓库默认公开，因此隐私边界必须靠“本地生成时最小化 + 发布前扫描”共同保证。图鉴采用纯本地归档流程，不需要 Cookie，也不访问在线抓取接口或 CivitAI API。

## 数据分层

| 位置 | 是否公开 | 内容 |
| --- | --- | --- |
| `data/`、`public/media/`、`dist/` | 公开 | 脱敏后的专栏 JSON、搜索索引、清除元数据的 WebP 派生图与静态页面 |
| `state/` | 可公开提交（无敏感内容） | 增量状态、模型状态与适配器版本 |
| `atlas.local.yaml`、`.env` | 仅本地，已忽略 | 本地归档根目录、本机 ComfyUI 路径、LoRA 目录等 |
| `.cache/`、`.originals/`、`logs/`、`node_modules/`、`.atlas-template/` | 私有/临时，已忽略且不扫描 | 解析缓存、归档原图副本、运行日志、依赖与模板检出 |
| 本地归档目录（`sources.local.root`） | 仅本地，位于仓库之外 | `清单.json`、`专栏.md`、原始图片等原始归档内容 |

数据源读取本地归档目录中的 `清单.json`、`专栏.md` 与正文图片；不读取、不保存任何账号 Cookie 或访问凭证。

## 生成时的最小化

1. **只读取本地归档**：仅处理指定的本地归档目录；不调用在线接口，不抓取评论、私信、关注关系或其他用户数据。
2. **只发布合格专栏**：至少一张图片包含有效 `prompt` 工作流的专栏才会公开；无工作流图片展示时明确标记且提示词/模型用量为空。
3. **不保存原始工作流全文**：公开 JSON 只包含解析后的提示词文本、启用的 LoRA 用量（标记、权重、栈顺序、节点 ID）与基础模型名称，不包含完整 ComfyUI 节点图、自定义节点参数或 `workflow` JSON。
4. **派生图剥离元数据**：原图只保留在本地归档或被忽略的 `.originals/`；发布的缩略图/预览图会先转为像素数据再以 WebP 重新编码，清除 PNG 文本块（`prompt`/`workflow`/`comment` 等）、EXIF、XMP 等。静态 WebP 的 `loop`/`background` 属于正常容器字段。
5. **原图外链**：页面中展示归档 `清单.json` 记录的原始图片链接（新窗口打开），本站不镜像原图、不声称获得额外授权。
6. **错误与报告脱敏**：问题列表中只记录错误码、范围与实体 ID；CLI 日志通过 `RedactingFilter` 脱敏路径、凭证头、`SESSDATA=` 等键值、Bearer Token、敏感查询参数、环境变量值与禁用字符串。
7. **搜索索引**：仅索引标题、作者名、模型标记、底模名称与截断后的提示词摘要（最多约 1200 字符）。

## 发布前扫描 `atlas privacy-scan`

```bash
atlas privacy-scan --root <site-or-output-dir> [--config atlas.yaml] [--forbidden "字符串"] [--extra 额外目录]
```

输出 JSON：`{ok, files_scanned, findings: [{rule, file, line}]}`；有任何发现时退出码为 `1`。

### 扫描范围

- 文本类扩展名：`.json`、`.html`、`.js`、`.mjs`、`.css`、`.map`、`.md`、`.yaml`、`.yml`、`.txt`、`.log`、`.xml`、`.svg`、`.webmanifest`、`.toml` 等。
- 图片：`.webp`、`.png`、`.jpg`、`.jpeg` 检查嵌入元数据（非允许的 WebP 容器字段、PNG 文本块、EXIF）与不可读文件。
- 跳过目录：`.git`、`.cache`、`.originals`、`logs`、`node_modules`、`__pycache__`、`.venv`、`venv`、`.astro`、`.atlas-template`、`playwright-report`、`test-results` 及 pytest/mypy/ruff 缓存目录。
- 跳过文件名：`atlas.local.yaml`、`.env`、`.env.*`（私有配置不属于公开产物）。
- `--extra` 可把 `dist/`、`public/` 等模板构建目录纳入同一次扫描。

### 规则

| 规则 | 检测内容 |
| --- | --- |
| `WINDOWS_PATH` | 盘符开头的本地绝对路径（反斜杠写法，或正斜杠后接用户/文档/临时等常见目录名） |
| `UNC_PATH` | 双反斜杠开头的网络共享路径 |
| `FILE_URL` | 本地文件协议 URL（前缀见规则名） |
| `POSIX_HOME_PATH` | 常见 Unix 用户主目录前缀开头的路径 |
| `COOKIE_HEADER` | 请求/响应 Cookie 头，且值内含等号（避免误报 YAML 中 `cookie: 1.1.1` 这类依赖声明） |
| `COOKIE_PAIR` | 常见会话凭证键值对（`SESSDATA`、`bili_jct`、`DedeUserID`、`buvid3`、`sid` 等） |
| `AUTH_HEADER` | 认证请求头（`Authorization`、`Access-Token`、`X-Bili-AccesskeyId` 等，后跟冒号或等号） |
| `BEARER_TOKEN` | `Bearer <token>` |
| `API_TOKEN` | `api_token=`、`access_token=`、`secret_key=`、`x-api-key=` |
| `SENSITIVE_QUERY` | URL 查询参数 `token`/`access_key`/`sign`/`cookie`/`sessdata`/`auth`/`ticket` 等 |
| `ENV_USERNAME` | 当前系统用户名（或家目录名），要求独立词边界，避免哈希串内的偶然字母组合 |
| `ENV_HOME_DIR` | 当前 `HOME`/`USERPROFILE` 路径（统一斜杠后比较） |
| `ENV_HOSTNAME` | 当前 `COMPUTERNAME`/`HOSTNAME` |
| `ENV_SECRET` | 当前环境变量 `BILIBILI_COOKIE` 的值（旧版兼容防护；纯本地流程无需设置） |
| `PRIVATE_STRING` | `--forbidden` 或配置 `privacy.forbidden_strings` |
| `IMAGE_METADATA:*` / `IMAGE_UNREADABLE` | 衍生图片中的嵌入元数据或读取失败 |

环境相关规则使用真实运行环境；CI 中 GitHub Runner 的用户名/主机名与公开仓库内容不同，不会误报；本地扫描若报出真实用户名出现在公开文件中，说明确实存在需要清理的引用。

## 模板仓库清洁约定

- 模板源码、文档、测试、夹具、站点骨架与 Actions 中不出现真实作者 UID、真实作者名、真实专栏链接数据、本机绝对路径、Cookie、邮箱或维护者身份。
- 测试与夹具统一使用虚构 UID（如 `900000000001`）、`example.invalid` 域名与合成作者名。
- `.gitignore` 忽略 `atlas.local.yaml`、`.env*`、Cookie 文件、`.cache`、`.originals`、`logs`、`dist`、`.astro`、`.atlas-template`、`.fixture-site`、`build-info.json` 等。
- 工作流默认最小权限，`pull_request` 触发的工作流不引用 secrets；发布 Pages 的 deploy job 才授予 `pages: write` 与 `id-token: write`。

## 站点版权与纠错

- 版权声明：专栏文字、图片与提示词版权归原作者所有；站点仅整理本地归档信息并保留归档中记录的原文与原图链接，不声称获得额外授权。
- 页面页脚展示版权声明、模板版本与数据完整性报告入口；`ATTRIBUTION.md` 说明来源与处理方式。
- 站点 `content/<locale>/about.md` 应提供纠错/下架联系渠道；收到有效请求时从归档/公开数据移除对应专栏或图片并重新生成部署。

## 发现泄露时的处理

1. 若曾配置过任何凭证或 Token，立即轮换。
2. 从公开数据移除来源条目：从本地归档或过滤规则中删除对应内容后重新 `atlas update`，再 `atlas validate`、`atlas build`、`atlas privacy-scan`。
3. 如敏感内容已进入 Git 历史或已部署产物，需清理提交历史并重新部署 Pages；必要时临时下线 Pages 站点。
4. 排查扫描规则或夹具是否需要补充负例，避免同类问题再次出现。