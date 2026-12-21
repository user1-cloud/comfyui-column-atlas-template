# 从旧版迁移

## 从旧版 v1 站点仓库迁移到 v2

v2 把旧的 `atlas update` 单条流水线拆成「采集 → 解析 → 发布」三层，并移除了 `state/`、`data/report.json`、解析状态字段与 `local_status` 等字段。迁移步骤（在站点仓库根目录）：

1. 更新 `atlas.yaml`：`schema_version: "2.0.0"`；删除 `sources.local`、`paths.state_dir`、`update`；加入 `sources.bilibili`（填写自己的 UID）。
2. 更新 `atlas.local.yaml`：删除 `sources.local`，保留 `models.comfyui_root`。
3. 用本地归档重新建库（旧的原图库 `.originals/`、哈希缓存 `.cache/hash_cache.json` 会被复用）：

```powershell
atlas collect --config atlas.yaml --archive-root D:\path\to\local-archive
atlas parse all --config atlas.yaml
atlas publish --config atlas.yaml
```

4. 删除旧的 `state/` 目录与旧的 `data/report.json`（`publish` 重新生成的 `data/` 不含这些文件）。
5. 运行 `atlas all --config atlas.yaml --template-dir <模板目录>` 校验、构建并做隐私扫描。
6. 可选：把旧 `state/state.json` 里的模型解析结果复制到 `.cache/parser_models.json`，这样未配置 ComfyUI 目录时解析层也能沿用已有 `model_key`/`filename`/`sha256`：

```json
{ "models": { "<normalized-marker>": { "marker": "...", "model_key": "...", "filename": "...", "sha256": "..." } } }
```

## 本地归档格式（`atlas collect --archive-root`）

根目录需含 `清单.json`（UTF-8，可带 BOM）与各专栏文件夹：

```json
{
  "up": { "mid": 900000000001, "name": "作者名" },
  "articles": [
    { "cvid": 1000001, "title": "标题", "folder": "01_标题", "publish_time": "2000-01-01 00:00:00", "url": "https://www.bilibili.com/read/cv1000001" }
  ],
  "images": [
    { "cvid": 1000001, "folder": "01_标题", "kind": "正文图", "index": 1, "filename": "正文_01.png", "url": "https://...", "width": 1024, "height": 1024, "download_ok": true }
  ]
}
```

导入器只登记专栏与图片并把原图复制进 `.originals/`（按内容 SHA-256 存放），不会解析工作流。

## 手工建专栏记录

不经过采集器也可以自己写 `data/articles/<uid>/<article_id>.json`：按 `docs/data-schema.md` 填好标题、图片 `original_url` 与 `image_id`，解析字段留空数组即可，然后运行 `atlas publish`。若之后想用解析层填充，可运行 `atlas parse column <uid>/<article_id> --image <图1> --image <图2> ...`（图片顺序对应 `ordinal`）。