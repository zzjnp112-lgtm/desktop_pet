"""Check the user-level Linux autostart scripts without touching the real home."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class AutostartScripts(unittest.TestCase):
    def test_install_and_remove_autostart_entry(self):
        with tempfile.TemporaryDirectory(prefix='xiaomao config ') as temp:
            environment = dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp)
            install = ROOT / 'linux' / 'install-autostart.sh'
            remove = ROOT / 'linux' / 'remove-autostart.sh'
            installed = Path(temp) / 'autostart' / 'xiaomao-pet.desktop'
            result = subprocess.run([str(install)], cwd=ROOT, env=environment,
                                    capture_output=True, text=True, check=True)
            self.assertIn('已启用', result.stdout)
            self.assertTrue(installed.is_file())
            content = installed.read_text()
            self.assertIn('Type=Application', content)
            self.assertIn('Exec="' + str(ROOT / 'start.sh') + '"', content)
            self.assertIn('X-GNOME-Autostart-enabled=true', content)
            self.assertEqual(installed.stat().st_mode & 0o777, 0o600)
            subprocess.run([str(remove)], cwd=ROOT, env=environment, check=True,
                           capture_output=True, text=True)
            self.assertFalse(installed.exists())

    def test_install_fails_without_the_start_script(self):
        with tempfile.TemporaryDirectory() as temp:
            script = Path(temp) / 'linux' / 'install-autostart.sh'
            script.parent.mkdir()
            script.write_text((ROOT / 'linux' / 'install-autostart.sh').read_text())
            script.chmod(0o755)
            result = subprocess.run([str(script)], cwd=temp,
                                    env=dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp),
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('找不到可执行的启动脚本', result.stderr)
