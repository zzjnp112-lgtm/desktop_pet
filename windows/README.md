# Windows 适配

本目录提供 Windows 10 和 Windows 11 的启动与安装脚本。程序使用 PySide6，不需要 X11、systemd 或 Linux Secret Service。

## 安装

在 PowerShell 中进入项目目录，执行

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\windows\install.ps1
```

脚本会创建项目专用的 `.venv`，安装 `PySide6` 和 `keyring`，并在当前用户的 Startup 文件夹创建「小铆」快捷方式。密钥勾选保存时使用 Windows 凭据管理器，未勾选时只在当前进程使用。

如果不希望开机启动，可以删除 `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\小铆.lnk`。删除快捷方式不会删除桌面位置、皮肤或记忆本。

## 生成 EXE 安装包

在 Windows 机器上先运行安装脚本，再安装 Inno Setup 6 并确保 `iscc.exe` 在 PATH 中。执行下面的命令会先生成 `dist\Xiaomao\Xiaomao.exe`，再生成 `dist\installer\小铆-像素桌宠-安装程序.exe`。

```powershell
.\windows\build-exe.ps1
```

只生成可运行的 EXE 目录而跳过安装包，可以执行 `.\windows\build-exe.ps1 -SkipInstaller`。也可以双击或在命令行运行 `windows\build-exe.bat`。安装程序使用当前用户权限，默认安装到 `%LOCALAPPDATA%\XiaomaoPet`，安装向导提供桌面快捷方式和登录 Windows 后自动启动选项。

## 启动和退出

```powershell
.\start.bat
.\start.bat --quit
```

再次运行启动脚本会唤回已有实例。程序使用 Windows 用户本地应用数据目录保存运行锁、聊天配置、记忆本和导入的 Skill。Windows 版本不会调用 `xprop`、XScreenSaver、Unix 信号唤醒套接字或 systemd。键鼠空闲时间不可用时，陪伴计时按程序运行时间计算。

## 已适配内容

- Windows 本地单实例锁和本地控制通道
- Windows 用户应用数据目录和 QSettings
- Windows 凭据管理器中的 DeepSeek 密钥保存
- Windows 透明窗口输入穿透、系统托盘、桌面拖动和抛接
- Windows 开机启动快捷方式

当前开发环境是 Linux。窗口层、DPI 缩放、输入穿透、托盘菜单和启动快捷方式仍需在真实 Windows 10 或 Windows 11 机器上完成验收。
