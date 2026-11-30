# FC2 Organizer 卸载脚本
#
# 只删除程序文件（InstallRoot 下的 current / previous / install.json）与开始菜单快捷方式。
# 永远不删除：配置目录（%APPDATA%\FFCC，含令牌、执行日志与报告）、任何媒体文件和媒体库。
[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Programs\FFCC')
)
$ErrorActionPreference = 'Stop'
$record = Join-Path $InstallRoot 'install.json'
if (-not (Test-Path $record)) {
    Write-Host "未找到安装记录（$record）：该目录不是由本软件安装的，未做任何删除。" -ForegroundColor Red
    exit 1
}
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'FC2 Organizer.lnk'
if (Test-Path $menu) { Remove-Item -Force $menu }
foreach ($name in @('current', 'previous')) {
    $path = Join-Path $InstallRoot $name
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}
Remove-Item -Force $record
Get-ChildItem -Path $InstallRoot -Directory -Filter '.staging-*' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
if (-not (Get-ChildItem -Path $InstallRoot -Force)) { Remove-Item -Force $InstallRoot }
$configHome = if ($env:FFCC_HOME) { $env:FFCC_HOME } else { Join-Path $env:APPDATA 'FFCC' }
Write-Host '卸载完成。程序文件已删除。'
Write-Host "已保留（如需可手动删除）：配置目录 $configHome；你的媒体文件与媒体库未被改动。"
exit 0
