#!/usr/bin/env python3
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise installation using an isolated OpenCode configuration."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / 'plugins/outsource'
SCRIPT = PACKAGE / 'scripts/opencode-install.py'


class OpenCodeInstallTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / 'config'
        self.base = self.config / 'opencode'
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.config))

    def run_install(self, *args, script=SCRIPT):
        return subprocess.run([sys.executable, str(script), *args], env=self.env, capture_output=True, text=True)

    def test_install_check_and_uninstall(self):
        result = self.run_install('install')
        self.assertEqual(result.returncode, 0, result.stderr)
        files = list((self.base / 'commands').glob('*.md'))
        expected_names = {path.name for path in (PACKAGE / 'opencode/commands').glob('*.md')}
        self.assertEqual({path.name for path in files}, expected_names)
        for path in files:
            content = path.read_text(encoding='utf-8')
            self.assertIn(str(PACKAGE.resolve()), content)
            self.assertNotIn('<package-root>', content)
        self.assertEqual(self.run_install('check').returncode, 0)
        self.assertEqual(self.run_install('install').returncode, 0)
        self.assertEqual(self.run_install('uninstall').returncode, 0)
        self.assertFalse(list(self.base.rglob('outsource-*.md')))
        self.assertFalse((self.base / 'agent-outsource-install.json').exists())

    def test_foreign_and_changed_files(self):
        path = self.base / 'commands/outsource-run.md'
        path.parent.mkdir(parents=True)
        path.write_text('foreign', encoding='utf-8')
        self.assertNotEqual(self.run_install('install').returncode, 0)
        self.assertEqual(path.read_text(encoding='utf-8'), 'foreign')
        self.assertEqual(self.run_install('install', '--force').returncode, 0)
        path.write_text('edited', encoding='utf-8')
        self.assertNotEqual(self.run_install('install').returncode, 0)
        self.assertNotEqual(self.run_install('check').returncode, 0)
        result = self.run_install('uninstall')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('warning', result.stderr)
        self.assertEqual(path.read_text(encoding='utf-8'), 'edited')
        self.assertEqual(len(list((self.base / 'commands').glob('outsource-*.md'))), 1)
        self.assertFalse((self.base / 'agent-outsource-install.json').exists())

    def test_moved_package_fails_check(self):
        copy = Path(self.temp.name) / 'package'
        shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns('__pycache__'))
        script = copy / 'scripts/opencode-install.py'
        self.assertEqual(self.run_install('install', script=script).returncode, 0)
        result = self.run_install('check')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('reinstall', result.stderr)

    def test_package_update_requires_reinstall(self):
        self.assertEqual(self.run_install('install').returncode, 0)
        manifest = self.base / 'agent-outsource-install.json'
        data = json.loads(manifest.read_text(encoding='utf-8'))
        data['package_version'] = '0.0.0'
        manifest.write_text(json.dumps(data), encoding='utf-8')
        self.assertNotEqual(self.run_install('check').returncode, 0)
        self.assertEqual(self.run_install('install').returncode, 0)
        self.assertEqual(self.run_install('check').returncode, 0)


if __name__ == '__main__':
    unittest.main()
