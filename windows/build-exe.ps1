param(
    [switch]$SkipInstaller,
    [string]$Version = '0.9.10',
    [string]$SigningCertificate = ''
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$SigningPassword = $env:WINDOWS_SIGNING_CERTIFICATE_PASSWORD
$SigningEnabled = -not [string]::IsNullOrWhiteSpace($SigningCertificate)
if ($SigningEnabled -and [string]::IsNullOrWhiteSpace($SigningPassword)) {
    throw '配置了签名证书，但缺少 WINDOWS_SIGNING_CERTIFICATE_PASSWORD。'
}

function Find-SignTool {
    $command = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $programFilesX86 = ${env:ProgramFiles(x86)}
    $candidates = Get-ChildItem "$programFilesX86\Windows Kits\10\bin\*\x64\signtool.exe" `
        -ErrorAction SilentlyContinue | Sort-Object FullName
    if ($candidates) { return $candidates[-1].FullName }
    throw '启用了代码签名，但没有找到 signtool.exe。'
}

$SignTool = if ($SigningEnabled) { Find-SignTool } else { '' }

function Sign-Executable {
    param([string]$Path)
    if (-not $SigningEnabled) { return }
    & $SignTool sign /fd SHA256 /f $SigningCertificate /p $SigningPassword `
        /tr 'http://timestamp.digicert.com' /td SHA256 $Path
    if ($LASTEXITCODE -ne 0) { throw "代码签名失败：$Path" }
    Write-Host "已签名 $Path"
}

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
Sign-Executable $Executable
Write-Host "已生成 $Executable"

$UninstallerArgs = @(
    '--noconfirm',
    '--clean',
    '--onefile',
    '--windowed',
    '--name', 'XiaomaoUninstall',
    '--icon', (Join-Path $Root 'assets\icon.ico'),
    'windows\uninstall.py'
)
$UninstallerOutput = & $Python -m PyInstaller @UninstallerArgs 2>&1
$UninstallerExitCode = $LASTEXITCODE
$UninstallerOutput | Write-Host
if ($UninstallerExitCode -ne 0) {
    $UninstallerOutput | Set-Content (Join-Path $Root 'uninstaller-build.log')
    throw '卸载程序构建失败。'
}
$BuiltUninstaller = Join-Path $Root 'dist\XiaomaoUninstall.exe'
if (-not (Test-Path $BuiltUninstaller)) { throw "没有生成 $BuiltUninstaller" }
Sign-Executable $BuiltUninstaller
Copy-Item $BuiltUninstaller (Join-Path $Root 'dist\Xiaomao\XiaomaoUninstall.exe') -Force
New-Item -ItemType Directory -Path (Join-Path $Root 'dist\uninstaller') -Force | Out-Null
Copy-Item $BuiltUninstaller (Join-Path $Root 'dist\uninstaller\XiaomaoUninstall.exe') -Force
Write-Host "已生成 $BuiltUninstaller"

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
    Sign-Executable $Installer
    Write-Host "已生成 $Installer"
}
