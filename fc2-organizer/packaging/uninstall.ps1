# FC2 Organizer 卸载脚本
#
# 只删除能证明属于本软件的程序文件：含本软件 install.json 的安装目录中，含本软件 VERSION.json 的 current / previous，
# 以及指向该安装目录的开始菜单快捷方式（G3-01 / G3-14）。
# 永远不删除：配置目录（%APPDATA%\FFCC，含令牌、执行日志与报告）、安装目录中的任何其它文件、任何媒体文件和媒体库。
[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Programs\FFCC')
)
$ErrorActionPreference = 'Stop'
$Product = 'FC2 Organizer'
$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
$record = Join-Path $InstallRoot 'install.json'

function Test-OwnedVersionDir([string]$path) {
    $version = Join-Path $path 'VERSION.json'
    if (-not (Test-Path -LiteralPath $version -PathType Leaf)) { return $false }
    try { return ((Get-Content -Raw -Encoding UTF8 -LiteralPath $version | ConvertFrom-Json).product -eq $Product) }
    catch { return $false }
}

$data = $null
if (Test-Path -LiteralPath $record -PathType Leaf) {
    try { $data = Get-Content -Raw -Encoding UTF8 -LiteralPath $record | ConvertFrom-Json } catch { $data = $null }
}
if ($null -eq $data -or $data.product -ne $Product) {
    Write-Host "未找到本软件的安装记录（$record）：该目录不是由本软件安装的，未做任何删除。" -ForegroundColor Red
    exit 1
}

$kept = @()
foreach ($name in @('current', 'previous')) {
    $path = Join-Path $InstallRoot $name
    if (Test-Path -LiteralPath $path) {
        if (Test-OwnedVersionDir $path) { Remove-Item -LiteralPath $path -Recurse -Force }
        else { $kept += $path }
    }
}
Get-ChildItem -LiteralPath $InstallRoot -Directory -Filter '.staging-*' -ErrorAction SilentlyContinue | ForEach-Object {
    if (Test-OwnedVersionDir ((Get-ChildItem -LiteralPath $_.FullName -Directory | Select-Object -First 1).FullName)) {
        Remove-Item -LiteralPath $_.FullName -Recurse -Force
    }
}

# 只删除指向本安装目录的快捷方式
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'FC2 Organizer.lnk'
if (Test-Path -LiteralPath $menu) {
    $target = (New-Object -ComObject WScript.Shell).CreateShortcut($menu).TargetPath
    if ($target -and $target.StartsWith($InstallRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $menu -Force
    } else {
        Write-Host "开始菜单快捷方式指向其它位置（$target），未删除。"
    }
}
Remove-Item -LiteralPath $record -Force
if (-not (Get-ChildItem -LiteralPath $InstallRoot -Force)) { Remove-Item -LiteralPath $InstallRoot -Force }
elseif ($kept.Count -gt 0 -or (Get-ChildItem -LiteralPath $InstallRoot -Force)) {
    Write-Host "安装目录中还有不属于本软件程序文件的内容，已原样保留：$InstallRoot"
}
$configHome = if ($env:FFCC_HOME) { $env:FFCC_HOME } else { Join-Path $env:APPDATA 'FFCC' }
Write-Host '卸载完成。本软件的程序文件已删除。'
Write-Host "已保留（如需可手动删除）：配置目录 $configHome；你的媒体文件与媒体库未被改动。"
exit 0
