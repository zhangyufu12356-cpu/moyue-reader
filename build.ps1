$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "缺少 .venv。请先按 README 创建虚拟环境并安装 requirements.txt。"
}

New-Item -ItemType Directory -Force -Path ".buildtmp" | Out-Null
$env:TEMP = (Resolve-Path ".buildtmp").Path
$env:TMP = $env:TEMP
$env:PYTHONUTF8 = "1"

& $python -m PyInstaller --noconfirm --clean "moyue_onedir.spec"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller 构建失败，退出码 $LASTEXITCODE"
}

$releaseRoot = Join-Path $root "release"
$appDir = Join-Path $releaseRoot "墨阅"
if (Test-Path $releaseRoot) {
    Remove-Item $releaseRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $appDir | Out-Null
Copy-Item "dist\MoYueReader\*" $appDir -Recurse -Force
Rename-Item (Join-Path $appDir "MoYueReader.exe") (Join-Path $appDir "墨阅.exe")

Copy-Item "使用说明.txt" $appDir -Force
Copy-Item "THIRD_PARTY_NOTICES.md" $appDir -Force
New-Item -ItemType Directory -Force -Path (Join-Path $appDir "LICENSES") | Out-Null
Copy-Item "LICENSES\LXGW-WenKai-OFL.txt" (Join-Path $appDir "LICENSES") -Force
Copy-Item "LICENSES\PyMuPDF-AGPL-3.0.txt" (Join-Path $appDir "LICENSES") -Force
Get-ChildItem "LICENSES\*" -File | Where-Object { $_.Name -notin @('LXGW-WenKai-OFL.txt','PyMuPDF-AGPL-3.0.txt') } | Copy-Item -Destination (Join-Path $appDir "LICENSES") -Force

$zipPath = Join-Path $releaseRoot "墨阅-1.3.2-win64.zip"
Compress-Archive -Path $appDir -DestinationPath $zipPath -CompressionLevel Optimal -Force

$exe = Get-Item (Join-Path $appDir "墨阅.exe")
$zip = Get-Item $zipPath
Write-Host ""
Write-Host "绿色版目录：" $appDir
Write-Host ("主程序：{0:N1} MB" -f ($exe.Length / 1MB))
Write-Host ("压缩包：{0:N1} MB" -f ($zip.Length / 1MB))
Write-Host "完成。"
