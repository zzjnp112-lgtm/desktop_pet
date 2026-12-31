"""Exercise Windows-specific paths without changing the host platform."""

import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QSettings, QStandardPaths

import main
import model_keys
import user_store


class WindowsPaths(unittest.TestCase):
    def test_windows_control_endpoint_uses_app_local_data_and_named_pipe(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(main.sys, 'platform', 'win32'), \
                    patch.object(main.QStandardPaths, 'writableLocation', return_value=temp):
                lock, name = main.control_endpoint()
        self.assertTrue(lock.endswith(os.path.join('xiaomao-pet', 'instance.lock')))
        self.assertRegex(name, r'^xiaomao-pet-[0-9a-f]{16}$')

    def test_linux_control_endpoint_keeps_runtime_socket_name(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(main.sys, 'platform', 'linux'), \
                    patch.object(main.QStandardPaths, 'writableLocation', return_value=temp):
                lock, name = main.control_endpoint()
        self.assertEqual(lock, name + '.lock')
        self.assertTrue(name.endswith('xiaomao-pet.sock'))


class WindowsCredentials(unittest.TestCase):
    def test_windows_key_storage_uses_keyring_without_dbus(self):
        values = {}

        def set_password(service, username, value):
            values[(service, username)] = value

        def get_password(service, username):
            return values.get((service, username))

        def delete_password(service, username):
            values.pop((service, username), None)

        fake = types.SimpleNamespace(set_password=set_password, get_password=get_password,
                                     delete_password=delete_password)
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(model_keys.sys, 'platform', 'win32'), \
                patch.dict(sys.modules, {'keyring': fake}):
            prefs = QSettings(str(Path(temp) / 'desktop.ini'), QSettings.IniFormat)
            key = model_keys.DeepSeekKey(prefs)
            key.store('sk-windows-test', True)
            self.assertEqual(key.source, 'Windows 凭据管理器')
            key.session = ''
            self.assertEqual(key.resolve(), 'sk-windows-test')
            key.forget()
            self.assertEqual(key.resolve(), '')

    def test_bounded_file_reads_work_when_unix_flags_are_unavailable(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'prefs.json'
            path.write_bytes(b'{}')
            real_os = user_store.os

            class WindowsOs:
                O_RDONLY = real_os.O_RDONLY
                O_BINARY = getattr(real_os, 'O_BINARY', 0)

                def __getattr__(self, name):
                    if name in ('O_NONBLOCK', 'O_NOFOLLOW'):
                        raise AttributeError(name)
                    return getattr(real_os, name)

            with patch.object(user_store, 'os', WindowsOs()):
                self.assertEqual(user_store.read_bytes(path, 16), b'{}')


class WindowsPackaging(unittest.TestCase):
    def test_exe_build_scripts_include_runtime_assets_and_startup_task(self):
        root = Path(__file__).resolve().parents[1]
        batch = (root / 'start.bat').read_text(encoding='utf-8')
        build = (root / 'windows' / 'build-exe.ps1').read_text(encoding='utf-8')
        installer = (root / 'windows' / 'Xiaomao.iss').read_text(encoding='utf-8')
        uninstaller = (root / 'windows' / 'uninstall.py').read_text(encoding='utf-8')
        workflow = (root / '.github' / 'workflows' / 'windows-package.yml').read_text(encoding='utf-8')
        self.assertIn('.venv\\Scripts\\python.exe', batch)
        self.assertIn('--windowed', build)
        self.assertIn('--add-data', build)
        self.assertIn('keyring.backends.Windows', build)
        self.assertIn('/DAppVersion=$Version', build)
        self.assertIn('Compress-Archive', build)
        self.assertIn('Xiaomao.exe', installer)
        self.assertIn('{userstartup}', installer)
        self.assertIn('CloseApplications=yes', installer)
        self.assertIn('unins*.exe', uninstaller)
        self.assertIn('XiaomaoUninstall.exe', build)
        self.assertIn('SigningCertificate', build)
        self.assertIn('signtool', build)
        self.assertIn('WINDOWS_SIGNING_CERTIFICATE_BASE64', workflow)
        self.assertIn('WINDOWS_SIGNING_CERTIFICATE_PASSWORD', workflow)
        self.assertIn('update.json', workflow)
        self.assertIn('checksums.txt', workflow)
        self.assertTrue((root / 'assets' / 'icon.ico').is_file())


if __name__ == '__main__':
    unittest.main()
