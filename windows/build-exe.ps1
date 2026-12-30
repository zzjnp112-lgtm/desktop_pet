param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) {
    $Python = (Get-Command py.exe -ErrorAction SilentlyContinue).Source
    if ($Python) {
        & $Python -3 -m venv (Join-Path $Root '.venv')
        $Python = Join-Path $Root '.venv\Scripts\python.exe'
    }
}
if (-not (Test-Path $Python)) {
    $Python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
}
if (-not $Python -or -not (Test-Path $Python)) {
    throw '未找到 Python。请先运行 windows\install.ps1。'
}

& $Python -m pip install --upgrade pip pyinstaller PySide6 keyring
if ($LASTEXITCODE -ne 0) { throw '安装打包依赖失败。' }

Remove-Item (Join-Path $Root 'build') -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $Root 'dist') -Recurse -Force -ErrorAction SilentlyContinue

$PyInstallerArgs = @(
    '--noconfirm',
    '--clean',
    '--windowed',
    '--name', 'Xiaomao',
    '--icon', (Join-Path $Root 'assets\icon.ico'),
    '--add-data', ((Join-Path $Root 'assets') + ';assets'),
    '--collect-submodules', 'keyring',
    '--hidden-import', 'keyring.backends.Windows',
    'main.py'
)
& $Python -m PyInstaller @PyInstallerArgs
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 构建失败。' }

$Executable = Join-Path $Root 'dist\Xiaomao\Xiaomao.exe'
if (-not (Test-Path $Executable)) { throw "没有生成 $Executable" }
Write-Host "已生成 $Executable"

if (-not $SkipInstaller) {
    $Iscc = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($null -eq $Iscc) {
        throw '未找到 Inno Setup Compiler。请安装 Inno Setup 6，并把 iscc.exe 加入 PATH，或使用 -SkipInstaller。'
    }
    $Output = Join-Path $Root 'dist\installer'
    New-Item -ItemType Directory -Path $Output -Force | Out-Null
    & $Iscc.Source "/DSourceDir=$(Join-Path $Root 'dist\Xiaomao')" "/DOutputDir=$Output" (Join-Path $Root 'windows\Xiaomao.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup 安装包构建失败。' }
    $Installer = Join-Path $Output '小铆-像素桌宠-安装程序.exe'
    if (-not (Test-Path $Installer)) { throw "没有生成 $Installer" }
    Write-Host "已生成 $Installer"
}
