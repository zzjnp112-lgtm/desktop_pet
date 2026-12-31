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

## 一键生成 EXE

最简单的流程只需要安装 Python，然后双击 `windows\build-exe.bat`。脚本会自动创建 `.venv`、安装 PyInstaller、PySide6 和 keyring，并生成 `dist\Xiaomao\Xiaomao.exe`。

没有安装 Inno Setup 时，脚本会自动生成 `dist\xiaomao-windows-portable.zip`。解压这个 ZIP 后可以直接运行 `Xiaomao\Xiaomao.exe`。

需要完整安装程序时，再安装 Inno Setup 6 并把 `iscc.exe` 加入 PATH，然后再次双击 `windows\build-exe.bat`。这时会额外生成 `dist\installer\xiaomao-windows-installer.exe`。安装向导使用当前用户权限，支持桌面快捷方式和登录 Windows 后自动启动。

## 远程更新

正式 Windows 发布由 GitHub Releases 提供。安装版会在启动后延迟检查一次更新，也可以从托盘菜单选择「检查更新」。检查失败不会影响桌宠运行，界面会提示稍后从菜单重试。

更新信息来自仓库的 `update.json`。客户端只接受本仓库 Releases 地址的安装程序，下载完成后会核对 `sha256`，校验成功才启动安装程序。下载超限、网络中断或校验失败会删除临时文件。安装程序启动失败时，客户端提供重试，并保留已经校验过的安装程序供手动运行。安装程序会关闭旧的小铆并更新同一个安装目录，用户的皮肤、记忆、聊天配置和开机启动设置保留在用户数据目录中。

Windows 构建支持可选的 Authenticode 签名。GitHub Actions 默认保持未签名构建，配置仓库 Secrets `WINDOWS_SIGNING_CERTIFICATE_BASE64` 和 `WINDOWS_SIGNING_CERTIFICATE_PASSWORD` 后，会在生成安装包前签名 `Xiaomao.exe`、`XiaomaoUninstall.exe` 和安装程序。证书内容应是经过 Base64 编码的 PFX 文件，密码只放在 GitHub Secrets 中，不要提交到仓库。

发布新版本时，先更新根目录 `version.py` 的 `APP_VERSION`，再创建同版本的 `v<版本号>` 标签。Windows 工作流会生成安装程序、便携版、`checksums.txt` 和 `update.json`，并把它们上传到 Release。版本号必须使用 `major.minor.patch`，例如 `0.9.0`。

便携版也能使用「检查更新」发现新版本，但更新会启动安装程序。需要继续使用便携版时，请从 Release 下载新的 ZIP 并替换旧目录。

每个 Windows Release 还会提供 `XiaomaoUninstall.exe`。运行它会自动查找当前用户的小铆安装目录并启动卸载程序。找不到安装目录时，可以从 Windows 设置的「应用」页面卸载。

PowerShell 等价命令如下。

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\windows\build-exe.ps1
```

只生成 EXE 目录并跳过便携 ZIP 或安装程序，可以执行 `.\windows\build-exe.ps1 -SkipInstaller`。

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
