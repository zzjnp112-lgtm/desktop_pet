param(
    [switch]$SkipInstaller,
    [string]$Version = '0.8.1'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) {
    $SystemPython = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
    if ($SystemPython) {
        & $SystemPython -m venv (Join-Path $Root '.venv')
        $Python = Join-Path $Root '.venv\Scripts\python.exe'
    }
}
if (-not (Test-Path $Python)) {
    $PythonLauncher = (Get-Command py.exe -ErrorAction SilentlyContinue).Source
    if ($PythonLauncher) {
        & $PythonLauncher -3.11 -m venv (Join-Path $Root '.venv')
        $Python = Join-Path $Root '.venv\Scripts\python.exe'
    }
}
if (-not $Python -or -not (Test-Path $Python)) {
    throw '未找到 Python。请安装 Python 3.10 或更高版本，并勾选加入 PATH。'
}

$PipOutput = & $Python -m pip install --upgrade pip pyinstaller PySide6 keyring jupyter_core 2>&1
$PipExitCode = $LASTEXITCODE
$PipOutput | Write-Host
if ($PipExitCode -ne 0) { throw '安装打包依赖失败。' }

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
$PyInstallerOutput = & $Python -m PyInstaller @PyInstallerArgs 2>&1
$PyInstallerExitCode = $LASTEXITCODE
$PyInstallerOutput | Write-Host
if ($PyInstallerExitCode -ne 0) {
    $PyInstallerOutput | Set-Content (Join-Path $Root 'pyinstaller-build.log')
    throw 'PyInstaller 构建失败。'
}

$Executable = Join-Path $Root 'dist\Xiaomao\Xiaomao.exe'
if (-not (Test-Path $Executable)) { throw "没有生成 $Executable" }
Write-Host "已生成 $Executable"

if (-not $SkipInstaller) {
    $Iscc = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($null -eq $Iscc) {
        $Portable = Join-Path $Root 'dist\xiaomao-windows-portable.zip'
        Remove-Item $Portable -Force -ErrorAction SilentlyContinue
        Compress-Archive -Path (Join-Path $Root 'dist\Xiaomao') -DestinationPath $Portable
        Write-Warning '未找到 Inno Setup，已生成便携版 ZIP。需要 EXE 安装程序时安装 Inno Setup 6 后重新运行本脚本。'
        Write-Host "已生成 $Portable"
        return
    }
    $Output = Join-Path $Root 'dist\installer'
    New-Item -ItemType Directory -Path $Output -Force | Out-Null
    $InnoOutput = & $Iscc.Source "/DAppVersion=$Version" "/DSourceDir=$(Join-Path $Root 'dist\Xiaomao')" "/DOutputDir=$Output" (Join-Path $Root 'windows\Xiaomao.iss') 2>&1
    $InnoExitCode = $LASTEXITCODE
    $InnoOutput | Write-Host
    if ($InnoExitCode -ne 0) {
        $InnoOutput | Set-Content (Join-Path $Root 'inno-build.log')
        throw 'Inno Setup 安装包构建失败。'
    }
    $Installer = Join-Path $Output 'xiaomao-windows-installer.exe'
    if (-not (Test-Path $Installer)) { throw "没有生成 $Installer" }
    Write-Host "已生成 $Installer"
}
