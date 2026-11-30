# FC2 Organizer 安装 / 升级脚本（按用户安装，不需要管理员权限）
#
# 用法：双击 install.cmd，或  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 [-InstallRoot <目录>] [-NoShortcut]
#
# 安全承诺：
#   * 只写 InstallRoot（默认 %LOCALAPPDATA%\Programs\FFCC）与开始菜单快捷方式；
#   * 绝不读写、移动或删除配置目录（%APPDATA%\FFCC）和任何媒体文件 / 媒体库；
#   * 先校验部署包的 SHA-256，再解压到临时目录并自检，自检通过才切换；切换失败自动恢复为原版本。
[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Programs\FFCC'),
    [switch]$NoShortcut
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Fail([string]$message) {
    Write-Host "安装失败：$message" -ForegroundColor Red
    exit 1
}

# 1. 找到部署包并校验 SHA-256（以同目录 SHA256SUMS 为准）
$packages = @(Get-ChildItem -Path $here -Filter 'FFCC-*-win-x64.zip' -File)
if ($packages.Count -ne 1) { Fail "安装目录中应当恰好有一个 FFCC-*-win-x64.zip（实际 $($packages.Count) 个）" }
$package = $packages[0]
$sums = Join-Path $here 'SHA256SUMS'
if (-not (Test-Path $sums)) { Fail '缺少 SHA256SUMS，无法确认安装包完整性' }
$expected = $null
foreach ($line in Get-Content -Path $sums -Encoding UTF8) {
    $parts = $line -split '\s+', 2
    if ($parts.Count -eq 2 -and $parts[1].Trim() -eq $package.Name) { $expected = $parts[0].ToLower() }
}
if (-not $expected) { Fail "SHA256SUMS 中没有 $($package.Name)" }
$actual = (Get-FileHash -Path $package.FullName -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $expected) { Fail "安装包校验失败（文件损坏或被修改）：期望 $expected，实际 $actual" }
Write-Host "安装包校验通过：$($package.Name)"

# 2. 解压到临时目录（与安装目录同一磁盘，便于原子改名）
New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
$staging = Join-Path $InstallRoot ('.staging-' + [guid]::NewGuid().ToString('N'))
try {
    Expand-Archive -Path $package.FullName -DestinationPath $staging
    $inner = @(Get-ChildItem -Path $staging -Directory)
    if ($inner.Count -ne 1) { throw '部署包结构不正确' }
    $newApp = $inner[0].FullName

    # 3. 自检：随附运行时、依赖矩阵、图形界面组件（不读任何用户配置）
    $py = Join-Path $newApp 'runtime\python.exe'
    $check = & $py -c "import tkinter, fc2_amane_batch, fc2_organizer_app.gui; from fc2_organizer_app.runtime_check import runtime_problems; import sys; p=runtime_problems(); print(p); sys.exit(1 if p else 0)" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "新版本自检失败：$check" }
    if ($env:FFCC_INSTALL_TEST_FAIL -eq 'after-check') { throw '测试注入：自检之后失败' }

    # 4. 切换：current -> previous（保留一个旧版本用于回滚），staging -> current
    $current = Join-Path $InstallRoot 'current'
    $previous = Join-Path $InstallRoot 'previous'
    $hadCurrent = Test-Path $current
    if ($hadCurrent) {
        if (Test-Path $previous) { Remove-Item -Recurse -Force $previous }
        Rename-Item -Path $current -NewName 'previous'
    }
    try {
        if ($env:FFCC_INSTALL_TEST_FAIL -eq 'during-swap') { throw '测试注入：切换过程中失败' }
        Move-Item -Path $newApp -Destination $current
    } catch {
        if ($hadCurrent -and -not (Test-Path $current)) { Rename-Item -Path $previous -NewName 'current' }
        throw
    }
} catch {
    if (Test-Path $staging) { Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue }
    Fail ("$($_.Exception.Message)。原有安装（如有）保持不变。")
}
if (Test-Path $staging) { Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue }

# 5. 快捷方式与安装记录
$version = (Get-Content -Raw -Encoding UTF8 (Join-Path $current 'VERSION.json') | ConvertFrom-Json)
if (-not $NoShortcut) {
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'FC2 Organizer.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($menu)
    $link.TargetPath = Join-Path $current 'runtime\pythonw.exe'
    $link.Arguments = '-m fc2_organizer_app gui'
    $link.WorkingDirectory = $current
    $link.Description = 'FC2 Organizer'
    $link.Save()
}
$record = [ordered]@{
    product = 'FC2 Organizer'; version = $version.version; label = $version.label; commit = $version.commit
    package = $package.Name; package_sha256 = $actual; installed_at = (Get-Date).ToUniversalTime().ToString('o')
    shortcut = (-not $NoShortcut)
}
$record | ConvertTo-Json | Set-Content -Path (Join-Path $InstallRoot 'install.json') -Encoding UTF8

$configHome = if ($env:FFCC_HOME) { $env:FFCC_HOME } else { Join-Path $env:APPDATA 'FFCC' }
Write-Host "安装完成：FC2 Organizer $($version.label) -> $current"
Write-Host "图形界面：开始菜单「FC2 Organizer」或 $current\FFCC.cmd；命令行：$current\ffcc-cli.cmd"
Write-Host "配置目录（安装 / 升级 / 卸载都不会改动）：$configHome"
exit 0
