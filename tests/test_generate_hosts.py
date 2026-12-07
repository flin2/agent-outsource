#!/usr/bin/env python3
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check host regeneration after source or version changes."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
GENERATOR = 'tools/generate-host-files.py'
VERSION_WRITER = '_private/set-version.py'


class GenerateHostsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        for relative in ('host-src', 'plugins/agent-relay', 'plugins/agent-relay-antigravity'):
            shutil.copytree(ROOT / relative, self.repo / relative, ignore=shutil.ignore_patterns('__pycache__'))
        self.copy_file(GENERATOR)

    def copy_file(self, relative):
        target = self.repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)

    def run_tool(self, script, *args):
        return subprocess.run([sys.executable, script, *args], cwd=self.repo, capture_output=True, text=True)

    @unittest.skipUnless((ROOT / VERSION_WRITER).is_file(), 'private version writer is unavailable')
    def test_version_change_keeps_generated_package_current(self):
        for relative in (VERSION_WRITER, '.claude-plugin/marketplace.json', '.agents/plugins/marketplace.json'):
            self.copy_file(relative)
        result = self.run_tool(VERSION_WRITER, 'set', '9.9.9')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        manifest = self.repo / 'plugins/agent-relay-antigravity/plugin.json'
        self.assertEqual(json.loads(manifest.read_text(encoding='utf-8'))['version'], '9.9.9')
        result = self.run_tool(GENERATOR, '--check')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_changed_source_reports_stale_output(self):
        source = self.repo / 'host-src/run.md'
        source.write_text(source.read_text(encoding='utf-8') + '\n', encoding='utf-8')
        result = self.run_tool(GENERATOR, '--check')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('plugins/agent-relay/commands/run.md', result.stderr)


if __name__ == '__main__':
    unittest.main()
