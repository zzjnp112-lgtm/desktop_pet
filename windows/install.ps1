$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$PyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
$PyArgs = @('-3')
if ($null -eq $PyLauncher) {
    $PyLauncher = Get-Command python.exe -ErrorAction SilentlyContinue
    $PyArgs = @()
}
if ($null -eq $PyLauncher) {
    throw '未找到 Python。请安装 Python 3.10 或更高版本，并勾选加入 PATH。'
}

& $PyLauncher.Source @PyArgs -m venv (Join-Path $Root '.venv')
$Python = Join-Path $Root '.venv\Scripts\python.exe'
& $Python -m pip install --upgrade pip
& $Python -m pip install PySide6 keyring

$Startup = [Environment]::GetFolderPath('Startup')
$ShortcutPath = Join-Path $Startup '小铆.lnk'
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = (Join-Path $Root 'start.bat')
$Shortcut.WorkingDirectory = $Root
$Shortcut.Description = '小铆像素桌宠'
$Shortcut.IconLocation = (Join-Path $Root 'assets\icon.ico')
$Shortcut.Save()

Write-Host "已安装到 $Root"
Write-Host "已创建开机自启动 $ShortcutPath"
Write-Host '手动启动可运行 .\start.bat，退出可运行 .\start.bat --quit'
