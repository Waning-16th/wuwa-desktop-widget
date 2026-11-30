# 打包：PyInstaller 生成 WuWaWidget.exe（窗口程序）和 wuwactl.exe（命令行），再用 Inno Setup 生成安装包。
# 用法：在仓库根目录运行  ./build.ps1
$ErrorActionPreference = 'Continue'   # PyInstaller 把日志写到 stderr，PS 5.1 下用 Stop 会误判失败
$root = $PSScriptRoot
$src = Join-Path $root 'src'
$dist = Join-Path $root 'dist'
$work = Join-Path $root 'build'
$ver = (Select-String -Path "$src\wuwa_core.py" -Pattern 'VERSION = "(.+)"').Matches[0].Groups[1].Value
Write-Host "version $ver"

Remove-Item $dist, $work -Recurse -Force -ErrorAction SilentlyContinue
$common = @('--noconfirm', '--clean', '--onefile', '--distpath', $dist, '--workpath', $work, '--specpath', $work,
            '--paths', $src, '--icon', "$src\assets\icon.ico")

# 挂件本体：带上字体、头像、图标、默认数据
python -m PyInstaller @common --windowed --name WuWaWidget `
    --add-data "$src\fonts;fonts" --add-data "$src\assets;assets" --add-data "$src\default_events.json;." `
    "$src\wuwa_widget.pyw"
if ($LASTEXITCODE) { throw "PyInstaller (widget) failed" }
# 命令行接口
python -m PyInstaller @common --console --name wuwactl --add-data "$src\default_events.json;." "$src\wuwactl.py"
if ($LASTEXITCODE) { throw "PyInstaller (wuwactl) failed" }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc "/DAppVersion=$ver" "/O$dist" "$root\installer\wuwa_widget.iss"
} else {
    Write-Warning "Inno Setup 6 not found; skipping installer."
}
Get-ChildItem $dist | Select-Object Name, @{n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
