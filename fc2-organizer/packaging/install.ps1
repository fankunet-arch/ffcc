# FC2 Organizer 安装 / 升级脚本（按用户安装，不需要管理员权限）
#
# 用法：双击 install.cmd，或  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 [-InstallRoot <目录>] [-NoShortcut]
#
# 安全承诺：
#   * 只写 InstallRoot（默认 %LOCALAPPDATA%\Programs\FFCC）与开始菜单快捷方式；
#   * InstallRoot 必须是空目录、不存在，或者是本软件以前的安装目录（含本软件的 install.json）——否则拒绝，不做任何改动（G3-01）；
#   * 只移动 / 删除能证明属于本软件的 current / previous 目录（其中的 VERSION.json 标明 FC2 Organizer）；
#   * 绝不读写、移动或删除配置目录（%APPDATA%\FFCC）和任何媒体文件 / 媒体库；
#   * 先校验部署包的 SHA-256，再解压到临时目录并自检，自检通过才切换；切换失败自动恢复为原版本。
[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Programs\FFCC'),
    [switch]$NoShortcut
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Product = 'FC2 Organizer'

function Fail([string]$message) {
    Write-Host "安装失败：$message" -ForegroundColor Red
    exit 1
}

function Test-OwnedVersionDir([string]$path) {
    # 只有含本产品 VERSION.json 的目录才被视为本软件的程序目录
    $version = Join-Path $path 'VERSION.json'
    if (-not (Test-Path -LiteralPath $version -PathType Leaf)) { return $false }
    try { return ((Get-Content -Raw -Encoding UTF8 -LiteralPath $version | ConvertFrom-Json).product -eq $Product) }
    catch { return $false }
}

function Test-OwnedRoot([string]$root) {
    $record = Join-Path $root 'install.json'
    if (-not (Test-Path -LiteralPath $record -PathType Leaf)) { return $false }
    try { return ((Get-Content -Raw -Encoding UTF8 -LiteralPath $record | ConvertFrom-Json).product -eq $Product) }
    catch { return $false }
}

function Write-Record([string]$root, [hashtable]$fields) {
    $record = [ordered]@{ product = $Product }
    foreach ($key in $fields.Keys) { $record[$key] = $fields[$key] }
    $record | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root 'install.json') -Encoding UTF8
}

# 0. 安装位置所有权（G3-01）：不存在 / 空目录 / 本软件的安装目录，三者之一
$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
if (Test-Path -LiteralPath $InstallRoot) {
    if (-not (Test-Path -LiteralPath $InstallRoot -PathType Container)) { Fail "$InstallRoot 不是目录" }
    $existing = @(Get-ChildItem -LiteralPath $InstallRoot -Force)
    if ($existing.Count -gt 0 -and -not (Test-OwnedRoot $InstallRoot)) {
        Fail "$InstallRoot 不是空目录，也不是本软件的安装目录（没有本软件的 install.json）。为保护其中的文件，未做任何改动；请选择一个新的或空的安装目录。"
    }
}
$current = Join-Path $InstallRoot 'current'
$previous = Join-Path $InstallRoot 'previous'
foreach ($dir in @($current, $previous)) {
    if ((Test-Path -LiteralPath $dir) -and -not (Test-OwnedVersionDir $dir)) {
        Fail "$dir 不属于本软件（没有本软件的 VERSION.json），为保护其中的文件，未做任何改动。"
    }
}

# 1. 找到部署包并校验 SHA-256（以同目录 SHA256SUMS 为准）
$packages = @(Get-ChildItem -LiteralPath $here -Filter 'FFCC-*-win-x64.zip' -File)
if ($packages.Count -ne 1) { Fail "安装目录中应当恰好有一个 FFCC-*-win-x64.zip（实际 $($packages.Count) 个）" }
$package = $packages[0]
$sums = Join-Path $here 'SHA256SUMS'
if (-not (Test-Path -LiteralPath $sums)) { Fail '缺少 SHA256SUMS，无法确认安装包完整性' }
$expected = $null
foreach ($line in Get-Content -LiteralPath $sums -Encoding UTF8) {
    $parts = $line -split '\s+', 2
    if ($parts.Count -eq 2 -and $parts[1].Trim() -eq $package.Name) { $expected = $parts[0].ToLower() }
}
if (-not $expected) { Fail "SHA256SUMS 中没有 $($package.Name)" }
$actual = (Get-FileHash -LiteralPath $package.FullName -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $expected) { Fail "安装包校验失败（文件损坏或被修改）：期望 $expected，实际 $actual" }
Write-Host "安装包校验通过：$($package.Name)（完整性校验；来源请以发布渠道为准）"

# 2. 解压到临时目录（与安装目录同一磁盘，便于原子改名）
$createdRoot = -not (Test-Path -LiteralPath $InstallRoot)
New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
if (-not (Test-OwnedRoot $InstallRoot)) {
    # 新的 / 空的安装目录：先写入所有权记录，之后任何失败都能被卸载脚本识别（G3-14）
    Write-Record $InstallRoot @{ state = 'installing'; installed_at = (Get-Date).ToUniversalTime().ToString('o') }
}
$staging = Join-Path $InstallRoot ('.staging-' + [guid]::NewGuid().ToString('N'))
try {
    Expand-Archive -LiteralPath $package.FullName -DestinationPath $staging
    $inner = @(Get-ChildItem -LiteralPath $staging -Directory)
    if ($inner.Count -ne 1 -or -not (Test-OwnedVersionDir $inner[0].FullName)) { throw '部署包结构不正确' }
    $newApp = $inner[0].FullName

    # 3. 自检：随附运行时、依赖矩阵、图形界面组件（不读任何用户配置；-B 不写字节码）
    $py = Join-Path $newApp 'runtime\python.exe'
    $check = & $py -B -c "import tkinter, fc2_amane_batch, fc2_organizer_app.gui; from fc2_organizer_app.runtime_check import runtime_problems; import sys; p=runtime_problems(); print(p); sys.exit(1 if p else 0)" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "新版本自检失败：$check" }
    # rc4（EL-057 / EL-058）：完整安装自检（不联网）——依赖清单与文件哈希、全部子模块导入、本机 127.0.0.1 HTTP 往返、PNG / WebP 转换。
    # 只导入图形界面模块的检查发现不了延迟导入的依赖缺失（rc2 / rc3 缺 typing_extensions 时上面的检查照样通过）。
    $full = & $py -B -m fc2_organizer_app selfcheck 2>&1
    if ($LASTEXITCODE -ne 0) { throw "新版本完整自检失败：$($full -join [Environment]::NewLine)" }
    if ($env:FFCC_INSTALL_TEST_FAIL -eq 'after-check') { throw '测试注入：自检之后失败' }

    # 4. 切换：current -> previous（保留一个旧版本用于回滚），staging -> current
    $hadCurrent = Test-Path -LiteralPath $current
    if ($hadCurrent) {
        if (Test-Path -LiteralPath $previous) { Remove-Item -LiteralPath $previous -Recurse -Force }
        Rename-Item -LiteralPath $current -NewName 'previous'
    }
    try {
        if ($env:FFCC_INSTALL_TEST_FAIL -eq 'during-swap') { throw '测试注入：切换过程中失败' }
        Move-Item -LiteralPath $newApp -Destination $current
    } catch {
        if ($hadCurrent -and -not (Test-Path -LiteralPath $current)) { Rename-Item -LiteralPath $previous -NewName 'current' }
        throw
    }
} catch {
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue }
    if ($createdRoot -and -not (Test-Path -LiteralPath $current)) {
        Remove-Item -LiteralPath $InstallRoot -Recurse -Force -ErrorAction SilentlyContinue   # 本次新建的空安装目录
    }
    Fail ("$($_.Exception.Message)。原有安装（如有）保持不变。")
}
if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue }

# 5. 安装记录（切换成功后立即写入）与快捷方式
$version = (Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $current 'VERSION.json') | ConvertFrom-Json)
$shortcutPath = $null
Write-Record $InstallRoot @{ state = 'installed'; version = $version.version; label = $version.label; commit = $version.commit
    package = $package.Name; package_sha256 = $actual; installed_at = (Get-Date).ToUniversalTime().ToString('o'); shortcut = $null }
if (-not $NoShortcut) {
    $shortcutPath = Join-Path ([Environment]::GetFolderPath('Programs')) 'FC2 Organizer.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($shortcutPath)
    $link.TargetPath = Join-Path $current 'runtime\pythonw.exe'
    $link.Arguments = '-m fc2_organizer_app gui'
    $link.WorkingDirectory = $current
    $link.Description = 'FC2 Organizer'
    $link.Save()
    Write-Record $InstallRoot @{ state = 'installed'; version = $version.version; label = $version.label; commit = $version.commit
        package = $package.Name; package_sha256 = $actual; installed_at = (Get-Date).ToUniversalTime().ToString('o'); shortcut = $shortcutPath }
}

$configHome = if ($env:FFCC_HOME) { $env:FFCC_HOME } else { Join-Path $env:APPDATA 'FFCC' }
Write-Host "安装完成：FC2 Organizer $($version.label) -> $current"
if ($shortcutPath) { Write-Host "图形界面：开始菜单「FC2 Organizer」或 $current\FFCC.cmd" } else { Write-Host "图形界面：$current\FFCC.cmd" }
Write-Host "命令行：$current\ffcc-cli.cmd"
Write-Host "配置目录（安装 / 升级 / 卸载都不会改动）：$configHome"
exit 0
