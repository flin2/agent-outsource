#!/usr/bin/env python3
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Antigravity adapter contracts and stub CLI lifecycle checks."""
import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'plugins/outsource/scripts'
JOB = SCRIPTS / 'outsource-job.py'
sys.path.insert(0, str(SCRIPTS))
from outsource import store
from outsource.adapters import ExitInfo, get_adapter
from outsource.adapters.antigravity import READ_ONLY_GIT, READ_ONLY_GIT_DENY

TEMP_VARS = ('TMPDIR', 'TMP', 'TEMP')
STUB = r'''#!__PYTHON__
import json, os, pathlib, sys, time
args = sys.argv[1:]
session = args[args.index('--conversation') + 1] if '--conversation' in args else 'fixture-session'
scenario = os.environ.get('AGY_TEST_SCENARIO', 'success')
pathlib.Path(os.environ['AGY_TEST_CAPTURE']).write_text(json.dumps({'argv': args, 'cwd': os.getcwd(), 'env': {k: os.environ.get(k) for k in ('GEMINI_API_KEY', 'GOOGLE_API_KEY', 'AGY_ADC_AUTH', 'GIT_PAGER', 'TMPDIR', 'TMP', 'TEMP')}}))
def emit(event):
 print(json.dumps(event), flush=True)
emit({'event': 'init', 'conversation_id': session, 'init': {'model': 'fixture', 'cwd': '/workspace', 'tools': [], 'permission_mode': 'plan'}})
emit({'event': 'step_update', 'step_update': {'conversation_id': session, 'step_index': 0, 'state': 'DONE', 'step_type': 'user_input'}})
if scenario in ('late', 'late_hold'):
 barrier = pathlib.Path(os.environ['AGY_TEST_BARRIER'])
 while not barrier.exists(): time.sleep(.02)
 emit({'event': 'step_update', 'step_update': {'conversation_id': 'foreign', 'state': 'DONE'}})
 if scenario == 'late_hold':
  while True: time.sleep(1)
if scenario == 'slow':
 while True: time.sleep(1)
if scenario == 'foreign':
 session = 'foreign'
if scenario == 'missing': sys.exit(0)
if scenario == 'malformed': print('{broken', flush=True); sys.exit(0)
if scenario == 'truncated': sys.stdout.write('{"event":'); sys.stdout.flush(); sys.exit(0)
if scenario == 'agent_error': print('AGY_ERROR fixture failure', file=sys.stderr); sys.exit(3)
if scenario == 'hard_denied':
 for index, target in enumerate(('first.txt', 'second.txt'), 1):
  emit({'event': 'step_update', 'step_update': {
   'conversation_id': session, 'step_index': index, 'state': 'ERROR',
   'step_type': 'tool', 'tool_name': 'write_file', 'tool_info': {
    'name': 'write_file', 'parameters': {'Path': target}, 'error': {
     'type': 'TOOL_ERROR', 'message': 'permission check failed for write_file "' + target + '": Matches user-configured deny rule.'
    }
   }
  }})
result = {'conversation_id': session, 'status': 'SUCCESS', 'response': 'fixture response\n', 'num_turns': 1}
if scenario == 'empty': result['response'] = ''
if scenario == 'denied': result.update(response='partial', denied_actions=[{'action': 'command', 'display_name': 'Bash'}])
if scenario == 'error_status': result['status'] = 'ERROR'
if scenario == 'finished': result['finished_reason'] = 'print_timeout'
emit({'event': 'result', 'result': result})
if scenario == 'nonzero': sys.exit(7)
'''.replace('__PYTHON__', sys.executable)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(self.work.cleanup)
        root = pathlib.Path(self.work.name)
        self.artifacts = {key: str(root / key) for key in ('stdout', 'stderr', 'response', 'task', 'invocation')}
        self.artifacts['dir'] = str(root)
        pathlib.Path(self.artifacts['task']).write_text('task\n')
        self.adapter = get_adapter('antigravity')
        self.job = {'cwd': str(root), 'route': 'sub', 'write': False, 'options': {}}

    def stream(self, *events, tail=b''):
        pathlib.Path(self.artifacts['stdout']).write_bytes(b''.join(json.dumps(e).encode() + b'\n' for e in events) + tail)

    def test_invocations_and_validation(self):
        invocation = self.adapter.prepare(dict(self.job, model='model name', effort='max'), self.artifacts)
        self.assertEqual(invocation.argv[:7], ['agy', '--output-format', 'stream-json', '--model', 'model name', '--effort', 'max'])
        self.assertEqual(invocation.argv[invocation.argv.index('--mode') + 1], 'plan')
        settings = json.loads(invocation.argv[invocation.argv.index('--settings') + 1])
        self.assertEqual(settings['permissions'], {'allow': list(READ_ONLY_GIT), 'deny': list(READ_ONLY_GIT_DENY)})
        self.assertEqual(settings['permissions']['deny'], ['write_file(*)'])
        self.assertEqual(invocation.argv[-1], '--print=task\n')
        self.assertIsNone(invocation.stdin_path)
        pathlib.Path(self.artifacts['task']).write_text('x' * (100 * 1024))
        self.adapter.prepare(self.job, self.artifacts)
        pathlib.Path(self.artifacts['task']).write_text('x' * (100 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, '100 KiB'):
            self.adapter.prepare(self.job, self.artifacts)
        pathlib.Path(self.artifacts['task']).write_text('task\n')
        for key in ('GEMINI_API_KEY', 'GOOGLE_API_KEY', 'AGY_ADC_AUTH', 'GIT_PAGER'):
            self.assertIn(key, invocation.env_remove)
        resumed = self.adapter.prepare(dict(self.job, write=True), self.artifacts, 'resume-id')
        self.assertEqual(resumed.argv[resumed.argv.index('--conversation') + 1], 'resume-id')
        self.assertEqual(resumed.argv[resumed.argv.index('--mode') + 1], 'accept-edits')
        self.assertNotIn('--settings', resumed.argv)
        self.assertEqual(resumed.env_overrides, {})
        self.assertNotIn('GIT_PAGER', resumed.env_remove)
        for flag in ('--continue', '-c', '--dangerously-skip-permissions', '--sandbox', '--print-timeout', '--remote-agent', '--remote-control', '--new-project', '--prompt-interactive', '--input-format'):
            self.assertNotIn(flag, invocation.argv + resumed.argv)
        for options in ({'gateway': 'zen'}, {'effort': 'ultra'}, {'mode': 'send'}):
            with self.assertRaises(ValueError): self.adapter.validate(options)
        with mock.patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            with self.assertRaisesRegex(ValueError, 'GEMINI_API_KEY'): self.adapter.resolve_launch({'route': 'api'})
        with mock.patch.dict(os.environ, {'GEMINI_API_KEY': 'key'}):
            api = self.adapter.prepare(dict(self.job, route='api'), self.artifacts)
            self.assertNotIn('GEMINI_API_KEY', api.env_remove)
            self.assertIn('AGY_ADC_AUTH', api.env_remove)

    def test_read_only_git_allow_rules(self):
        prefix = 'command(regex:'
        self.assertEqual(len(READ_ONLY_GIT), 2)
        patterns = []
        for rule in READ_ONLY_GIT:
            self.assertTrue(rule.startswith(prefix + '^'))
            self.assertTrue(rule.endswith('$)'))
            patterns.append(re.compile(rule[len(prefix):-1]))
        accepted = (
            'git diff', 'git diff HEAD', 'git diff --cached --stat',
            'git diff main...HEAD -- src/a.py', 'git log --oneline -5', 'git log -n 3 --stat',
            'git show HEAD~1:README.md', 'git status --short', 'git rev-parse --show-toplevel',
            'git blame -w file.py', 'git ls-files --others --exclude-standard',
            'git merge-base HEAD main', 'git branch --show-current',
        )
        rejected = (
            'git diff --output=x HEAD', 'git diff --ext-diff', 'git diff --no-index a b',
            'git log --format=%H', 'git log > out', 'git diff HEAD; touch x',
            'git diff | tee x', 'git diff $(touch x)', 'git -c core.pager=x diff',
            'git log --output=x', 'git grep -O x', 'git diff --textconv', 'git status && rm x',
            'git diff "a b"', 'git branch -D x', 'git checkout x',
            'git diff HEAD\nHEAD', 'git diff HEAD\vHEAD', 'git diff HEAD\u00a0HEAD',
            'git branch --show-current HEAD',
        )
        for expected, commands in ((True, accepted), (False, rejected)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(any(pattern.fullmatch(command) for pattern in patterns), expected)

    def test_stream_classification_and_identity(self):
        init = {'event': 'init', 'conversation_id': 's', 'init': {}}
        result = {'event': 'result', 'result': {'conversation_id': 's', 'status': 'SUCCESS', 'response': 'answer'}}
        self.stream(init, {'event': 'unknown'}, result)
        self.assertEqual(self.adapter.observe_session(self.artifacts), 's')
        self.assertEqual(self.adapter.classify(ExitInfo(exit_code=0), self.artifacts).state, 'done')
        for extra, reason in (({'response': ''}, 'empty_response'), ({'denied_actions': [{'action': 'command'}]}, 'permission_denied'), ({'status': 'ERROR'}, 'error_status'), ({'finished_reason': 'error'}, 'finished_error')):
            with self.subTest(reason=reason):
                modified = {'event': 'result', 'result': dict(result['result'], **extra)}
                self.stream(init, modified)
                outcome = self.adapter.classify(ExitInfo(exit_code=0), self.artifacts)
                self.assertEqual(outcome.reason, reason)
        self.stream(init, result, result)
        self.assertEqual(self.adapter.classify(ExitInfo(exit_code=0), self.artifacts).reason, 'multiple_results')
        self.stream(init, tail=b'{broken')
        self.assertEqual(self.adapter.classify(ExitInfo(exit_code=0), self.artifacts).reason, 'truncated_stream')
        self.stream(init, tail=b'{broken\n')
        self.assertEqual(self.adapter.classify(ExitInfo(exit_code=0), self.artifacts).reason, 'malformed_stream')
        self.stream(init, tail=json.dumps({'event': 'result', 'result': {'conversation_id': 'foreign'}}).encode())
        self.assertTrue(self.adapter.has_conflicting_session_identity(self.artifacts))
        self.assertEqual(self.adapter.classify(ExitInfo(exit_code=0), self.artifacts).reason, 'session_identity_mismatch')
        pathlib.Path(self.artifacts['invocation']).write_text(json.dumps({'argv': ['agy', '--conversation', 'expected']}))
        self.stream(init, result)
        self.assertTrue(self.adapter.has_conflicting_session_identity(self.artifacts))
        self.assertIsNone(self.adapter.observe_session(self.artifacts))
        self.assertEqual(self.adapter.classify(ExitInfo(spawn_error='missing'), self.artifacts).reason, 'startup')
        self.stream({'event': 'init', 'conversation_id': 'expected'}, {'event': 'result', 'result': {'conversation_id': 'expected', 'status': 'SUCCESS', 'response': 'answer'}})
        self.assertEqual(self.adapter.classify(ExitInfo(exit_signal=15), self.artifacts).reason, 'signal_15')


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(self.work.cleanup)
        self.root = pathlib.Path(self.work.name)
        self.workspace = self.root / 'workspace'
        self.workspace.mkdir()
        self.home = self.root / 'home'; self.home.mkdir()
        self.bin = self.root / 'bin'; self.bin.mkdir()
        stub = self.bin / 'agy'; stub.write_text(STUB); stub.chmod(0o700)
        self.capture = self.root / 'capture'
        self.env = dict(os.environ, HOME=str(self.home), OUTSOURCE_JOB_STATE_DIR=str(self.root / 'state'), PATH=str(self.bin) + os.pathsep + os.environ.get('PATH', ''), AGY_TEST_CAPTURE=str(self.capture), PYTHONDONTWRITEBYTECODE='1')
        self.db = store.Store(str(self.root / 'state'))

    def runcli(self, *args, scenario='success', updates=None, text='task\n'):
        env = dict(self.env, AGY_TEST_SCENARIO=scenario, **(updates or {}))
        return subprocess.run([sys.executable, str(JOB)] + list(args), cwd=str(self.workspace), env=env, input=text, text=True, capture_output=True, timeout=30)

    def launch(self, *args, **kwargs):
        result = self.runcli(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def wait(self, job):
        result = self.runcli('wait', job, '--timeout', '15', '--interval', '.05')
        return result, self.db.get_job(job)

    def test_success_resume_permissions_routes_and_external(self):
        job = self.launch('run', '--backend', 'antigravity', '--write', '--stdin', updates={'GEMINI_API_KEY': 'secret', 'GOOGLE_API_KEY': 'other', 'AGY_ADC_AUTH': '1', 'GIT_PAGER': 'pager'})
        waited, parent = self.wait(job); self.assertEqual(waited.returncode, 0, waited.stderr)
        capture = json.loads(self.capture.read_text())
        self.assertEqual(capture['env'], {
            'GEMINI_API_KEY': None, 'GOOGLE_API_KEY': None, 'AGY_ADC_AUTH': None, 'GIT_PAGER': 'pager',
            **{key: self.env.get(key) for key in TEMP_VARS},
        })
        self.assertNotIn('--settings', capture['argv'])
        self.assertFalse((pathlib.Path(parent['artifact_dir']) / 'tmp').exists())
        self.assertEqual(parent['backend_session_id'], 'fixture-session')
        child = self.launch('resume', job, '--stdin', updates={'GIT_PAGER': 'pager'})
        waited, resumed = self.wait(child); self.assertEqual(waited.returncode, 0, waited.stderr)
        capture = json.loads(self.capture.read_text())
        args = capture['argv']
        self.assertIn('--settings', args); self.assertEqual(args[args.index('--mode')+1], 'plan')
        temp_dir = pathlib.Path(resumed['artifact_dir']) / 'tmp'
        self.assertTrue(temp_dir.is_dir())
        self.assertEqual(stat.S_IMODE(temp_dir.stat().st_mode), 0o700)
        self.assertNotIn(self.workspace, temp_dir.parents)
        self.assertEqual({key: capture['env'][key] for key in TEMP_VARS}, dict.fromkeys(TEMP_VARS, str(temp_dir)))
        self.assertEqual(args[args.index('--conversation')+1], 'fixture-session')
        self.assertEqual(resumed['route'], 'sub')
        directory = self.home / '.gemini/antigravity-cli/conversations'; directory.mkdir(parents=True)
        (directory / 'external.db').touch()
        external = self.launch('resume', '--session', 'external', '--backend', 'antigravity', '--route', 'api', '--stdin', updates={'GEMINI_API_KEY': 'key', 'AGY_ADC_AUTH': '1'})
        waited, external_job = self.wait(external); self.assertEqual(waited.returncode, 0, waited.stderr)
        capture = json.loads(self.capture.read_text())
        self.assertEqual(capture['env']['GEMINI_API_KEY'], 'key'); self.assertIsNone(capture['env']['AGY_ADC_AUTH'])
        self.assertEqual(external_job['backend_session_id'], 'external')
        self.assertEqual(capture['cwd'], str(self.workspace))
        self.assertNotEqual(self.runcli('resume', '--session', 'missing', '--backend', 'antigravity', '--stdin').returncode, 0)

    def test_hard_denials_are_diagnostic(self):
        job = self.launch('run', '--backend', 'antigravity', '--stdin', scenario='hard_denied')
        waited, record = self.wait(job)
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.assertEqual(record['state'], 'done')
        self.assertEqual(self.runcli('result', job).stdout, 'fixture response\n')
        diagnostics = self.runcli('result', job, '--stderr')
        self.assertEqual(diagnostics.returncode, 0, diagnostics.stderr)
        for target in ('first.txt', 'second.txt'):
            self.assertIn('permission check failed for write_file "{}"'.format(target), diagnostics.stdout)

    def test_failures(self):
        scenarios = {'empty': 'empty_response', 'denied': 'permission_denied', 'error_status': 'error_status', 'finished': 'finished_print_timeout', 'agent_error': 'agent_error', 'nonzero': 'exit_7', 'missing': 'missing_terminal_event', 'malformed': 'malformed_stream', 'truncated': 'truncated_stream', 'foreign': 'session_identity_mismatch'}
        for scenario, reason in scenarios.items():
            with self.subTest(scenario=scenario):
                job = self.launch('run', '--backend', 'antigravity', '--stdin', scenario=scenario)
                waited, record = self.wait(job)
                self.assertEqual(waited.returncode, 2, waited.stderr)
                self.assertEqual(record['failure_reason'], reason)
                if scenario == 'denied':
                    self.assertIn('command', pathlib.Path(record['stderr_path']).read_text())
                    self.assertEqual(pathlib.Path(record['response_path']).read_text(), 'partial')
                if scenario == 'agent_error': self.assertIn('AGY_ERROR', pathlib.Path(record['stderr_path']).read_text())
                if scenario == 'foreign':
                    self.assertIsNone(record['backend_session_id'])
                    refused = self.runcli('resume', job, '--stdin')
                    self.assertIn('ambiguous backend session identity', refused.stderr)

    def test_prelaunch_rejections(self):
        for args, text in ((('run', '--backend', 'antigravity', '--stdin'), 'é' * 51201), (('run', '--backend', 'antigravity', '--route', 'api', '--stdin'), 'task'), (('send', '--backend', 'antigravity', '--session', 'id', '--stdin'), 'task'), (('run', '--backend', 'antigravity', '--zen', '--stdin'), 'task'), (('run', '--backend', 'antigravity', '--network', '--stdin'), 'task'), (('run', '--backend', 'antigravity', '--service-tier', 'fast', '--stdin'), 'task')):
            with self.subTest(args=args):
                self.assertNotEqual(self.runcli(*args, text=text, updates={'GEMINI_API_KEY': ''}).returncode, 0)

    def test_resumed_conflict_and_missing_executable(self):
        parent = self.launch('run', '--backend', 'antigravity', '--stdin')
        waited, _ = self.wait(parent)
        self.assertEqual(waited.returncode, 0, waited.stderr)
        child = self.launch('resume', parent, '--stdin', scenario='foreign')
        waited, record = self.wait(child)
        self.assertEqual(waited.returncode, 2, waited.stderr)
        self.assertEqual(record['failure_reason'], 'session_identity_mismatch')
        self.assertIsNone(record['backend_session_id'])
        self.assertIn('ambiguous backend session identity', self.runcli('resume', child, '--stdin').stderr)
        empty = self.root / 'empty-bin'
        empty.mkdir()
        job = self.launch('run', '--backend', 'antigravity', '--stdin', updates={'PATH': str(empty)})
        waited, record = self.wait(job)
        self.assertEqual(waited.returncode, 2, waited.stderr)
        self.assertEqual(record['failure_reason'], 'startup')

    def test_late_conflict_refuses_resume(self):
        barrier = self.root / 'barrier-late'
        job = self.launch('run', '--backend', 'antigravity', '--stdin', scenario='late', updates={'AGY_TEST_BARRIER': str(barrier)})
        deadline = time.monotonic() + 10
        claim = None
        while time.monotonic() < deadline:
            with self.db.transaction() as conn:
                claim = conn.execute('SELECT backend_session_id FROM session_claims WHERE job_id=?', (job,)).fetchone()
            if claim:
                break
            time.sleep(.05)
        self.assertIsNotNone(claim)
        barrier.touch()
        waited, record = self.wait(job)
        self.assertEqual(waited.returncode, 2, waited.stderr)
        self.assertEqual(record['failure_reason'], 'session_identity_mismatch')
        self.assertIsNone(record['backend_session_id'])
        self.assertIn('ambiguous backend session identity', self.runcli('resume', job, '--stdin').stderr)

    def test_cancellation_after_conflict(self):
        barrier = self.root / 'barrier'
        job = self.launch('run', '--backend', 'antigravity', '--stdin', scenario='late_hold', updates={'AGY_TEST_BARRIER': str(barrier)})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with self.db.transaction() as conn:
                claim = conn.execute('SELECT backend_session_id FROM session_claims WHERE job_id=?', (job,)).fetchone()
            if claim: break
            time.sleep(.05)
        self.assertIsNotNone(claim)
        barrier.touch()
        while time.monotonic() < deadline:
            record = self.db.get_job(job)
            if pathlib.Path(record['stdout_path']).exists() and 'foreign' in pathlib.Path(record['stdout_path']).read_text(): break
            time.sleep(.05)
        else: self.fail('conflict not emitted')
        cancelled = self.runcli('cancel', job, '--timeout', '8')
        self.assertEqual(cancelled.returncode, 3, cancelled.stderr)
        record = self.db.get_job(job)
        self.assertEqual(record['state'], 'cancelled'); self.assertIsNone(record['backend_session_id'])
        self.assertIn('ambiguous backend session identity', self.runcli('resume', job, '--stdin').stderr)

if __name__ == '__main__': unittest.main()
