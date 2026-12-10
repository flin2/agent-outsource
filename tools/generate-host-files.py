#!/usr/bin/env python3
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate host instructions and the Antigravity package.

Each host-src/<command>.md contains shared lines and optional host-only blocks. A block starts with `@@ claude`, `@@ codex`, `@@ antigravity`, `@@ opencode`, or comma-separated host names and ends with `@@ end`. The frontmatter is part of the same text. Outside blocks, lines are emitted for all hosts.

The <host> placeholder expands to the host name. <plugin-root> becomes <package-root> for Antigravity and OpenCode. host-src/runtime.md is copied as the Antigravity runtime.

Run from any directory. --check reports missing, stale, or unexpected files.
"""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / 'plugins/outsource'
AGY = ROOT / 'plugins/outsource-antigravity'
HOSTS = ('claude', 'codex', 'antigravity', 'opencode')
COMMANDS = ('setup', 'run', 'review', 'adversarial-review', 'status', 'result', 'resume', 'send', 'cancel')


def render(path):
    result = {host: [] for host in HOSTS}
    active = None
    for line in path.read_text(encoding='utf-8').splitlines(keepends=True):
        marker = line.rstrip('\n')
        if marker.startswith('@@ '):
            token = marker[3:]
            names = tuple(token.split(','))
            if active is None and names and all(name in HOSTS for name in names) and len(set(names)) == len(names):
                active = names
            elif token == 'end' and active is not None:
                active = None
            else:
                raise ValueError('{}: invalid marker {}'.format(path, marker))
        else:
            for host in (HOSTS if active is None else active):
                result[host].append(line)
    if active is not None:
        raise ValueError('{}: unclosed block'.format(path))
    rendered = {}
    for host, lines in result.items():
        content = ''.join(lines).replace('<host>', host)
        if host == 'opencode':
            while '\n\n\n' in content:
                content = content.replace('\n\n\n', '\n\n')
        if host in ('antigravity', 'opencode'):
            content = content.replace('<plugin-root>', '<package-root>')
        rendered[host] = content.encode('utf-8')
    return rendered


def has_hidden_component(path):
    return any(part.startswith('.') for part in path.parts)


def generated():
    outputs = {}
    for name in COMMANDS:
        rendered = render(ROOT / 'host-src' / (name + '.md'))
        outputs[PLUGIN / 'commands' / (name + '.md')] = (rendered['claude'], None)
        outputs[PLUGIN / 'codex-skills' / ('outsource-' + name) / 'SKILL.md'] = (rendered['codex'], None)
        outputs[AGY / 'skills' / ('outsource-' + name) / 'SKILL.md'] = (rendered['antigravity'], None)
        outputs[PLUGIN / 'opencode/commands' / ('outsource-' + name + '.md')] = (rendered['opencode'], None)
    outputs[AGY / 'skills/outsource-runtime/SKILL.md'] = ((ROOT / 'host-src/runtime.md').read_bytes(), None)
    source_manifest = json.loads((PLUGIN / '.claude-plugin/plugin.json').read_text(encoding='utf-8'))
    manifest = {'name': 'outsource', 'version': source_manifest['version'], 'description': 'Delegate tasks from Antigravity through OpenCode, Codex, Claude, or Antigravity backends.', 'author': source_manifest['author'], 'logo': 'assets/icon.svg'}
    outputs[AGY / 'plugin.json'] = ((json.dumps(manifest, indent=2) + '\n').encode(), None)
    scripts = PLUGIN / 'scripts'
    for source in scripts.rglob('*'):
        relative = source.relative_to(scripts)
        if (
            relative == Path('opencode-install.py')
            or '__pycache__' in relative.parts
            or has_hidden_component(relative)
            or not source.is_file()
        ):
            continue
        outputs[AGY / 'scripts' / relative] = (source.read_bytes(), stat.S_IMODE(source.stat().st_mode))
    for path in ('prompts/review.md', 'prompts/adversarial-review.md', 'LICENSE', 'assets/icon.svg'):
        source = PLUGIN / path
        outputs[AGY / path] = (source.read_bytes(), stat.S_IMODE(source.stat().st_mode))
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        outputs = generated()
        stale = []
        for path, (content, mode) in outputs.items():
            valid = path.is_file() and not path.is_symlink() and path.read_bytes() == content
            if mode is not None and valid:
                valid = (path.stat().st_mode & stat.S_IXUSR) == (mode & stat.S_IXUSR)
            if not valid:
                if args.check:
                    stale.append(path)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if path.is_symlink():
                        path.unlink()
                    path.write_bytes(content)
                    if mode is not None:
                        os.chmod(path, mode)
        agy_scripts = AGY / 'scripts'
        for directory in (PLUGIN / 'commands', PLUGIN / 'codex-skills', PLUGIN / 'opencode', AGY):
            for path in directory.rglob('*'):
                if '__pycache__' in path.parts:
                    continue
                if agy_scripts in path.parents and has_hidden_component(path.relative_to(agy_scripts)):
                    continue
                if (path.is_file() or path.is_symlink()) and path not in outputs:
                    stale.append(path)
        if stale:
            for path in sorted(stale):
                print('stale or unexpected: {}'.format(path.relative_to(ROOT)), file=sys.stderr)
            return 1
    except (OSError, ValueError, KeyError) as exc:
        print('generation failed: {}'.format(exc), file=sys.stderr)
        return 1
    print('OK: host files {}'.format('current' if args.check else 'generated'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
