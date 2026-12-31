"""Check the Windows release verifier with generated files."""

from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from windows.verify_release import verify


class ReleaseVerify(unittest.TestCase):
    def test_verifies_manifest_and_all_hashes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            files = ('xiaomao-windows-installer.exe', 'xiaomao-windows-portable.zip',
                     'XiaomaoUninstall.exe')
            hashes = {}
            for index, name in enumerate(files):
                path = root / 'installer' / name if index == 0 else root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(bytes([index + 1]) * (index + 2))
                hashes[name] = sha256(path.read_bytes()).hexdigest()
            (root / 'checksums.txt').write_text(
                '\n'.join(f'{digest}  {name}' for name, digest in hashes.items()) + '\n',
                encoding='ascii')
            (root / 'update.json').write_text(json.dumps({
                'version': '0.9.12', 'sha256': hashes[files[0]],
            }), encoding='utf-8')
            self.assertEqual(verify(root, '0.9.12'), hashes)

    def test_rejects_tampered_installer(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('xiaomao-windows-installer.exe', 'xiaomao-windows-portable.zip',
                         'XiaomaoUninstall.exe'):
                path = root / 'installer' / name if name.startswith('xiaomao-windows-installer') else root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'original')
            digest = sha256(b'original').hexdigest()
            (root / 'checksums.txt').write_text(
                '\n'.join(f'{digest}  {name}' for name in (
                    'xiaomao-windows-installer.exe', 'xiaomao-windows-portable.zip',
                    'XiaomaoUninstall.exe')) + '\n', encoding='ascii')
            (root / 'update.json').write_text(json.dumps({
                'version': '0.9.12', 'sha256': digest,
            }), encoding='utf-8')
            (root / 'installer' / 'xiaomao-windows-installer.exe').write_bytes(b'tampered')
            with self.assertRaises(ValueError):
                verify(root, '0.9.6')
