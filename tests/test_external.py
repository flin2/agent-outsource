#!/usr/bin/env python3
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for sessions agent-outsource did not start: `resume --session` and `send`."""

import contextlib
import io
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'plugins/outsource/scripts'
JOB_PATH = SCRIPTS / 'outsource-job.py'
sys.path.insert(0, str(SCRIPTS))

from outsource import cli, lifecycle, sessions, store
from outsource.adapters import ExitInfo, get_adapter, send_invocation
from outsource.send import _CodexTurnWatcher, message_state, stop_line


SESSION = '01a1dd1b-6aeb-7b12-9546-31cc2d3f8197'

# `codex queue` appends a queue-triggered turn to the rollout; `codex exec` records its argv.
CODEX_STUB = r'''#!__PYTHON__
import json
import os
import sys
import time

args = sys.argv[1:]
if args and args[0] == 'queue':
    thread = args[args.index('--thread') + 1]
    message = args[args.index('--message') + 1]
    mode = os.environ.get('FAKE_QUEUE_MODE', 'reply')
    calls_path = os.environ.get('FAKE_QUEUE_CALLS')
    call_index = 0
    if calls_path:
        if os.path.exists(calls_path):
            with open(calls_path, 'r', encoding='utf-8') as stream:
                call_index = sum(1 for line in stream if line.strip())
        with open(calls_path, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps({'thread': thread, 'message': message}) + '\n')
    delay = float(os.environ.get('FAKE_QUEUE_DELAY', '0'))
    if delay > 0 and call_index == 0:
        started = os.environ.get('FAKE_QUEUE_DELAY_STARTED')
        release = os.environ.get('FAKE_QUEUE_DELAY_RELEASE')
        if started:
            with open(started, 'w', encoding='utf-8') as stream:
                stream.write('waiting\n')
        deadline = time.monotonic() + delay
        while release and not os.path.exists(release) and time.monotonic() < deadline:
            time.sleep(0.01)
    if mode == 'fail':
        sys.stderr.write('queue refused\n')
        raise SystemExit(4)
    if mode != 'hold':
        with open(os.environ['FAKE_ROLLOUT'], 'a', encoding='utf-8') as stream:
            def emit(kind, payload):
                stream.write(json.dumps({'type': kind, 'payload': payload}) + '\n')
            if mode == 'interleave':
                emit('event_msg', {'type': 'task_started', 'turn_id': 'other'})
                emit('response_item', {'type': 'message', 'role': 'user',
                                       'content': [{'type': 'input_text', 'text': 'someone else'}]})
                emit('event_msg', {'type': 'task_complete', 'turn_id': 'other',
                                   'last_agent_message': 'not ours'})
            emit('event_msg', {'type': 'task_started', 'turn_id': 'ours',
                               'turn_attribution': {'turn_trigger': 'queue'}})
            emit('response_item', {'type': 'message', 'role': 'user',
                                   'content': [{'type': 'input_text', 'text': message}]})
            if mode == 'abort':
                emit('event_msg', {'type': 'turn_aborted', 'turn_id': 'ours', 'reason': 'interrupted'})
            else:
                emit('event_msg', {'type': 'task_complete', 'turn_id': 'ours',
                                   'last_agent_message': 'reply to: ' + message.strip()})
    accepted_path = os.environ.get('FAKE_QUEUE_ACCEPTED')
    if accepted_path:
        with open(accepted_path, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps(message) + '\n')
    print('Queued message m1 for thread {}.'.format(thread))
    raise SystemExit(0)
if args and args[0] == 'exec':
    with open(os.environ['FAKE_EXEC_CAPTURE'], 'w', encoding='utf-8') as stream:
        json.dump(args, stream)
    out = args[args.index('--output-last-message') + 1]
    sys.stdin.read()
    print(json.dumps({'type': 'thread.started', 'thread_id': os.environ['FAKE_THREAD']}))
    print(json.dumps({'type': 'turn.started'}))
    print(json.dumps({'type': 'turn.completed'}))
    with open(out, 'w', encoding='utf-8') as stream:
        stream.write('resumed ok\n')
    raise SystemExit(0)
raise SystemExit(90)
'''

OPENCODE_STUB = r'''#!__PYTHON__
import json
import os
import sys

legacy = os.environ.get('FAKE_OC_LEGACY') == '1'
if sys.argv[1:3] == ['run', '--help']:
    print('  --attach string\n  --dir string\n  --variant string' if legacy else '  --session string\n  --auto')
    sys.exit(0)
if sys.argv[1:3] == ['session', 'export']:
    if sys.argv[3] == 'ses_missing':
        print('Session not found: ses_missing', file=sys.stderr)
        sys.exit(1)
    print(json.dumps({'info': {'id': sys.argv[3]}, 'messages': []}))
    sys.exit(0)
with open(os.environ['FAKE_OC_CAPTURE'], 'w', encoding='utf-8') as stream:
    json.dump({'argv': sys.argv[1:], 'cwd': os.getcwd()}, stream)
print('\x1b[1mreply from opencode\x1b[0m')
'''


def _write_stub(path, text):
    path.write_text(text.replace('__PYTHON__', sys.executable), encoding='utf-8')
    path.chmod(0o700)


def _rollout_lines(*records):
    return ''.join(json.dumps(record) + '\n' for record in records)


class Fixture(unittest.TestCase):
    def setUp(self):
        scratch = os.environ.get('TMPDIR')
        self.work = tempfile.TemporaryDirectory(prefix='outsource-external-', dir=scratch)
        self.addCleanup(self.work.cleanup)
        self.root = pathlib.Path(self.work.name)
        self.home = self.root / 'home'
        self.workspace = self.root / 'workspace'
        self.workspace.mkdir()
        self.codex_home = self.home / '.codex'
        day = self.codex_home / 'sessions' / '2026' / '11' / '14'
        day.mkdir(parents=True)
        self.rollout = day / 'rollout-2026-11-14T20-48-44-{}.jsonl'.format(SESSION)
        self.rollout.write_text(_rollout_lines(
            {'type': 'session_meta', 'payload': {'id': SESSION, 'cwd': str(self.workspace)}},
            {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 't0'}},
            {'type': 'event_msg', 'payload': {'type': 'task_complete', 'turn_id': 't0',
                                              'last_agent_message': 'hi'}},
        ), encoding='utf-8')
        self.bin_dir = self.root / 'bin'
        self.bin_dir.mkdir()
        _write_stub(self.bin_dir / 'codex', CODEX_STUB)
        _write_stub(self.bin_dir / 'opencode', OPENCODE_STUB)
        self.state = self.root / 'state'
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith('OUTSOURCE_JOB_') and key not in (
                'CLAUDE_CODE_SESSION_ID', 'CLAUDE_PLUGIN_DATA', 'PLUGIN_DATA',
                'CODEX_THREAD_ID', 'CODEX_SESSION_ID', 'CODEX_HOME', 'CLAUDE_CONFIG_DIR',
            )
        }
        self.env.update({
            'HOME': str(self.home),
            'XDG_STATE_HOME': str(self.root / 'xdg'),
            'OUTSOURCE_JOB_STATE_DIR': str(self.state),
            'OUTSOURCE_JOB_HOST': 'claude',
            'OUTSOURCE_JOB_CONVERSATION_ID': 'external-tests',
            'FAKE_ROLLOUT': str(self.rollout),
            'FAKE_EXEC_CAPTURE': str(self.root / 'exec.json'),
            'FAKE_OC_CAPTURE': str(self.root / 'oc.json'),
            'FAKE_THREAD': SESSION,
            'PYTHONDONTWRITEBYTECODE': '1',
            'PATH': str(self.bin_dir) + os.pathsep + os.environ.get('PATH', ''),
        })

    def outsource(self, *args, stdin=None, extra_env=None):
        env = dict(self.env, **(extra_env or {}))
        return subprocess.run(
            [sys.executable, str(JOB_PATH)] + list(args), input=stdin, env=env,
            cwd=str(self.root), capture_output=True, text=True, timeout=60,
        )


class SessionLookupTests(Fixture):
    def test_codex_rollout_cwd_and_turn_state(self):
        env = {'HOME': str(self.home)}
        path = sessions.codex_rollout(SESSION, env)
        self.assertEqual(path, str(self.rollout))
        self.assertEqual(sessions.codex_session_cwd(path), str(self.workspace))
        self.assertFalse(sessions.codex_turn_in_progress(path))
        with open(path, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps({'type': 'event_msg',
                                     'payload': {'type': 'task_started', 'turn_id': 't1'}}) + '\n')
        self.assertTrue(sessions.codex_turn_in_progress(path))
        with self.assertRaisesRegex(ValueError, 'turn in progress'):
            sessions.check_resumable('codex', SESSION, env)
        self.assertIsNone(sessions.codex_rollout('../x', env))
        with self.assertRaisesRegex(ValueError, 'no Codex rollout'):
            sessions.check_resumable('codex', 'missing', env)

    def test_codex_activity_reports_the_last_turn_event_and_mtime(self):
        idle = sessions.codex_activity(str(self.rollout))
        self.assertEqual((idle['state'], idle['event']), ('idle', 'task_complete'))
        self.assertEqual(idle['mtime'], self.rollout.stat().st_mtime)
        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(
                {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 't1'}},
            ))
        busy = sessions.codex_activity(str(self.rollout))
        self.assertEqual((busy['state'], busy['event']), ('busy', 'task_started'))

    def test_claude_transcript_cwd_and_live_process(self):
        claude_home = self.home / '.claude'
        project = claude_home / 'projects' / '-work'
        project.mkdir(parents=True)
        (project / 'abc.jsonl').write_text(
            json.dumps({'type': 'user', 'cwd': str(self.workspace)}) + '\n', encoding='utf-8')
        env = {'HOME': str(self.home)}
        self.assertEqual(sessions.external_session_cwd('claude', 'abc', env), str(self.workspace))
        sessions.check_resumable('claude', 'abc', env)
        registry = claude_home / 'sessions'
        registry.mkdir()
        (registry / '1.json').write_text(
            json.dumps({'pid': os.getpid(), 'sessionId': 'abc'}), encoding='utf-8')
        self.assertEqual(sessions.claude_live_pid('abc', env), os.getpid())
        with self.assertRaisesRegex(ValueError, 'running Claude Code process'):
            sessions.check_resumable('claude', 'abc', env)


class WatcherTests(Fixture):
    def append(self, *records):
        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(*records))

    def test_waits_for_the_turn_that_consumed_the_message(self):
        watcher = _CodexTurnWatcher(str(self.rollout), self.rollout.stat().st_size, 'ping\n')
        self.assertIsNone(watcher.poll())
        self.append(
            {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'x'}},
            {'type': 'event_msg', 'payload': {'type': 'task_complete', 'turn_id': 'x',
                                              'last_agent_message': 'other'}},
            {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'y'}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                  'content': [{'type': 'input_text', 'text': 'ping'}]}},
        )
        self.assertIsNone(watcher.poll())
        self.assertEqual(watcher.our_turn, 'y')
        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write('{"type": "event_msg", "payload": {"type": "task_com')
        self.assertIsNone(watcher.poll())
        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write('plete", "turn_id": "y", "last_agent_message": "pong"}}\n')
        self.assertEqual(watcher.poll(), ('done', 'pong'))


class StopLineTests(unittest.TestCase):
    def test_stop_line_reports_the_observed_phase(self):
        self.assertEqual(
            stop_line({'phase': 'submitting'}),
            'Queue acceptance unconfirmed. Check the session before sending the message again.',
        )
        self.assertEqual(
            stop_line({'phase': 'queued'}),
            'Queue accepted the message; pickup unconfirmed when the job manager stopped waiting. '
            'It can still run at the session\'s next turn, and the job manager cannot withdraw it. '
            'Check the session before sending it again.',
        )
        self.assertEqual(
            stop_line({'phase': 'taken', 'turn_id': 'ours'}),
            'The session took the message in turn ours. That turn may continue after the job manager '
            'stops waiting.',
        )
        self.assertEqual(
            stop_line({'phase': 'taken', 'turn_id': None}),
            'The session took the message in a turn with an unavailable id. That turn may '
            'continue after the job manager stops waiting.',
        )


class AdapterTests(Fixture):
    def test_send_invocation_and_classification(self):
        job = {
            'backend': 'codex', 'backend_session_id': SESSION, 'cwd': str(self.workspace),
            'options': {'mode': 'send', 'reply_timeout': 30.0},
        }
        response = self.root / 'response.txt'
        events = self.root / 'events.jsonl'
        artifacts = {
            'task': str(self.root / 'task.txt'), 'response': str(response),
            'events': str(events),
        }
        adapter = get_adapter('codex')
        invocation = adapter.prepare(job, artifacts)
        self.assertEqual(invocation.argv[2:4], ['_send', '--backend'])
        self.assertIn('--timeout', invocation.argv)
        self.assertEqual(invocation.argv[invocation.argv.index('--events') + 1], str(events))
        self.assertEqual(adapter.observe_session(artifacts), SESSION)
        self.assertFalse(adapter.has_conflicting_session_identity(artifacts))
        failed = adapter.classify(ExitInfo(exit_code=0), artifacts)
        self.assertEqual((failed.state, failed.reason), ('failed', 'empty_reply'))
        response.write_text('pong\n', encoding='utf-8')
        done = adapter.classify(ExitInfo(exit_code=0), artifacts)
        self.assertEqual((done.state, done.session_id), ('done', SESSION))
        timed_out = adapter.classify(ExitInfo(exit_code=5), artifacts)
        self.assertEqual(timed_out.reason, 'reply_timeout')
        self.assertEqual(
            send_invocation(job, {'task': 't', 'response': 'r', 'events': str(events)}).cwd,
            str(self.workspace),
        )

    def test_send_validation_per_backend(self):
        with self.assertRaisesRegex(ValueError, 'requires --attach'):
            get_adapter('opencode').validate({'mode': 'send'})
        with self.assertRaisesRegex(ValueError, 'no command for messaging'):
            get_adapter('claude').validate({'mode': 'send'})
        options = get_adapter('claude').validate({'external_session': True})
        self.assertNotIn('assigned_session_id', options)
        opencode_job = {'mode': 'send', 'attach': 'http://127.0.0.1:4096'}
        self.assertTrue(get_adapter('opencode').validate(opencode_job))
        self.assertIsNone(get_adapter('opencode').idle_timeout({'options': opencode_job}))

    def test_message_state_distinguishes_new_empty_and_legacy_artifacts(self):
        events = self.root / 'events.jsonl'
        events.write_text('', encoding='utf-8')
        new_job = {
            'backend': 'codex', 'backend_session_id': SESSION, 'state': 'running',
            'events_path': str(events),
            'options': {'mode': 'send', 'message_events': True},
        }
        self.assertEqual(cli._decorate_job(new_job)['send_message']['phase'], 'submitting')
        stopped_job = dict(new_job, state='cancelled')
        missing = str(self.root / 'missing-events.jsonl')
        for job in (
            dict(stopped_job, options={'mode': 'send'}),
            dict(stopped_job, prune_state='pruned'),
            dict(stopped_job, events_path=missing),
        ):
            with self.subTest(job=job):
                decorated = cli._decorate_job(job)
                self.assertEqual(decorated['send_message']['phase'], 'unavailable')
                self.assertNotIn('session_activity', decorated)
                self.assertEqual(
                    stop_line(decorated['send_message']),
                    'Queue acceptance unconfirmed. Check the session before sending the message again.',
                )


class CommandTests(Fixture):
    def send_failure_diagnostics(self, result):
        details = ['send stderr:\n' + result.stderr]
        match = re.search(r'launched inline:\s+([A-Za-z0-9_-]+)', result.stderr)
        if not match:
            return '\n'.join(details + ['job ID not found in send stderr'])
        job_id = match.group(1)
        details.append('job ID: ' + job_id)
        status_data = None
        try:
            status = self.outsource('status', '--json', job_id)
            details.append('status --json (exit {}):\n{}\n{}'.format(
                status.returncode, status.stdout, status.stderr,
            ))
            status_data = json.loads(status.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            details.append('status collection failed: {!r}'.format(exc))
        if not isinstance(status_data, dict) or 'attempts' not in status_data:
            try:
                details.append('attempts: ' + json.dumps(store.Store(str(self.state)).attempts(job_id)))
            except Exception as exc:
                details.append('attempt collection failed: {!r}'.format(exc))
        for name in ('supervisor.log', 'events.jsonl'):
            path = self.state / 'jobs' / job_id / name
            try:
                if path.exists():
                    with path.open(encoding='utf-8', errors='replace') as stream:
                        content = stream.read(4097)
                    details.append('{}:\n{}{}'.format(
                        name, content[:4096], '\n[truncated]' if len(content) > 4096 else '',
                    ))
            except OSError as exc:
                details.append('{} collection failed: {!r}'.format(name, exc))
        return '\n'.join(details)

    def test_codex_send_waits_for_the_queued_turn_reply(self):
        completed = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--wait', '--stdin',
            stdin='ping from outsource\n', extra_env={'FAKE_QUEUE_MODE': 'interleave'},
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('reply to: ping from outsource', completed.stdout)
        self.assertNotIn('not ours', completed.stdout)
        self.assertIn('[outsource] session:', completed.stderr)
        self.assertNotIn('[outsource] pickup check:', completed.stderr)
        jobs = json.loads(self.outsource('list', '--all', '--json').stdout)
        with open(jobs[0]['events_path'], 'r', encoding='utf-8') as stream:
            events = [json.loads(line) for line in stream if line.strip()]
        self.assertEqual([event['type'] for event in events], ['send.queued', 'send.taken'])
        self.assertEqual(events[1]['turn_id'], 'ours')
        self.assertEqual(message_state(jobs[0]['events_path'])['phase'], 'taken')
        terminal_status = self.outsource('status', jobs[0]['id']).stdout
        self.assertIn('Message:               taken by turn ours at ', terminal_status)
        self.assertNotIn('Session:               ', terminal_status)

    def test_follow_up_waits_for_original_queue_acceptance_and_reuses_its_claim(self):
        calls = self.root / 'queue-calls.jsonl'
        gate_started = self.root / 'queue-gate-started'
        gate_release = self.root / 'queue-gate-release'
        queue_env = {
            'FAKE_QUEUE_MODE': 'hold',
            'FAKE_QUEUE_CALLS': str(calls),
        }
        original = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background',
            'original question',
            extra_env=dict(
                queue_env, FAKE_QUEUE_DELAY='10',
                FAKE_QUEUE_DELAY_STARTED=str(gate_started),
                FAKE_QUEUE_DELAY_RELEASE=str(gate_release),
            ),
        )
        self.assertEqual(original.returncode, 0, original.stderr)
        job_id = original.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', job_id)
        self.addCleanup(gate_release.touch, exist_ok=True)

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not gate_started.exists():
            time.sleep(0.01)
        self.assertTrue(gate_started.exists(), 'the original queue call did not reach its hold')

        early = self.outsource('send', '--follow-up', job_id, 'correction', extra_env=queue_env)
        self.assertEqual(early.returncode, 2, early.stdout + early.stderr)
        self.assertIn('original message', early.stderr)
        self.assertIn('queue acceptance is unconfirmed', early.stderr)
        self.assertIn('retry in a few seconds', early.stderr)
        self.assertEqual(len(calls.read_text(encoding='utf-8').splitlines()), 1)

        gate_release.touch()
        deadline = time.monotonic() + 5
        phase = None
        while time.monotonic() < deadline:
            status = json.loads(self.outsource('status', job_id, '--json').stdout)
            phase = status.get('send_message', {}).get('phase')
            if phase == 'queued':
                break
            time.sleep(0.02)
        self.assertEqual(phase, 'queued')

        for flags in (
            ('--attach', 'http://127.0.0.1:4096'),
            ('--model', 'model'),
            ('--effort', 'high'),
            ('--write',),
            ('--reply-timeout', '5'),
            ('--wait',),
            ('--background',),
            ('--backend', 'opencode'),
        ):
            with self.subTest(flags=flags):
                refused = self.outsource(
                    'send', '--follow-up', job_id, *flags, 'correction',
                    extra_env=queue_env,
                )
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertEqual(len(calls.read_text(encoding='utf-8').splitlines()), 1)

        ordinary = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, 'duplicate question',
            extra_env=queue_env,
        )
        self.assertEqual(ordinary.returncode, 2, ordinary.stdout + ordinary.stderr)
        self.assertIn(job_id, ordinary.stderr)
        self.assertIn('mode=send', ordinary.stderr)
        self.assertIn('state=running', ordinary.stderr)
        self.assertIn('Message: queued', ordinary.stderr)
        self.assertIn('send --follow-up {}'.format(job_id), ordinary.stderr)
        self.assertIn(cli._collection_command(self.state, job_id, 'status'), ordinary.stderr)
        self.assertIn(cli._collection_command(self.state, job_id, 'cancel'), ordinary.stderr)

        follow_up = self.outsource(
            'send', '--follow-up', job_id, 'correction', extra_env=queue_env,
        )
        self.assertEqual(follow_up.returncode, 0, follow_up.stderr)
        self.assertIn('Queued message', follow_up.stdout)
        job_list = json.loads(self.outsource('list', '--all', '--json').stdout)
        self.assertEqual(len(job_list), 1)
        queue_calls = [
            json.loads(line) for line in calls.read_text(encoding='utf-8').splitlines()
        ]
        self.assertEqual(
            [(call['thread'], call['message']) for call in queue_calls],
            [(SESSION, 'original question'), (SESSION, 'correction')],
        )

        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(
                {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'original'}},
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                      'content': [{'type': 'input_text',
                                                                   'text': 'original question'}]}},
                {'type': 'event_msg', 'payload': {'type': 'task_complete', 'turn_id': 'original',
                                                  'last_agent_message': 'original reply'}},
            ))
        completed = self.outsource('wait', job_id, '--timeout', '5')
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        reply = self.outsource('result', job_id)
        self.assertEqual(reply.returncode, 0, reply.stderr)
        self.assertIn('original reply', reply.stdout)

        terminal = self.outsource(
            'send', '--follow-up', job_id, 'late correction', extra_env=queue_env,
        )
        self.assertEqual(terminal.returncode, 2, terminal.stdout + terminal.stderr)
        self.assertIn('plain send', terminal.stderr)
        self.assertEqual(len(calls.read_text(encoding='utf-8').splitlines()), 2)

    def test_delayed_follow_up_enters_the_queue_before_a_replacement_send(self):
        accepted = self.root / 'queue-accepted.jsonl'
        gate_started = self.root / 'correction-entered'
        gate_release = self.root / 'correction-release'
        queue_env = {
            'FAKE_QUEUE_MODE': 'hold',
            'FAKE_QUEUE_ACCEPTED': str(accepted),
        }
        send_args = ('send', '--backend', 'codex', '--session', SESSION, '--background')
        original = self.outsource(*send_args, 'original', extra_env=queue_env)
        self.assertEqual(original.returncode, 0, original.stderr)
        job_id = original.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', job_id)
        deadline = time.monotonic() + 5
        phase = None
        while time.monotonic() < deadline:
            status = json.loads(self.outsource('status', job_id, '--json').stdout)
            phase = status['send_message']['phase']
            if phase == 'queued':
                break
            time.sleep(0.02)
        self.assertEqual(phase, 'queued')

        correction_env = dict(
            self.env, **queue_env, FAKE_QUEUE_DELAY='20',
            FAKE_QUEUE_DELAY_STARTED=str(gate_started), FAKE_QUEUE_DELAY_RELEASE=str(gate_release),
        )
        popen_args = {
            'cwd': str(self.root), 'stdout': subprocess.PIPE, 'stderr': subprocess.PIPE, 'text': True,
        }
        with subprocess.Popen(
            [sys.executable, str(JOB_PATH), 'send', '--follow-up', job_id, 'correction'],
            env=correction_env, **popen_args,
        ) as correction:
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and not gate_started.exists():
                    time.sleep(0.01)
                self.assertTrue(gate_started.exists(), 'the correction did not reach its hold')
                cancelled = self.outsource('cancel', job_id)
                self.assertEqual(cancelled.returncode, 3, cancelled.stdout + cancelled.stderr)
                self.assertEqual(accepted.read_text(encoding='utf-8'), json.dumps('original') + '\n')

                with subprocess.Popen(
                    [sys.executable, str(JOB_PATH), *send_args, 'replacement'],
                    env=dict(self.env, **queue_env), **popen_args,
                ) as replacement:
                    try:
                        replacement.wait(timeout=0.6)
                    except subprocess.TimeoutExpired:
                        replacement_waited = True
                    else:
                        replacement_waited = False
                    finally:
                        gate_release.touch(exist_ok=True)
                    replacement_out, replacement_err = replacement.communicate(timeout=5)
                    self.assertEqual(replacement.returncode, 0, replacement_err)
                    self.addCleanup(self.outsource, 'cancel', replacement_out.strip().splitlines()[-1])
            finally:
                gate_release.touch(exist_ok=True)
            correction_out, correction_err = correction.communicate(timeout=5)
            self.assertEqual(correction.returncode, 0, correction_out + correction_err)

        deadline = time.monotonic() + 5
        messages = []
        while time.monotonic() < deadline:
            messages = [json.loads(line) for line in accepted.read_text(encoding='utf-8').splitlines()]
            if len(messages) >= 3:
                break
            time.sleep(0.02)
        self.assertEqual(messages, ['original', 'correction', 'replacement'])
        self.assertTrue(replacement_waited, 'the replacement launched while the correction was held')

    def test_follow_up_retries_while_a_new_codex_send_starts(self):
        harness = ROOT / 'tests/lifecycle_harness.py'
        launch = lifecycle.launch
        for point, state in (('after_supervisor_registration', 'launching'),
                             ('before_barrier_release', 'running')):
            with self.subTest(state=state):
                ready = self.root / (state + '-ready')
                release = self.root / (state + '-release')

                def launch_held(root, job, task):
                    return launch(root, job, task, supervisor_command_builder=lambda job_id: [
                        sys.executable, str(harness), 'supervisor', job_id,
                        '--fault', point, '--fault-ready', str(ready), '--fault-release', str(release),
                    ])

                output = io.StringIO()
                with mock.patch.dict(os.environ, dict(self.env, FAKE_QUEUE_MODE='hold'), clear=True), \
                        mock.patch.object(lifecycle, 'launch', side_effect=launch_held), \
                        contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(cli.cmd_send([
                        '--backend', 'codex', '--session', SESSION, '--background', 'original',
                    ]), 0)
                job_id = output.getvalue().strip().splitlines()[-1]
                try:
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline and not ready.exists():
                        time.sleep(0.01)
                    self.assertTrue(ready.exists(), 'the supervisor did not reach ' + point)
                    job = store.Store(self.state).get_job(job_id)
                    self.assertEqual(job['state'], state)
                    self.assertFalse(pathlib.Path(job['events_path']).exists())
                    follow_up = self.outsource('send', '--follow-up', job_id, 'correction')
                    self.assertEqual(follow_up.returncode, 2, follow_up.stdout + follow_up.stderr)
                    self.assertIn('retry in a few seconds', follow_up.stderr)
                    self.assertNotIn('plain send', follow_up.stderr)
                finally:
                    release.touch(exist_ok=True)
                    self.outsource('cancel', job_id)

    def test_running_legacy_send_reports_unavailable_and_refuses_follow_up(self):
        calls = self.root / 'queue-calls.jsonl'
        queue_env = {'FAKE_QUEUE_MODE': 'hold', 'FAKE_QUEUE_CALLS': str(calls)}
        launched = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background',
            'original question', extra_env=queue_env,
        )
        self.assertEqual(launched.returncode, 0, launched.stderr)
        job_id = launched.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', job_id)
        deadline = time.monotonic() + 5
        status = {}
        while time.monotonic() < deadline:
            status = json.loads(self.outsource('status', job_id, '--json').stdout)
            if status['send_message']['phase'] == 'queued':
                break
            time.sleep(0.02)
        self.assertEqual(status.get('send_message', {}).get('phase'), 'queued')

        db = store.Store(self.state)
        options = status['options']
        del options['message_events']
        with db.transaction() as conn:
            db.update_job(conn, job_id, options=options)
        pathlib.Path(status['events_path']).write_text('', encoding='utf-8')

        status = self.outsource('status', job_id)
        self.assertIn('Message:               unavailable', status.stdout)
        ordinary = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, 'duplicate question',
            extra_env=queue_env,
        )
        self.assertEqual(ordinary.returncode, 2, ordinary.stdout + ordinary.stderr)
        self.assertIn('Message: unavailable', ordinary.stderr)
        self.assertNotIn('--follow-up', ordinary.stderr)

        follow_up = self.outsource('send', '--follow-up', job_id, 'correction', extra_env=queue_env)
        self.assertEqual(follow_up.returncode, 2, follow_up.stdout + follow_up.stderr)
        self.assertIn('message events are unavailable', follow_up.stderr)
        self.assertNotIn('retry', follow_up.stderr)
        for operation in ('status', 'cancel'):
            command = cli._collection_command(self.state, job_id, operation)
            self.assertIn(command, ordinary.stderr)
            self.assertIn(command, follow_up.stderr)
        self.assertEqual(len(calls.read_text(encoding='utf-8').splitlines()), 1)

    def test_follow_up_queue_failure_returns_delivery_error(self):
        launched = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background',
            'original question',
            extra_env={'FAKE_QUEUE_MODE': 'hold'},
        )
        self.assertEqual(launched.returncode, 0, launched.stderr)
        job_id = launched.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', job_id)
        deadline = time.monotonic() + 5
        phase = None
        while time.monotonic() < deadline:
            status = json.loads(self.outsource('status', job_id, '--json').stdout)
            phase = status.get('send_message', {}).get('phase')
            if phase == 'queued':
                break
            time.sleep(0.02)
        self.assertEqual(phase, 'queued')

        failed = self.outsource(
            'send', '--follow-up', job_id, '--backend', 'codex', 'correction',
            extra_env={'FAKE_QUEUE_MODE': 'fail'},
        )
        self.assertEqual(failed.returncode, 3, failed.stdout + failed.stderr)
        self.assertIn('queue refused', failed.stderr)
        self.assertEqual(len(json.loads(self.outsource('list', '--all', '--json').stdout)), 1)

        timeout_env = dict(
            self.env, FAKE_QUEUE_DELAY='5',
            FAKE_QUEUE_DELAY_RELEASE=str(self.root / 'unreleased-correction'),
        )
        errors = io.StringIO()
        with mock.patch.dict(os.environ, timeout_env, clear=True), \
                mock.patch.object(lifecycle, 'CODEX_QUEUE_TIMEOUT', 0.2), \
                contextlib.redirect_stderr(errors):
            self.assertEqual(cli.cmd_send(['--follow-up', job_id, 'timed out correction']), 3)
        self.assertIn('codex queue timed out', errors.getvalue())
        self.assertIn(
            'Queue acceptance unconfirmed. Check the session before sending the message again.',
            errors.getvalue(),
        )
        self.assertEqual(
            lifecycle._lock_state(lifecycle._preparation_lock(self.state)), lifecycle.LOCK_FREE,
        )

    def test_terminal_queued_codex_status_uses_past_tense(self):
        launched = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background', 'ping queued',
            extra_env={'FAKE_QUEUE_MODE': 'hold'},
        )
        self.assertEqual(launched.returncode, 0, launched.stderr)
        job_id = launched.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', job_id)
        deadline = time.monotonic() + 5
        status = None
        while time.monotonic() < deadline:
            result = self.outsource('status', job_id, '--json')
            status = json.loads(result.stdout)
            if status.get('send_message', {}).get('phase') == 'queued':
                break
            time.sleep(0.05)
        self.assertEqual(status['send_message']['phase'], 'queued')
        cancelled = self.outsource('cancel', job_id)
        self.assertEqual(cancelled.returncode, 3, cancelled.stdout + cancelled.stderr)
        self.assertIn(
            'Queue accepted the message; pickup unconfirmed when the job manager stopped waiting.',
            cancelled.stdout,
        )
        detail = self.outsource('status', job_id)
        self.assertIn('Message:               queue accepted at ', detail.stdout)
        self.assertIn('pickup unconfirmed when the job manager stopped waiting', detail.stdout)
        self.assertNotIn('Session:               ', detail.stdout)
        final = json.loads(self.outsource('status', job_id, '--json').stdout)
        self.assertEqual(final['state'], 'cancelled')
        self.assertNotIn('session_activity', final)

        taken_launch = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background', 'ping taken',
            extra_env={'FAKE_QUEUE_MODE': 'hold'},
        )
        self.assertEqual(taken_launch.returncode, 0, taken_launch.stderr)
        taken_job_id = taken_launch.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', taken_job_id)
        deadline = time.monotonic() + 5
        phase = None
        while time.monotonic() < deadline:
            current = json.loads(self.outsource('status', taken_job_id, '--json').stdout)
            phase = current.get('send_message', {}).get('phase')
            if phase == 'queued':
                break
            time.sleep(0.05)
        self.assertEqual(phase, 'queued')
        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(
                {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'held'}},
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                      'content': [{'type': 'input_text', 'text': 'ping taken'}]}},
            ))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = json.loads(self.outsource('status', taken_job_id, '--json').stdout)
            if current['send_message']['phase'] == 'taken':
                break
            time.sleep(0.05)
        self.assertEqual(current['send_message']['turn_id'], 'held')
        cancelled_taken = self.outsource('cancel', taken_job_id)
        self.assertEqual(
            cancelled_taken.returncode, 3,
            cancelled_taken.stdout + cancelled_taken.stderr,
        )
        self.assertIn(
            'The session took the message in turn held. That turn may continue after the job manager '
            'stops waiting.',
            cancelled_taken.stdout,
        )

    def test_codex_reply_timeout_result_reports_queued_or_taken(self):
        queued_launch = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background',
            '--reply-timeout', '2', 'ping timeout queued',
            extra_env={'FAKE_QUEUE_MODE': 'hold'},
        )
        self.assertEqual(queued_launch.returncode, 0, queued_launch.stderr)
        queued_job_id = queued_launch.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', queued_job_id)
        queued_wait = self.outsource('wait', queued_job_id, '--timeout', '5')
        self.assertEqual(queued_wait.returncode, 2, queued_wait.stdout + queued_wait.stderr)
        queued_result = self.outsource('result', queued_job_id)
        self.assertEqual(queued_result.returncode, 0, queued_result.stderr)
        self.assertIn(
            'Queue accepted the message; pickup unconfirmed when the job manager stopped waiting.',
            queued_result.stdout,
        )

        taken_launch = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background',
            '--reply-timeout', '2', 'ping timeout taken',
            extra_env={'FAKE_QUEUE_MODE': 'hold'},
        )
        self.assertEqual(taken_launch.returncode, 0, taken_launch.stderr)
        taken_job_id = taken_launch.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', taken_job_id)
        deadline = time.monotonic() + 5
        phase = None
        while time.monotonic() < deadline:
            current = json.loads(self.outsource('status', taken_job_id, '--json').stdout)
            phase = current.get('send_message', {}).get('phase')
            if phase == 'queued':
                break
            time.sleep(0.05)
        self.assertEqual(phase, 'queued')
        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(
                {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'held'}},
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                      'content': [{'type': 'input_text', 'text': 'ping timeout taken'}]}},
            ))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = json.loads(self.outsource('status', taken_job_id, '--json').stdout)
            if current['send_message']['phase'] == 'taken':
                break
            time.sleep(0.05)
        self.assertEqual(current['send_message']['turn_id'], 'held')
        taken_wait = self.outsource('wait', taken_job_id, '--timeout', '5')
        self.assertEqual(taken_wait.returncode, 2, taken_wait.stdout + taken_wait.stderr)
        taken_result = self.outsource('result', taken_job_id)
        self.assertEqual(taken_result.returncode, 0, taken_result.stderr)
        self.assertIn(
            'The session took the message in turn held. That turn may continue after the job manager '
            'stops waiting.',
            taken_result.stdout,
        )

    def test_held_codex_send_shows_pickup_phase_and_handoff_commands(self):
        launched = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--background', 'ping held',
            extra_env={'FAKE_QUEUE_MODE': 'hold'},
        )
        self.assertEqual(launched.returncode, 0, launched.stderr)
        job_id = launched.stdout.strip().splitlines()[-1]
        self.addCleanup(self.outsource, 'cancel', job_id)

        lines = launched.stderr.splitlines()
        status_command = next(line.split(': ', 1)[1] for line in lines
                              if line.startswith('[outsource] status: '))
        pickup_command = next(line.split(': ', 1)[1] for line in lines
                              if line.startswith('[outsource] pickup check: '))
        self.assertIn('idle after task_complete', launched.stderr)
        self.assertIn('report the observed Message phase', launched.stderr)
        self.assertIn('Report pickup only when the message is taken', launched.stderr)
        self.assertIn('--state-dir {}'.format(self.state), status_command)
        self.assertIn(' status {}'.format(job_id), status_command)
        self.assertIn('--timeout 60', pickup_command)
        self.assertNotIn('--claude-waiter', pickup_command)

        deadline = time.monotonic() + 5
        status = None
        while time.monotonic() < deadline:
            result = self.outsource('status', job_id, '--json')
            self.assertEqual(result.returncode, 0, result.stderr)
            status = json.loads(result.stdout)
            if status.get('send_message', {}).get('phase') == 'queued':
                break
            time.sleep(0.05)
        self.assertEqual(status['send_message']['phase'], 'queued')
        self.assertEqual(status['session_activity']['state'], 'idle')
        self.assertIn('Message:               queued ', self.outsource('status', job_id).stdout)
        self.assertIn('running (queued ', self.outsource('list', '--all').stdout)

        status_command_result = subprocess.run(
            shlex.split(status_command), env=self.env, cwd=str(self.root),
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(status_command_result.returncode, 0, status_command_result.stderr)
        self.assertIn('Message:               queued ', status_command_result.stdout)
        short_pickup = pickup_command.replace('--timeout 60', '--timeout 0.1')
        pickup_result = subprocess.run(
            shlex.split(short_pickup), env=self.env, cwd=str(self.root),
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(pickup_result.returncode, 5, pickup_result.stdout + pickup_result.stderr)

        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(
                {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'unrelated'}},
                {'type': 'event_msg', 'payload': {'type': 'task_complete', 'turn_id': 'unrelated'}},
            ))
        after_unrelated = self.outsource('status', job_id, '--json')
        self.assertEqual(json.loads(after_unrelated.stdout)['send_message']['phase'], 'queued')

        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(
                {'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'held'}},
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                      'content': [{'type': 'input_text', 'text': 'ping held'}]}},
            ))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = json.loads(self.outsource('status', job_id, '--json').stdout)
            if current['send_message']['phase'] == 'taken':
                break
            time.sleep(0.05)
        self.assertEqual(current['send_message']['turn_id'], 'held')
        self.assertEqual(current['session_activity']['state'], 'busy')
        taken_text = self.outsource('status', job_id).stdout
        self.assertIn('Message:               taken by turn held', taken_text)
        self.assertIn('Session:               turn in progress', taken_text)
        self.assertIn('running (taken)', self.outsource('list', '--all').stdout)

        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(_rollout_lines(
                {'type': 'event_msg', 'payload': {'type': 'task_complete', 'turn_id': 'held',
                                                  'last_agent_message': 'held reply'}},
            ))
        completed = self.outsource('wait', job_id, '--timeout', '5')
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        final = json.loads(self.outsource('status', job_id, '--json').stdout)
        self.assertEqual(final['state'], 'done')
        self.assertIn('Message:               taken by turn held', self.outsource('status', job_id).stdout)

    def test_codex_send_reports_queue_failure_and_aborted_turn(self):
        refused = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--wait', 'ping',
            extra_env={'FAKE_QUEUE_MODE': 'fail'},
        )
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn('delivery_failed', refused.stderr)
        aborted = self.outsource(
            'send', '--backend', 'codex', '--session', SESSION, '--wait', 'ping',
            extra_env={'FAKE_QUEUE_MODE': 'abort'},
        )
        try:
            self.assertNotEqual(aborted.returncode, 0)
            self.assertIn('turn_aborted', aborted.stderr)
        except AssertionError as exc:
            raise AssertionError('{}\n{}'.format(exc, self.send_failure_diagnostics(aborted))) from exc

    def test_send_rejects_unknown_session_and_inapplicable_flags(self):
        missing = self.outsource('send', '--backend', 'codex', '--session', 'nope', 'ping')
        self.assertIn('no Codex rollout', missing.stderr)
        write = self.outsource('send', '--backend', 'codex', '--session', SESSION, '--write', 'ping')
        self.assertIn('do not apply', write.stderr)
        claude = self.outsource('send', '--backend', 'claude', '--session', SESSION, 'ping')
        self.assertIn('no command for messaging', claude.stderr)

    def test_opencode_send_attaches_to_running_server(self):
        completed = self.outsource(
            'send', '--backend', 'opencode', '--session', 'ses_1',
            '--attach', 'http://127.0.0.1:4096', '--model', 'opencode/m', '--effort', 'high',
            '--wait', 'ping',
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('reply from opencode', completed.stdout)
        self.assertNotIn('\x1b', completed.stdout)
        captured = json.loads((self.root / 'oc.json').read_text(encoding='utf-8'))
        argv = captured['argv']
        self.assertEqual(argv[:5], ['run', '--server', 'http://127.0.0.1:4096', '--session', 'ses_1'])
        self.assertIn('plan', argv)
        self.assertEqual(argv[argv.index('-m') + 1], 'opencode/m#high')
        self.assertNotIn('--dir', argv)
        self.assertNotIn('--variant', argv)

    def test_opencode_send_uses_legacy_flags_when_the_cli_lists_them(self):
        completed = self.outsource(
            'send', '--backend', 'opencode', '--session', 'ses_1',
            '--attach', 'http://127.0.0.1:4096', '--model', 'opencode/m', '--effort', 'high',
            '--wait', 'ping', extra_env={'FAKE_OC_LEGACY': '1'},
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        argv = json.loads((self.root / 'oc.json').read_text(encoding='utf-8'))['argv']
        self.assertEqual(argv[:5], ['run', '--attach', 'http://127.0.0.1:4096', '--session', 'ses_1'])
        self.assertEqual(argv[argv.index('-m') + 1], 'opencode/m')
        self.assertEqual(argv[argv.index('--variant') + 1], 'high')

    def test_opencode_send_refuses_a_session_the_server_does_not_have(self):
        completed = self.outsource(
            'send', '--backend', 'opencode', '--session', 'ses_missing',
            '--attach', 'http://127.0.0.1:4096', '--wait', 'ping',
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn('session not found', completed.stderr)
        self.assertFalse((self.root / 'oc.json').exists())

    def test_resume_session_runs_headless_codex_turn_in_recorded_workspace(self):
        completed = self.outsource(
            'resume', '--session', SESSION, '--backend', 'codex', '--wait', 'continue please',
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('resumed ok', completed.stdout)
        self.assertIn(
            '[outsource] Codex sandbox: read-only; approval_policy: never', completed.stderr,
        )
        argv = json.loads((self.root / 'exec.json').read_text(encoding='utf-8'))
        self.assertEqual(argv[:2], ['exec', 'resume'])
        self.assertIn(SESSION, argv)
        self.assertIn('sandbox_mode="read-only"', argv)
        listing = json.loads(self.outsource('list', '--all', '--json').stdout)
        jobs = listing if isinstance(listing, list) else listing.get('jobs', [])
        self.assertEqual(jobs[0].get('cwd'), str(self.workspace))

    def test_resume_session_service_tier_is_saved_and_forwarded(self):
        completed = self.outsource(
            'resume', '--session', SESSION, '--backend', 'codex',
            '--service-tier', 'default', '--wait', 'continue please',
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('requested Codex service tier: default', completed.stderr)
        argv = json.loads((self.root / 'exec.json').read_text(encoding='utf-8'))
        index = argv.index('service_tier="default"')
        self.assertEqual(argv[index - 1], '-c')
        self.assertEqual(argv[-2:], [SESSION, '-'])
        jobs = json.loads(self.outsource('list', '--all', '--json').stdout)
        self.assertEqual(jobs[0]['options']['service_tier'], 'default')

    def test_resume_session_network_needs_write_and_is_forwarded(self):
        refused = self.outsource(
            'resume', '--session', SESSION, '--backend', 'codex',
            '--network', 'continue please',
        )
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn('requires --write', refused.stderr)
        self.assertFalse((self.root / 'exec.json').exists())
        completed = self.outsource(
            'resume', '--session', SESSION, '--backend', 'codex',
            '--write', '--network', '--wait', 'continue please',
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('Codex sandbox network access: enabled', completed.stderr)
        self.assertIn(
            '[outsource] Codex sandbox: workspace-write; approval_policy: never',
            completed.stderr,
        )
        argv = json.loads((self.root / 'exec.json').read_text(encoding='utf-8'))
        index = argv.index('sandbox_workspace_write.network_access=true')
        self.assertEqual(argv[index - 1], '-c')
        self.assertEqual(argv[-2:], [SESSION, '-'])

    def test_resume_session_rejects_service_tier_for_non_codex_backends(self):
        for backend in ('opencode', 'claude'):
            with self.subTest(backend=backend):
                result = self.outsource(
                    'resume', '--session', SESSION, '--backend', backend,
                    '--service-tier', 'default', 'continue please',
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('only with --backend codex', result.stderr)
        self.assertFalse((self.root / 'exec.json').exists())

    def test_send_does_not_accept_a_service_tier_override(self):
        result = self.outsource(
            'send', '--session', SESSION, '--backend', 'codex',
            '--service-tier', 'default', 'ping',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unrecognized arguments', result.stderr)

    def test_resume_session_refuses_turn_in_progress(self):
        with open(self.rollout, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps({'type': 'event_msg',
                                     'payload': {'type': 'task_started', 'turn_id': 't9'}}) + '\n')
        busy = self.outsource('resume', '--session', SESSION, '--backend', 'codex', 'go')
        self.assertIn('turn in progress', busy.stderr)

    def test_resume_of_send_job_is_refused(self):
        sent = self.outsource('send', '--backend', 'codex', '--session', SESSION, '--wait', 'ping')
        self.assertEqual(sent.returncode, 0, sent.stderr)
        listing = json.loads(self.outsource('list', '--all', '--json').stdout)
        jobs = listing if isinstance(listing, list) else listing.get('jobs', [])
        refused = self.outsource('resume', jobs[0]['id'], 'again')
        self.assertIn('use send again', refused.stderr)


if __name__ == '__main__':
    unittest.main()
