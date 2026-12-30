"""Launch the installed Inno Setup uninstaller for the current user."""

import ctypes
from pathlib import Path
import subprocess
import sys


APP_NAME = '小铆像素桌宠'
DEFAULT_INSTALL_DIR = Path.home() / 'AppData' / 'Local' / 'XiaomaoPet'


def _registry_install_locations():
    if sys.platform != 'win32':
        return []
    import winreg

    locations = []
    roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    base = r'Software\Microsoft\Windows\CurrentVersion\Uninstall'
    for root in roots:
        try:
            with winreg.OpenKey(root, base) as uninstall:
                for index in range(winreg.QueryInfoKey(uninstall)[0]):
                    try:
                        name = winreg.EnumKey(uninstall, index)
                        with winreg.OpenKey(uninstall, name) as entry:
                            display_name = winreg.QueryValueEx(entry, 'DisplayName')[0]
                            install_location = winreg.QueryValueEx(entry, 'InstallLocation')[0]
                    except (OSError, TypeError):
                        continue
                    if (isinstance(display_name, str) and APP_NAME in display_name and
                            isinstance(install_location, str) and install_location):
                        locations.append(Path(install_location))
        except OSError:
            continue
    return locations


def find_uninstaller():
    """Return the installed Inno Setup uninstaller, if one is available."""
    locations = _registry_install_locations() + [DEFAULT_INSTALL_DIR]
    seen = set()
    for location in locations:
        location = location.expanduser()
        key = str(location).casefold()
        if key in seen:
            continue
        seen.add(key)
        for candidate in sorted(location.glob('unins*.exe')):
            if candidate.is_file():
                return candidate
    return None


def show_error(message):
    if sys.platform == 'win32':
        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)


def main():
    if sys.platform != 'win32':
        show_error('卸载程序只能在 Windows 上运行。')
        return 1
    uninstaller = find_uninstaller()
    if uninstaller is None:
        show_error('没有找到小铆的安装目录，请从 Windows 设置中的“应用”页面卸载。')
        return 1
    try:
        subprocess.Popen([str(uninstaller)], cwd=str(uninstaller.parent))
    except OSError:
        show_error('无法启动小铆卸载程序，请从 Windows 设置中的“应用”页面卸载。')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
