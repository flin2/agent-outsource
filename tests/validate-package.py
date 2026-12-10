#!/usr/bin/env python3
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate package metadata and the public/private repository boundary."""

import json
import os
from pathlib import Path
import re
import sys
import subprocess


ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / 'plugins/outsource'
AGY = ROOT / 'plugins/outsource-antigravity'


def main():
    errors = []
    versions = []
    for host, catalog in (
        ('claude', '.claude-plugin/marketplace.json'),
        ('codex', '.agents/plugins/marketplace.json'),
    ):
        manifest = json.loads((PLUGIN / ('.' + host + '-plugin/plugin.json')).read_text())
        marketplace = json.loads((ROOT / catalog).read_text())
        if manifest['name'] != 'outsource' or marketplace['name'] != 'agent-outsource':
            errors.append(host + ': unexpected package name')
        entries = marketplace['plugins']
        if len(entries) != 1 or entries[0]['name'] != 'outsource':
            errors.append(host + ': expected exactly one outsource entry')
            continue
        entry = entries[0]
        source = entry['source']
        source_path = source if isinstance(source, str) else source['path']
        if source_path != './plugins/outsource':
            errors.append(host + ': unexpected marketplace source')
        versions.extend((manifest['version'], entry['version']))
        if 'metadata' in marketplace:
            versions.append(marketplace['metadata']['version'])
        if host == 'codex':
            if manifest.get('skills') != './codex-skills/':
                errors.append('codex: keep discovery separate from Claude skills')
            if not (PLUGIN / 'codex-skills').is_dir():
                errors.append('codex: skill directory is missing')
    agy_manifest = json.loads((AGY / 'plugin.json').read_text())
    if agy_manifest.get('name') != 'outsource':
        errors.append('antigravity: unexpected package name')
    versions.append(agy_manifest.get('version'))
    version_file = PLUGIN / 'scripts/outsource/__init__.py'
    version_text = version_file.read_text(encoding='utf-8') if version_file.is_file() else ''
    version_line = re.search(r"""^__version__[ \t]*=[ \t]*(['"])([0-9]+\.[0-9]+\.[0-9]+)\1[ \t]*$""", version_text, re.M)
    versions.append(version_line.group(2) if version_line else None)
    changelog = (PLUGIN / 'CHANGELOG.md').read_text()
    header = re.search(r'^## ([0-9]+\.[0-9]+\.[0-9]+) — ', changelog, re.M)
    versions.append(header.group(1) if header else None)
    if None in versions or len(set(versions)) != 1:
        errors.append('version mismatch: ' + repr(versions))
    if (ROOT / 'LICENSE').read_bytes() != (PLUGIN / 'LICENSE').read_bytes():
        errors.append('root and bundled licenses differ')

    required_files = (
        'scripts/outsource-job.py',
        'scripts/opencode-install.py',
        'scripts/outsource/__init__.py',
        'scripts/outsource/store.py',
        'scripts/outsource/lifecycle.py',
        'scripts/outsource/cli.py',
        'scripts/outsource/adapters/__init__.py',
        'scripts/outsource/adapters/opencode.py',
        'scripts/outsource/adapters/codex.py',
        'scripts/oc-run.sh',
        'scripts/oc-sub.sh',
        'scripts/oc-api.sh',
        'scripts/oc-model.py',
        'scripts/oc-session.py',
        'scripts/oc-setup.sh',
        'scripts/claude-setup.sh',
        'scripts/antigravity-setup.sh',
        'commands/setup.md',
        'commands/run.md',
        'commands/review.md',
        'commands/adversarial-review.md',
        'commands/status.md',
        'commands/result.md',
        'commands/resume.md',
        'commands/send.md',
        'commands/cancel.md',
        'agents/outsource-opencode-sub.md',
        'agents/outsource-opencode-api.md',
        'agents/outsource-codex.md',
        'agents/outsource-claude.md',
        'agents/outsource-antigravity.md',
        'skills/outsource-runtime/SKILL.md',
        'skills/outsource-prompting/SKILL.md',
        'prompts/review.md',
        'prompts/adversarial-review.md',
        'prompts/codex-runtime.md',
        'assets/icon.svg',
    )
    for relative in required_files:
        if not (PLUGIN / relative).is_file():
            errors.append('missing package file: ' + relative)
    claude_setup = PLUGIN / 'scripts/claude-setup.sh'
    if claude_setup.is_file() and not os.access(str(claude_setup), os.X_OK):
        errors.append('scripts/claude-setup.sh must be executable')
    antigravity_setup = PLUGIN / 'scripts/antigravity-setup.sh'
    if antigravity_setup.is_file() and not os.access(str(antigravity_setup), os.X_OK):
        errors.append('scripts/antigravity-setup.sh must be executable')
    for relative in ('test_lifecycle.py', 'test_notify.py', 'lifecycle_harness.py'):
        if not (ROOT / 'tests' / relative).is_file():
            errors.append('missing lifecycle test file: ' + relative)
    for skill in (
        'setup', 'run', 'review', 'adversarial-review',
        'status', 'result', 'resume', 'send', 'cancel',
    ):
        if not (PLUGIN / 'codex-skills' / ('outsource-' + skill) / 'SKILL.md').is_file():
            errors.append('missing Codex skill: outsource-' + skill)

    for path in sorted((PLUGIN / 'opencode/commands').glob('*.md')):
        frontmatter = path.read_text(encoding='utf-8').split('---', 2)
        if len(frontmatter) == 3 and re.search(r'^\s*subtask\s*:', frontmatter[1], re.M):
            errors.append('invalid OpenCode frontmatter: ' + str(path))
    if not os.access(str(PLUGIN / 'scripts/opencode-install.py'), os.X_OK):
        errors.append('scripts/opencode-install.py must be executable')

    for skill in ('setup', 'run', 'review', 'adversarial-review', 'status', 'result', 'resume', 'send', 'cancel', 'runtime'):
        if not (AGY / 'skills' / ('outsource-' + skill) / 'SKILL.md').is_file():
            errors.append('missing Antigravity skill: outsource-' + skill)

    check = subprocess.run([sys.executable, str(ROOT / 'tools/generate-host-files.py'), '--check'], capture_output=True, text=True)
    if check.returncode:
        errors.append('generated host files: ' + (check.stderr.strip() or check.stdout.strip()))

    host_docs = []
    for directory in ('commands', 'agents', 'skills', 'codex-skills'):
        host_docs.extend((PLUGIN / directory).rglob('*.md'))
    host_docs.extend((AGY / 'skills').rglob('*.md'))
    host_docs.extend((PLUGIN / 'opencode/commands').rglob('*.md'))
    reference_pattern = re.compile(r'(?P<path>(?:scripts|\.\./\.\./prompts)/[A-Za-z0-9._/-]+)')
    for doc in host_docs:
        content = doc.read_text(encoding='utf-8')
        package = AGY if AGY in doc.parents else PLUGIN
        for match in reference_pattern.finditer(content):
            reference = match.group('path')
            target = (package / reference) if reference.startswith('scripts/') else (doc.parent / reference)
            if not target.is_file():
                errors.append('{} references missing package file {}'.format(
                    doc.relative_to(ROOT), reference,
                ))
        for line_number, line in enumerate(content.splitlines(), 1):
            if 'outsource-job.py' in line and re.search(r'\brun\b', line) and '--backend' not in line:
                errors.append('{}:{} invokes run without --backend'.format(
                    doc.relative_to(ROOT), line_number,
                ))

    host_paths = (
        ('claude', (PLUGIN / 'commands').rglob('*.md')),
        ('codex', (PLUGIN / 'codex-skills').rglob('*.md')),
        ('antigravity', (AGY / 'skills').rglob('*.md')),
        ('opencode', (PLUGIN / 'opencode/commands').rglob('*.md')),
    )
    for host, paths in host_paths:
        for path in paths:
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if 'outsource-job.py' in line and re.search(r'\bpython3\b', line) and 'OUTSOURCE_JOB_HOST=' + host not in line:
                    errors.append('{}:{} invokes outsource-job.py without OUTSOURCE_JOB_HOST={}'.format(path.relative_to(ROOT), number, host))

    legacy_package_name = 'opencode' + '-' + 'helper'
    legacy_manager_name = 'oc' + '-' + 'job.py'
    legacy_environment_prefix = 'OC' + '_' + 'JOB_'
    forbidden_references = (
        legacy_package_name,
        legacy_manager_name,
        legacy_environment_prefix,
        legacy_package_name + '/state',
    )
    excluded_dirs = {'_archive', 'archive', '_dev', 'dev', '__pycache__'}
    for directory, child_dirs, filenames in os.walk(PLUGIN):
        child_dirs[:] = [name for name in child_dirs if name not in excluded_dirs]
        for filename in filenames:
            path = Path(directory) / filename
            if path.is_symlink() or not path.is_file():
                continue
            try:
                content = path.read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            for reference in forbidden_references:
                if reference in content:
                    errors.append('{} references {}'.format(path.relative_to(PLUGIN), reference))

    readme = (PLUGIN / 'README.md').read_text(encoding='utf-8')
    if 'KNOWN-LIMITATIONS' not in readme:
        errors.append('README must include a known-limitations section')
    for manifest_path in (PLUGIN / '.claude-plugin/plugin.json', PLUGIN / '.codex-plugin/plugin.json'):
        description = json.loads(manifest_path.read_text(encoding='utf-8'))['description'].casefold()
        if 'opencode' not in description or 'codex' not in description:
            errors.append(manifest_path.relative_to(PLUGIN).as_posix() + ': describe both OpenCode and Codex backends')

    # Backend-listing surfaces must name all four backends; this is a presence check on an explicit list, so keep the list in step with files that enumerate backends, and it does not verify the wording of each rule.
    backend_surfaces = (
        ROOT / 'README.md',
        ROOT / 'SECURITY.md',
        ROOT / '.claude-plugin/marketplace.json',
        ROOT / '.agents/plugins/marketplace.json',
        PLUGIN / 'README.md',
        PLUGIN / '.claude-plugin/plugin.json',
        PLUGIN / '.codex-plugin/plugin.json',
        PLUGIN / 'commands/run.md',
        PLUGIN / 'commands/review.md',
        PLUGIN / 'commands/adversarial-review.md',
        PLUGIN / 'commands/resume.md',
        PLUGIN / 'commands/send.md',
        PLUGIN / 'commands/setup.md',
        PLUGIN / 'codex-skills/outsource-run/SKILL.md',
        PLUGIN / 'codex-skills/outsource-review/SKILL.md',
        PLUGIN / 'codex-skills/outsource-resume/SKILL.md',
        PLUGIN / 'codex-skills/outsource-send/SKILL.md',
        PLUGIN / 'codex-skills/outsource-setup/SKILL.md',
        PLUGIN / 'codex-skills/outsource-result/SKILL.md',
        PLUGIN / 'skills/outsource-runtime/SKILL.md',
        PLUGIN / 'skills/outsource-prompting/SKILL.md',
        PLUGIN / 'prompts/codex-runtime.md',
        *(AGY / 'skills' / ('outsource-' + name) / 'SKILL.md' for name in ('run', 'review', 'resume', 'send', 'setup', 'result')),
        *(PLUGIN / 'opencode/commands' / ('outsource-' + name + '.md') for name in ('run', 'review', 'resume', 'send', 'setup', 'result')),
    )
    backend_terms = (
        ('OpenCode', r'\bopencode\b'),
        ('Codex', r'\bcodex\b'),
        ('Claude', r'\bclaude\b'),
        ('Antigravity', r'\bantigravity\b'),
    )
    for surface in backend_surfaces:
        text = surface.read_text(encoding='utf-8')
        missing = [name for name, pattern in backend_terms if not re.search(pattern, text, re.IGNORECASE)]
        if missing:
            errors.append('{}: backend surface does not name {}'.format(
                surface.relative_to(ROOT).as_posix(), ', '.join(missing),
            ))

    if errors:
        print('\n'.join('FAIL: ' + error for error in errors))
        return 1
    print('OK: package metadata, version ' + versions[0])
    return 0


if __name__ == '__main__':
    sys.exit(main())
