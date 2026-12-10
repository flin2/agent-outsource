#!/usr/bin/env python3
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the OpenCode commands into the user's configuration directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

PACKAGE = Path(__file__).resolve().parent.parent
NAMES = ('setup', 'run', 'review', 'adversarial-review', 'status', 'result', 'resume', 'send', 'cancel')
FILES = tuple('commands/outsource-' + name + '.md' for name in NAMES)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def read_manifest(path):
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding='utf-8'))
    files = data['files']
    if not isinstance(files, dict) or any(name not in FILES or not isinstance(value, str) for name, value in files.items()):
        raise ValueError('invalid manifest file list')
    if not isinstance(data['package_root'], str) or not isinstance(data['package_version'], str):
        raise ValueError('invalid manifest package information')
    return data


def current_content(path, expected):
    return not path.is_symlink() and path.is_file() and digest(path.read_bytes()) == expected


def desired():
    return {name: (PACKAGE / 'opencode' / name).read_text(encoding='utf-8').replace('<package-root>', str(PACKAGE)).encode('utf-8') for name in FILES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='action', required=True)
    install = subparsers.add_parser('install')
    install.add_argument('--force', action='store_true')
    subparsers.add_parser('uninstall')
    subparsers.add_parser('check')
    args = parser.parse_args()
    config = Path(os.environ.get('XDG_CONFIG_HOME') or (Path.home() / '.config')) / 'opencode'
    manifest_path = config / 'agent-outsource-install.json'
    try:
        manifest = read_manifest(manifest_path)
        if args.action == 'install':
            contents = desired()
            old = manifest['files'] if manifest else {}
            for name in FILES:
                path = config / name
                if (path.exists() or path.is_symlink()) and not (name in old and current_content(path, old[name])) and not args.force:
                    raise ValueError('refusing to overwrite unowned or changed file: {} (use --force)'.format(path))
            version = json.loads((PACKAGE / '.claude-plugin/plugin.json').read_text(encoding='utf-8'))['version']
            for name, content in contents.items():
                path = config / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.is_symlink():
                    path.unlink()
                path.write_bytes(content)
                print('installed {}'.format(path))
            record = {'package_root': str(PACKAGE), 'package_version': version, 'files': {name: digest(content) for name, content in contents.items()}}
            manifest_path.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
            print('wrote {}'.format(manifest_path))
        elif args.action == 'uninstall':
            if manifest is None:
                print('no installation manifest: {}'.format(manifest_path))
                return 0
            for name, checksum in manifest['files'].items():
                path = config / name
                if current_content(path, checksum):
                    path.unlink()
                    print('removed {}'.format(path))
                else:
                    print('warning: changed or missing file left in place: {}'.format(path), file=sys.stderr)
            manifest_path.unlink()
            print('removed {}'.format(manifest_path))
        else:
            version = json.loads((PACKAGE / '.claude-plugin/plugin.json').read_text(encoding='utf-8'))['version']
            if manifest is None or manifest['package_root'] != str(PACKAGE) or manifest['package_version'] != version or set(manifest['files']) != set(FILES):
                raise ValueError('installation missing or package changed; reinstall')
            for name, content in desired().items():
                if manifest['files'][name] != digest(content) or not current_content(config / name, manifest['files'][name]):
                    raise ValueError('{} is missing or changed; reinstall'.format(config / name))
            print('OpenCode installation is current')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print('opencode-install: {}'.format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
