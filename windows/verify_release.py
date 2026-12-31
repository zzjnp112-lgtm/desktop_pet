"""Validate all files referenced by a Windows Release before publication."""

import argparse
from hashlib import sha256
import json
from pathlib import Path


FILES = ('xiaomao-windows-installer.exe', 'xiaomao-windows-portable.zip',
         'XiaomaoUninstall.exe')


def file_path(root, name):
    """Resolve the installer from the build output subdirectory."""
    return root / 'installer' / name if name == FILES[0] else root / name


def digest(path):
    value = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def verify(directory, version):
    root = Path(directory)
    manifest = json.loads((root / 'update.json').read_text(encoding='utf-8-sig'))
    expected = {name: digest(file_path(root, name)) for name in FILES}
    if manifest.get('version') != version:
        raise ValueError('update.json version does not match the tag')
    if manifest.get('sha256') != expected[FILES[0]]:
        raise ValueError('update.json checksum does not match the installer')
    lines = (root / 'checksums.txt').read_text(encoding='ascii').splitlines()
    actual = {}
    for line in lines:
        fields = line.strip().split()
        if not fields:
            continue
        if len(fields) != 2:
            raise ValueError('checksums.txt contains an invalid line')
        checksum, name = fields
        actual[name] = checksum.lower()
    if actual != expected:
        raise ValueError(f'checksums.txt does not match the release files: {actual} != {expected}')
    return expected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dist', required=True)
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    for name in FILES:
        if not file_path(Path(args.dist), name).is_file():
            raise SystemExit(f'missing release file: {name}')
    verify(args.dist, args.version)
    print('Release files, checksums, and update manifest verified.')


if __name__ == '__main__':
    main()
