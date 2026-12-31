"""Test release metadata validation without network access."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import updates


class ReleaseVersions(unittest.TestCase):
    def test_normalizes_release_tags(self):
        self.assertEqual(updates.normalize_version('v0.8.1'), '0.8.1')
        self.assertEqual(updates.normalize_version('v0.8.1-windows.13'), '0.8.1')
        self.assertGreater(updates.version_key('0.8.2'), updates.version_key('0.8.1'))

    def test_rejects_invalid_version(self):
        with self.assertRaises(updates.UpdateError):
            updates.normalize_version('latest')


class ReleaseManifest(unittest.TestCase):
    def test_retries_transient_manifest_failure(self):
        payload = {
            'version': '0.9.4',
            'installer': 'https://github.com/zzjnp112-lgtm/desktop_pet/releases/download/v0.9.4/xiaomao-windows-installer.exe',
            'sha256': 'a' * 64,
            'release': 'https://github.com/zzjnp112-lgtm/desktop_pet/releases/tag/v0.9.4',
            'notes': '更新',
        }
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, size):
                del size
                import json
                return json.dumps(payload).encode()

        with patch.object(updates, 'urlopen', side_effect=(TimeoutError('slow'), Response())):
            info = updates.check_for_update('0.9.3')
        self.assertEqual(info.version, '0.9.4')

    def test_returns_only_a_newer_release(self):
        payload = {
            'version': '0.8.1',
            'installer': 'https://github.com/zzjnp112-lgtm/desktop_pet/releases/download/v0.8.1/xiaomao-windows-installer.exe',
            'sha256': 'a' * 64,
            'release': 'https://github.com/zzjnp112-lgtm/desktop_pet/releases/tag/v0.8.1',
            'notes': '更新',
        }
        with patch.object(updates, '_read_json', return_value=payload):
            info = updates.check_for_update('0.8.0')
        self.assertEqual(info.version, '0.8.1')
        self.assertEqual(info.sha256, 'a' * 64)

        with patch.object(updates, '_read_json', return_value=payload):
            self.assertIsNone(updates.check_for_update('0.8.1'))

    def test_reports_actionable_timeout_message(self):
        with patch.object(updates, 'urlopen', side_effect=TimeoutError('slow')):
            with self.assertRaisesRegex(updates.UpdateError, '超时.*代理'):
                updates.check_for_update('0.8.0')

    def test_rejects_installer_outside_release_host(self):
        payload = {
            'version': '0.8.1',
            'installer': 'https://example.test/xiaomao.exe',
            'sha256': 'a' * 64,
            'release': 'https://github.com/zzjnp112-lgtm/desktop_pet/releases/tag/v0.8.1',
        }
        with patch.object(updates, '_read_json', return_value=payload), \
                self.assertRaises(updates.UpdateError):
            updates.check_for_update('0.8.0')


class InstallerDownload(unittest.TestCase):
    def test_download_verifies_checksum_before_replacing_file(self):
        content = b'installer bytes'
        info = updates.UpdateInfo(
            '0.8.1',
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/download/v0.8.1/xiaomao-windows-installer.exe',
            sha256(content).hexdigest(),
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/tag/v0.8.1',
            '',
        )

        class Response:
            def __init__(self):
                self.content = content

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, size):
                del size
                result = self.content
                self.content = b''
                return result

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(updates, 'urlopen', return_value=Response()):
            path = updates.download_installer(info, directory)
            self.assertEqual(Path(path).read_bytes(), content)

    def test_download_removes_partial_file_after_transport_failure(self):
        info = updates.UpdateInfo(
            '0.8.1',
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/download/v0.8.1/xiaomao-windows-installer.exe',
            'a' * 64,
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/tag/v0.8.1',
            '',
        )
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(updates, 'urlopen', side_effect=OSError('offline')):
            with self.assertRaises(updates.UpdateError):
                updates.download_installer(info, directory)
            self.assertFalse(list(Path(directory).glob('*.download')))

    def test_download_removes_partial_file_after_size_limit(self):
        info = updates.UpdateInfo(
            '0.8.1',
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/download/v0.8.1/xiaomao-windows-installer.exe',
            'a' * 64,
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/tag/v0.8.1',
            '',
        )

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, size):
                del size
                return b'abcd'

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(updates, '_MAX_INSTALLER_BYTES', 3), \
                patch.object(updates, 'urlopen', return_value=Response()):
            with self.assertRaises(updates.UpdateError):
                updates.download_installer(info, directory)
            self.assertFalse(list(Path(directory).glob('*.download')))


if __name__ == '__main__':
    unittest.main()
