# 手动运行的一键脚本（本地）：
#   1) 抓取本账号 B 站专栏图文并下载原图（采集层）
#   2) 解析图片中的 ComfyUI 提示词 / LoRA / 基础模型并写回专栏数据库（解析层）
#   3) 派生索引、预览图并校验、构建静态站点（网页层）
#
# 用法：在站点仓库根目录运行  .\sync.ps1
# 该脚本只在维护者本机手动执行，不放入 GitHub Actions，也不需要定时任务。
# 登录 Cookie（可选）通过环境变量 BILIBILI_COOKIE 提供。

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Find-Atlas {
    $candidates = @(
        (Join-Path $PSScriptRoot "..\comfyui-column-atlas-template\.venv\Scripts\atlas.exe"),
        (Join-Path $PSScriptRoot ".atlas-template\.venv\Scripts\atlas.exe"),
        (Join-Path $PSScriptRoot ".venv\Scripts\atlas.exe")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return (Resolve-Path -LiteralPath $candidate).Path }
    }
    $cmd = Get-Command atlas -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "未找到 atlas CLI：请按 README 安装模板 (uv sync) 或设置 ATLAS_TEMPLATE_DIR。"
}

function Find-TemplateDir {
    $candidates = @()
    if ($env:ATLAS_TEMPLATE_DIR) { $candidates += $env:ATLAS_TEMPLATE_DIR }
    $candidates += @(
        (Join-Path $PSScriptRoot "..\comfyui-column-atlas-template"),
        (Join-Path $PSScriptRoot ".atlas-template")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath (Join-Path $candidate "frontend\package.json"))) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $null
}

$atlas = Find-Atlas
Write-Host "使用 atlas: $atlas"

# 采集 -> 解析（有变化的专栏）-> 发布派生数据
& $atlas sync --config atlas.yaml
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 校验 + 构建静态站点 + 隐私扫描
$templateDir = Find-TemplateDir
if ($templateDir) {
    & $atlas all --config atlas.yaml --template-dir $templateDir
    exit $LASTEXITCODE
}
Write-Warning "未找到模板目录，已跳过 validate/build；可手动运行 atlas all --template-dir <模板目录>。"
exit 0