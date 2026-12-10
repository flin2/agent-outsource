# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise host identity, shared storage, routing, and exact-session continuation."""

import importlib.util
import json
import os
import pathlib
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest import mock

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'plugins/outsource/scripts'
JOB_PATH = SCRIPTS / 'outsource-job.py'
sys.path.insert(0, str(SCRIPTS))


def load_helper(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


JOB = load_helper('outsource-job')
SESSION = load_helper('oc-session')
from outsource import cli, lifecycle, store

# Per-test Claude stub: records the variables the job received and emits a successful stream.
CLAUDE_HOST_STUB = r'''#!/bin/sh
session_id=""
previous=""
for arg in "$@"; do
  if [ "$previous" = "--session-id" ] || [ "$previous" = "--resume" ]; then session_id="$arg"; fi
  previous="$arg"
done
cat > /dev/null
: > "${OUTSOURCE_STUB_CLAUDE_ENV_FILE:?}"
for name in CLAUDECODE CLAUDE_CODE_ENTRYPOINT CLAUDE_CODE_SESSION_ID CLAUDE_CODE_OAUTH_TOKEN CLAUDE_PLUGIN_DATA PLUGIN_DATA CODEX_THREAD_ID CODEX_SESSION_ID ANTIGRAVITY_CONVERSATION_ID OPENCODE_SESSION_ID CODEX_HOME OPENAI_API_KEY ANTHROPIC_API_KEY OUTSOURCE_JOB_HOST OUTSOURCE_JOB_CONVERSATION_ID OUTSOURCE_JOB_STATE_DIR OUTSOURCE_JOB_ENV_LEAK_TEST; do
  printf '%s=%s\n' "$name" "$(printenv "$name" || printf '<unset>')" >> "$OUTSOURCE_STUB_CLAUDE_ENV_FILE"
done
printf '{"type":"system","subtype":"init","session_id":"%s","apiKeySource":"ANTHROPIC_API_KEY"}\n' "$session_id"
printf '{"type":"result","subtype":"success","is_error":false,"result":"claude host fixture","terminal_reason":"completed","session_id":"%s","api_error_status":null}\n' "$session_id"
exit 0
'''

# Wrappers that record CLAUDECODE as seen by the OpenCode and Codex processes, then delegate.
OPENCODE_WRAPPER = r'''#!/bin/sh
printf 'CLAUDECODE=%s\n' "${CLAUDECODE-<unset>}" > "${OUTSOURCE_STUB_OPENCODE_ENV_FILE:?}"
exec "__DELEGATE__" "$@"
'''
CODEX_WRAPPER = r'''#!/bin/sh
if [ "$1" = "queue" ]; then
  printf 'CLAUDECODE=%s\n' "${CLAUDECODE-<unset>}" > "${OUTSOURCE_STUB_CODEX_ENV_FILE:?}"
fi
exec "__DELEGATE__" "$@"
'''


class OutsourceTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory(prefix='outsource-hosts-')
        self.addCleanup(self.cleanup_work)
        self.root = pathlib.Path(self.work.name)
        self.repo_a = self.root / 'repo-a'
        self.repo_b = self.root / 'repo-b'
        self.repo_a.mkdir()
        self.repo_b.mkdir()
        self.state = self.root / 'state'
        self.args_file = self.root / 'backend-args.txt'
        self.env_file = self.root / 'backend-env.txt'
        self.backend = self.root / 'stub-backend.sh'
        self.bin_dir = self.root / 'bin'
        self.bin_dir.mkdir()
        self.queue_file = self.root / 'codex-queue-args.txt'
        codex_stub = self.bin_dir / 'codex'
        codex_stub.write_text(
            '#!/bin/sh\n'
            ': > "${OUTSOURCE_STUB_QUEUE_FILE:?}"\n'
            'for arg in "$@"; do printf "ARG=%s\\n" "$arg" >> "$OUTSOURCE_STUB_QUEUE_FILE"; done\n'
            'exit 0\n'
        )
        codex_stub.chmod(0o700)
        self.backend.write_text(
            '#!/bin/sh\n'
            'args_file="${OUTSOURCE_STUB_ARGS_FILE:?}"\n'
            ': > "$args_file"\n'
            'task_file=""\n'
            'while [ "$#" -gt 0 ]; do\n'
            '  printf "ARG=%s\\n" "$1" >> "$args_file"\n'
            '  if [ "$1" = "--task-file" ]; then shift; task_file="$1"; printf "ARG=%s\\n" "$1" >> "$args_file"; fi\n'
            '  shift\n'
            'done\n'
            'if [ -n "${OUTSOURCE_STUB_ENV_FILE:-}" ]; then\n'
            '  : > "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "OUTSOURCE_JOB_HOST=%s\\n" "${OUTSOURCE_JOB_HOST-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "OUTSOURCE_JOB_CONVERSATION_ID=%s\\n" "${OUTSOURCE_JOB_CONVERSATION_ID-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "OUTSOURCE_JOB_STATE_DIR=%s\\n" "${OUTSOURCE_JOB_STATE_DIR-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "OUTSOURCE_JOB_ENV_LEAK_TEST=%s\\n" "${OUTSOURCE_JOB_ENV_LEAK_TEST-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "CLAUDE_CODE_SESSION_ID=%s\\n" "${CLAUDE_CODE_SESSION_ID-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "CLAUDE_PLUGIN_DATA=%s\\n" "${CLAUDE_PLUGIN_DATA-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "PLUGIN_DATA=%s\\n" "${PLUGIN_DATA-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "CODEX_THREAD_ID=%s\\n" "${CODEX_THREAD_ID-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "CODEX_SESSION_ID=%s\\n" "${CODEX_SESSION_ID-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "ANTIGRAVITY_CONVERSATION_ID=%s\\n" "${ANTIGRAVITY_CONVERSATION_ID-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "OPENCODE_SESSION_ID=%s\\n" "${OPENCODE_SESSION_ID-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "CODEX_HOME=%s\\n" "${CODEX_HOME-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            '  printf "OPENAI_API_KEY=%s\\n" "${OPENAI_API_KEY-<unset>}" >> "$OUTSOURCE_STUB_ENV_FILE"\n'
            'fi\n'
            'if [ "${OUTSOURCE_STUB_SLEEP:-0}" = "1" ]; then sleep 10; fi\n'
            'if [ "${OUTSOURCE_STUB_NO_SESSION:-0}" != "1" ]; then\n'
            '  session_id="${OUTSOURCE_STUB_SESSION_ID:-ses-$(basename "$(dirname "$OC_OUTSOURCE_SESSION_FILE")")}"\n'
            '  (umask 077; printf "%s\\n" "$session_id" > "$OC_OUTSOURCE_SESSION_FILE")\n'
            'fi\n'
            'if [ -n "$task_file" ]; then cat "$task_file"; fi\n'
            'exit "${OUTSOURCE_STUB_EXIT:-0}"\n'
        )
        self.backend.chmod(0o700)
        self.base_env = dict(os.environ)
        for key in list(self.base_env):
            if key.startswith('OUTSOURCE_JOB_') or key in (
                'CLAUDE_CODE_SESSION_ID', 'CODEX_THREAD_ID', 'CODEX_SESSION_ID',
                'ANTIGRAVITY_CONVERSATION_ID', 'OPENCODE_SESSION_ID',
                'CLAUDE_PLUGIN_DATA', 'PLUGIN_DATA',
            ):
                self.base_env.pop(key, None)
        self.base_env.update({
            'HOME': str(self.root / 'home'),
            'XDG_STATE_HOME': str(self.root / 'xdg'),
            'OUTSOURCE_JOB_STATE_DIR': str(self.state),
            'OUTSOURCE_STUB_ARGS_FILE': str(self.args_file),
            'OUTSOURCE_STUB_ENV_FILE': str(self.env_file),
            'OUTSOURCE_STUB_QUEUE_FILE': str(self.queue_file),
            'CODEX_HOME': str(self.root / 'codex-home'),
            'OPENAI_API_KEY': 'fixture-provider-key',
            'PATH': str(self.bin_dir) + os.pathsep + os.environ.get('PATH', ''),
            'OC_OUTSOURCE_SUB_SCRIPT': str(self.backend),
            'OC_OUTSOURCE_API_SCRIPT': str(self.backend),
            'TMPDIR': str(self.root / 'tmp'),
        })
        pathlib.Path(self.base_env['HOME']).mkdir()
        pathlib.Path(self.base_env['TMPDIR']).mkdir()
        self.pending = set()

    def cleanup_work(self):
        for job_id in list(getattr(self, 'pending', set())):
            subprocess.run(
                [sys.executable, str(JOB_PATH), 'cancel', job_id],
                cwd=str(self.repo_a), env=self.base_env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            )
        self.work.cleanup()

    def run_command(self, *args, cwd=None, env=None, task=None, timeout=20):
        return subprocess.run(
            [sys.executable, str(JOB_PATH)] + list(args),
            cwd=str(cwd or self.repo_a), env=env or self.base_env,
            input=task, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=timeout,
        )

    def launch_and_collect(self, environment, task, repo=None, route='sub', options=()):
        result = self.run_command(
            'run', '--backend', 'opencode', '--route', route, '--dir', str(repo or self.repo_a),
            *options, '--stdin', env=environment, task=task,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        job_id = result.stdout.strip()
        self.assertEqual(str(uuid.UUID(job_id)), job_id)
        self.pending.add(job_id)
        wait_args = ['wait', job_id, '--timeout', '10', '--interval', '0.05']
        host = environment.get('OUTSOURCE_JOB_HOST')
        waiter_config = lifecycle.host_waiter_config(host)
        if waiter_config:
            wait_args.append(waiter_config['flag'])
        waited = self.run_command(*wait_args, env=environment)
        self.assertEqual(waited.returncode, 0, waited.stderr)
        started = time.monotonic()
        waited_again = self.run_command('wait', job_id, env=environment, timeout=5)
        self.assertEqual(waited_again.returncode, 0, waited_again.stderr)
        self.assertLess(time.monotonic() - started, 2.0)
        self.pending.remove(job_id)
        output = self.run_command('result', job_id, env=environment)
        self.assertEqual(output.returncode, 0, output.stderr)
        return job_id, result.stderr, output.stdout

    def launch_and_wait_manually(self, environment, task):
        result = self.run_command(
            'run', '--backend', 'opencode', '--route', 'sub', '--dir', str(self.repo_a),
            '--stdin', env=environment, task=task,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        job_id = result.stdout.strip()
        self.pending.add(job_id)
        waited = self.run_command(
            'wait', job_id, '--timeout', '10', '--interval', '0.05', env=environment,
        )
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.pending.remove(job_id)
        return job_id, result.stderr

    def read_meta(self, job_id):
        return JOB._read_meta(JOB._job_dir(str(self.state), job_id))

    def test_state_root_precedence_absolute_path_and_private_permissions(self):
        old_state_key = 'OC' + '_JOB_STATE_DIR'
        for environment, expected in (
            ({'OUTSOURCE_JOB_STATE_DIR': str(self.root / 'explicit'),
              'XDG_STATE_HOME': str(self.root / 'xdg')}, str(self.root / 'explicit')),
            ({'XDG_STATE_HOME': str(self.root / 'xdg')}, str(self.root / 'xdg' / 'agent-outsource')),
            ({'HOME': str(self.root / 'home')}, str(self.root / 'home' / '.local/state/agent-outsource')),
            ({'OUTSOURCE_JOB_STATE_DIR': str(self.root / 'outsource'),
              'CLAUDE_PLUGIN_DATA': str(self.root / 'claude-data'),
              'PLUGIN_DATA': str(self.root / 'plugin-data')}, str(self.root / 'outsource')),
            ({old_state_key: str(self.root / 'old-state'),
              'HOME': str(self.root / 'home')},
             str(self.root / 'home' / '.local/state/agent-outsource')),
        ):
            with self.subTest(environment=environment), mock.patch.dict(os.environ, environment, clear=True):
                self.assertEqual(JOB._resolve_state_root(), os.path.realpath(expected))
                self.assertEqual(SESSION._resolve_state_root(), os.path.realpath(expected))
        with mock.patch.dict(os.environ, {'OUTSOURCE_JOB_STATE_DIR': 'relative/state'}, clear=True):
            with self.assertRaisesRegex(ValueError, 'absolute path'):
                JOB._resolve_state_root()
        with mock.patch.dict(os.environ, {'OUTSOURCE_JOB_STATE_DIR': str(self.state)}, clear=True):
            root = pathlib.Path(JOB._ensure_state_root())
        self.assertEqual(root.stat().st_mode & 0o777, 0o700)
        self.assertEqual((root / 'jobs').stat().st_mode & 0o777, 0o700)

        alternate = self.root / 'explicit-flag-state'
        conflicting = dict(self.base_env, OUTSOURCE_JOB_STATE_DIR=str(self.root / 'environment-state'))
        result = self.run_command('--state-dir', str(alternate), 'status', '--all', '--json', env=conflicting)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((alternate / 'jobs.sqlite3').is_file())
        self.assertFalse((self.root / 'environment-state').exists())
        invalid = self.run_command('--state-dir', 'relative/state', 'status', env=self.base_env)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn('state root must be an absolute path', invalid.stderr)

    def test_explicit_host_and_conversation_controls_override_foreign_host_values(self):
        old_conversation_key = 'OC' + '_JOB_SESSION_ID'
        cases = (
            ({'OUTSOURCE_JOB_HOST': 'codex', 'OUTSOURCE_JOB_CONVERSATION_ID': 'explicit',
              'CLAUDE_CODE_SESSION_ID': 'foreign', 'CODEX_THREAD_ID': 'thread'},
             ('codex', 'explicit', 'codex:explicit')),
            ({'OUTSOURCE_JOB_HOST': 'codex', 'CLAUDE_CODE_SESSION_ID': 'foreign',
              'CODEX_THREAD_ID': 'thread'},
             ('codex', 'thread', 'codex:thread')),
            ({'OUTSOURCE_JOB_HOST': 'claude', 'CLAUDE_CODE_SESSION_ID': 'claude',
              'CODEX_THREAD_ID': 'foreign'},
             ('claude', 'claude', 'claude:claude')),
            ({'OUTSOURCE_JOB_HOST': 'antigravity', 'ANTIGRAVITY_CONVERSATION_ID': 'agy',
              'CLAUDE_CODE_SESSION_ID': 'foreign'},
             ('antigravity', 'agy', 'antigravity:agy')),
            ({'OUTSOURCE_JOB_HOST': 'opencode', 'OPENCODE_SESSION_ID': 'oc',
              'CODEX_THREAD_ID': 'foreign'},
             ('opencode', 'oc', 'opencode:oc')),
            ({'OUTSOURCE_JOB_HOST': 'opencode', 'OUTSOURCE_JOB_CONVERSATION_ID': 'explicit-opencode',
              'ANTIGRAVITY_CONVERSATION_ID': 'foreign'},
             ('opencode', 'explicit-opencode', 'opencode:explicit-opencode')),
            ({'CODEX_THREAD_ID': 'thread', 'CODEX_SESSION_ID': 'session'},
             ('codex', 'thread', 'codex:thread')),
            ({'CODEX_SESSION_ID': 'session'}, ('codex', 'session', 'codex:session')),
            ({'ANTIGRAVITY_CONVERSATION_ID': 'agy'},
             ('antigravity', 'agy', 'antigravity:agy')),
            ({'OPENCODE_SESSION_ID': 'oc'}, ('opencode', 'oc', 'opencode:oc')),
            ({'OUTSOURCE_JOB_CONVERSATION_ID': 'manual', 'ANTIGRAVITY_CONVERSATION_ID': 'agy'},
             ('antigravity', 'manual', 'antigravity:manual')),
            ({old_conversation_key: 'old', 'HOME': str(self.root / 'home')},
             (None, None, None)),
        )
        for environment, expected in cases:
            with self.subTest(environment=environment), mock.patch.dict(os.environ, environment, clear=True):
                host = JOB._host()
                conversation = JOB._conversation_id(host)
                key = JOB._conversation_key(host, conversation)
                self.assertEqual((host, conversation, key), expected)

        fallback_cases = (
            ({'CLAUDE_CODE_SESSION_ID': 'claude', 'CODEX_THREAD_ID': 'codex',
              'ANTIGRAVITY_CONVERSATION_ID': 'agy', 'OPENCODE_SESSION_ID': 'oc'}, 'claude'),
            ({'CODEX_SESSION_ID': 'codex', 'ANTIGRAVITY_CONVERSATION_ID': 'agy',
              'OPENCODE_SESSION_ID': 'oc'}, 'codex'),
            ({'ANTIGRAVITY_CONVERSATION_ID': 'agy', 'OPENCODE_SESSION_ID': 'oc'}, 'antigravity'),
        )
        for environment, expected in fallback_cases:
            with self.subTest(fallback=environment), mock.patch.dict(os.environ, environment, clear=True):
                self.assertEqual(JOB._host(), expected)

    def test_new_host_waiters_record_registration_completion_interruption_and_abandonment(self):
        hosts = (
            ('antigravity', 'ANTIGRAVITY_CONVERSATION_ID', 'agy-test-conversation'),
            ('opencode', 'OPENCODE_SESSION_ID', 'opencode-test-session'),
        )
        for host, conversation_key, conversation_id in hosts:
            with self.subTest(host=host):
                environment = dict(
                    self.base_env, OUTSOURCE_JOB_HOST=host,
                    **{conversation_key: conversation_id},
                )
                job_id, handoff = self.launch_and_wait_manually(
                    environment, '{} waiter completion\n'.format(host),
                )
                wait_line = next(
                    line for line in handoff.splitlines()
                    if line.startswith('[outsource] wait: ')
                )
                self.assertTrue(wait_line.endswith('--host-waiter'), wait_line)
                if host == 'antigravity':
                    self.assertIn('run_command', handoff)
                    self.assertIn('WaitMsBeforeAsync', handoff)
                    self.assertIn('Antigravity resumes the conversation when it exits', handoff)
                else:
                    self.assertIn('background: true', handoff)
                    self.assertIn('OpenCode resumes the session when it exits', handoff)

                db = store.Store(str(self.state))
                entered = threading.Event()
                release = threading.Event()
                results = []

                def controlled_wait(*args, **kwargs):
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError('waiter test was not released')
                    return 0

                def run_waiter():
                    try:
                        results.append(cli.cmd_wait([job_id, '--host-waiter']))
                    except BaseException as exc:
                        results.append(exc)

                with mock.patch.dict(os.environ, environment, clear=True), mock.patch.object(
                        cli, '_run_wait', controlled_wait):
                    thread = threading.Thread(target=run_waiter)
                    thread.start()
                    try:
                        self.assertTrue(entered.wait(5), 'waiter did not enter its wait phase')
                        registered = db.get_job(job_id)
                        notification = db.notifications(job_id)[0]
                        self.assertEqual(registered['options']['host_waiter']['state'], 'registered')
                        self.assertEqual(notification['transport'], '{}-waiter'.format(host))
                        self.assertEqual(notification['state'], 'pending')
                        self.assertEqual(notification['attempts'], 0)
                    finally:
                        release.set()
                        thread.join(timeout=5)
                    self.assertFalse(thread.is_alive(), 'waiter did not finish')
                self.assertEqual(results, [0])
                completed = db.get_job(job_id)
                notification = db.notifications(job_id)[0]
                self.assertEqual(completed['options']['host_waiter']['state'], 'completed')
                self.assertEqual(notification['state'], 'uncertain')
                self.assertIn('resumed the originating', notification['last_error'])

                interrupted_id, _ = self.launch_and_wait_manually(
                    environment, '{} interrupted waiter\n'.format(host),
                )
                with mock.patch.dict(os.environ, environment, clear=True), mock.patch.object(
                        cli, '_run_wait', side_effect=KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        cli.cmd_wait([interrupted_id, '--host-waiter'])
                interrupted = db.get_job(interrupted_id)
                self.assertEqual(interrupted['options']['host_waiter']['state'], 'uncertain')
                self.assertEqual(db.notifications(interrupted_id)[0]['state'], 'uncertain')

                abandoned_id, _ = self.launch_and_wait_manually(
                    environment, '{} abandoned waiter\n'.format(host),
                )
                with db.transaction() as conn:
                    abandoned = db.get_job(abandoned_id, conn)
                    options = dict(abandoned.get('options') or {})
                    options['host_waiter'] = {
                        'state': 'registered', 'command': 'wait {} --host-waiter'.format(abandoned_id),
                    }
                    db.update_job(conn, abandoned_id, options=options)
                    db.insert_notification(conn, abandoned_id, '{}-waiter'.format(host), 'pending')
                settled = lifecycle.reconcile_job(db, abandoned_id)
                abandoned_notification = db.notifications(abandoned_id)[0]
                self.assertEqual(abandoned_notification['state'], 'uncertain')
                self.assertIn('waiter exited', abandoned_notification['last_error'])
                self.assertEqual(settled['options']['host_waiter']['state'], 'uncertain')
                lock_path = lifecycle.artifact_paths(settled)['host_waiter_lock']
                self.assertTrue(lock_path.endswith('host-waiter.lock'))

    def test_host_waiter_flags_are_limited_to_their_host_jobs(self):
        jobs = {}
        environments = {
            'claude': dict(
                self.base_env, OUTSOURCE_JOB_HOST='claude',
                OUTSOURCE_JOB_CONVERSATION_ID='flag-claude-conversation',
            ),
            'codex': dict(self.base_env, OUTSOURCE_JOB_HOST='codex'),
            'hostless': dict(self.base_env),
            'antigravity': dict(
                self.base_env, OUTSOURCE_JOB_HOST='antigravity',
                ANTIGRAVITY_CONVERSATION_ID='flag-antigravity-conversation',
            ),
            'opencode': dict(
                self.base_env, OUTSOURCE_JOB_HOST='opencode',
                OPENCODE_SESSION_ID='flag-opencode-session',
            ),
        }
        for host, environment in environments.items():
            jobs[host], _, _ = self.launch_and_collect(environment, '{} flag check\n'.format(host))

        for host in ('claude', 'codex', 'hostless'):
            with self.subTest(host=host):
                refused = self.run_command('wait', jobs[host], '--host-waiter', env=environments[host])
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn('--host-waiter is only valid', refused.stderr)
        for host in ('antigravity', 'opencode'):
            with self.subTest(host=host):
                refused = self.run_command(
                    'wait', jobs[host], '--claude-waiter', env=environments[host],
                )
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn('--claude-waiter is only valid for Claude host jobs', refused.stderr)

    def test_status_labels_all_conversations_when_current_host_has_no_id(self):
        claude_env = dict(
            self.base_env, OUTSOURCE_JOB_HOST='claude',
            OUTSOURCE_JOB_CONVERSATION_ID='status-claude-conversation',
        )
        claude_id, _, _ = self.launch_and_collect(claude_env, 'Claude status fixture\n')
        unidentified_env = dict(self.base_env, OUTSOURCE_JOB_HOST='opencode')
        unidentified_id, _, _ = self.launch_and_collect(
            unidentified_env, 'unidentified host status fixture\n',
        )
        listing = self.run_command('status', '--dir', str(self.repo_a), env=unidentified_env)
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn(claude_id, listing.stdout)
        self.assertIn(unidentified_id, listing.stdout)
        self.assertIn(
            '(20 most recent jobs across all conversations; this host gave no conversation ID; pass --all for every job)',
            listing.stdout,
        )
        self.assertNotIn('(current conversation jobs;', listing.stdout)

    def test_jobs_are_conversation_scoped_across_state_root_and_workspace_filtered(self):
        env_a = dict(self.base_env, OUTSOURCE_JOB_HOST='claude', OUTSOURCE_JOB_CONVERSATION_ID='conversation-a')
        env_b = dict(self.base_env, OUTSOURCE_JOB_HOST='codex', OUTSOURCE_JOB_CONVERSATION_ID='conversation-b')
        job_a, handoff_a, output_a = self.launch_and_collect(env_a, 'task in repo a\n', repo=self.repo_a)
        self.assertFalse(self.queue_file.exists(), 'Claude collection must not use supervisor-side queue send')
        job_b, handoff_b, output_b = self.launch_and_collect(
            env_b, 'task in repo b\n', repo=self.repo_b, route='api')
        self.assertIn('state root: ' + str(self.state), handoff_a)
        self.assertIn('backend=opencode', handoff_a)
        self.assertIn('run_in_background', handoff_a)
        self.assertIn(
            'the job manager cannot observe whether Claude re-invoked the originating conversation',
            handoff_a,
        )
        self.assertIn('Codex: a queue notification is attempted', handoff_b)
        self.assertNotIn('OUTSOURCE_JOB_STATE_DIR=', handoff_a)
        self.assertNotIn('OUTSOURCE_JOB_STATE_DIR=', handoff_b)
        self.assertIn('python3 {} --state-dir {}'.format(
            shlex.quote(str(JOB_PATH.resolve())), shlex.quote(str(self.state.resolve())),
        ), handoff_a)
        self.assertIn('--claude-waiter', handoff_a)
        for operation in (' wait ', ' result ', ' cancel '):
            self.assertIn(operation, handoff_a)
        self.assertEqual(output_a, 'task in repo a\n')
        self.assertEqual(output_b, 'task in repo b\n')
        listing_a = self.run_command('status', '--json', env=env_a)
        listing_b = self.run_command('list', '--json', env=env_b)
        self.assertEqual([job['id'] for job in json.loads(listing_a.stdout)], [job_a])
        self.assertEqual([job['id'] for job in json.loads(listing_b.stdout)], [job_b])
        listing_a_job = json.loads(listing_a.stdout)[0]
        self.assertEqual(listing_a_job['notifications'][0]['state'], 'uncertain')
        self.assertIn(
            'the job manager cannot observe whether Claude re-invoked the originating conversation',
            listing_a_job['notification_state'],
        )
        self.assertEqual(listing_a_job['options']['claude_waiter']['state'], 'completed')
        self.assertEqual(json.loads(listing_b.stdout)[0]['notifications'][0]['transport'], 'codex-queue')
        all_jobs = self.run_command('status', '--all', '--json', env=env_b)
        self.assertEqual({job['id'] for job in json.loads(all_jobs.stdout)}, {job_a, job_b})
        workspace_jobs = self.run_command('status', '--all', '--dir', str(self.repo_a), '--json', env=env_b)
        self.assertEqual([job['id'] for job in json.loads(workspace_jobs.stdout)], [job_a])
        meta_a = self.read_meta(job_a)
        meta_b = self.read_meta(job_b)
        self.assertEqual((meta_a['backend'], meta_a['route']), ('opencode', 'sub'))
        claude_waiter = meta_a['options']['claude_waiter']
        self.assertEqual(claude_waiter['state'], 'completed')
        self.assertIn('--claude-waiter', claude_waiter['command'])
        self.assertEqual((meta_b['backend'], meta_b['route']), ('opencode', 'api'))
        self.assertEqual(meta_b['host_conversation_key'], 'codex:conversation-b')
        self.assertFalse((self.root / 'claude-data').exists())
        job_dir = pathlib.Path(JOB._job_dir(str(self.state), job_a))
        self.assertEqual(job_dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.state / 'jobs.sqlite3').stat().st_mode & 0o777, 0o600)
        self.assertEqual((job_dir / 'task.txt').stat().st_mode & 0o777, 0o600)
        self.assertEqual((job_dir / 'stdout.log').stat().st_mode & 0o777, 0o600)
        self.assertFalse((job_dir / 'meta.json').exists())

    def test_printed_collection_commands_work_without_state_dir_environment(self):
        environment = dict(
            self.base_env, OUTSOURCE_JOB_HOST='claude',
            OUTSOURCE_JOB_CONVERSATION_ID='handoff-command-conversation',
        )
        launch = self.run_command(
            'run', '--backend', 'opencode', '--route', 'sub', '--stdin',
            env=environment, task='collect through printed commands\n',
        )
        self.assertEqual(launch.returncode, 0, launch.stderr)
        job_id = launch.stdout.strip()
        self.pending.add(job_id)
        self.assertNotIn('OUTSOURCE_JOB_STATE_DIR=', launch.stderr)
        commands = {}
        for operation in ('wait', 'result', 'cancel'):
            prefix = '[outsource] {}: '.format(operation)
            line = next(line for line in launch.stderr.splitlines() if line.startswith(prefix))
            commands[operation] = line[len(prefix):]
        expected_prefix = 'python3 {} --state-dir {}'.format(
            shlex.quote(str(JOB_PATH.resolve())), shlex.quote(str(self.state.resolve())),
        )
        self.assertEqual(set(commands), {'wait', 'result', 'cancel'})
        for command in commands.values():
            self.assertTrue(command.startswith(expected_prefix), command)

        clean_environment = dict(environment)
        clean_environment.pop('OUTSOURCE_JOB_STATE_DIR')
        self.assertNotIn('OUTSOURCE_JOB_STATE_DIR', clean_environment)
        waited = subprocess.run(
            commands['wait'], shell=True, cwd=str(self.repo_a), env=clean_environment,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20,
        )
        self.assertEqual(waited.returncode, 0, waited.stderr)
        output = subprocess.run(
            commands['result'], shell=True, cwd=str(self.repo_a), env=clean_environment,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20,
        )
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(output.stdout, 'collect through printed commands\n')
        cancelled = subprocess.run(
            commands['cancel'], shell=True, cwd=str(self.repo_a), env=clean_environment,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20,
        )
        self.assertEqual(cancelled.returncode, 0, cancelled.stderr)
        self.pending.remove(job_id)

        status = self.run_command('--state-dir', str(self.state), 'status', job_id, env=clean_environment)
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(
            'completed (the job manager cannot observe whether Claude re-invoked the originating conversation)',
            status.stdout,
        )

    def test_opencode_backend_environment_strips_host_context_and_keeps_backend_config(self):
        environment = dict(
            self.base_env, OUTSOURCE_JOB_HOST='codex',
            OUTSOURCE_JOB_CONVERSATION_ID='explicit-origin-thread',
            OUTSOURCE_JOB_ENV_LEAK_TEST='must-not-reach-backend',
            CLAUDE_CODE_SESSION_ID='foreign-claude-session',
            CLAUDE_PLUGIN_DATA='/fixture/claude-data',
            PLUGIN_DATA='/fixture/plugin-data',
            CODEX_THREAD_ID='foreign-codex-thread',
            CODEX_SESSION_ID='foreign-codex-session',
            ANTIGRAVITY_CONVERSATION_ID='foreign-antigravity-conversation',
            OPENCODE_SESSION_ID='foreign-opencode-session',
        )
        job_id, _, _ = self.launch_and_collect(environment, 'preserve this task\n')
        metadata = self.read_meta(job_id)
        self.assertEqual((metadata['host'], metadata['host_conversation_id']),
                         ('codex', 'explicit-origin-thread'))
        captured = dict(line.split('=', 1) for line in self.env_file.read_text().splitlines())
        for key in (
            'OUTSOURCE_JOB_HOST', 'OUTSOURCE_JOB_CONVERSATION_ID', 'OUTSOURCE_JOB_STATE_DIR',
            'OUTSOURCE_JOB_ENV_LEAK_TEST', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_PLUGIN_DATA',
            'PLUGIN_DATA', 'CODEX_THREAD_ID', 'CODEX_SESSION_ID',
            'ANTIGRAVITY_CONVERSATION_ID', 'OPENCODE_SESSION_ID',
        ):
            self.assertEqual(captured[key], '<unset>', key)
        self.assertEqual(captured['CODEX_HOME'], str(self.root / 'codex-home'))
        self.assertEqual(captured['OPENAI_API_KEY'], 'fixture-provider-key')

    def test_manual_claude_collection_works_when_background_waiter_is_absent(self):
        environment = dict(
            self.base_env, OUTSOURCE_JOB_HOST='claude',
            OUTSOURCE_JOB_CONVERSATION_ID='manual-claude-conversation',
        )
        launch = self.run_command(
            'run', '--backend', 'opencode', '--route', 'sub', '--stdin',
            env=environment, task='manual fallback task\n',
        )
        self.assertEqual(launch.returncode, 0, launch.stderr)
        job_id = launch.stdout.strip()
        self.pending.add(job_id)
        waited = self.run_command('wait', job_id, env=environment)
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.pending.remove(job_id)
        status = self.run_command('status', job_id, '--json', env=environment)
        self.assertEqual(status.returncode, 0, status.stderr)
        job = json.loads(status.stdout)
        self.assertEqual(job['notifications'], [])
        self.assertEqual(job['notification_state'], 'none (manual collection)')
        output = self.run_command('result', job_id, env=environment)
        self.assertEqual(output.stdout, 'manual fallback task\n')

    def test_route_validation_and_public_session_flags(self):
        cases = (
            (('run', '--backend', 'codex', '--route', 'sub', '--stdin'), 'OpenCode-only flags'),
            (('run', '--backend', 'opencode', '--stdin'), '--route is required'),
            (('run', '--backend', 'opencode', '--route', 'api', '--go', '--stdin'),
             'only valid with --route sub'),
            (('run', '--backend', 'opencode', '--route', 'codex', '--stdin'), 'invalid choice'),
            (('run', '--backend', 'opencode', '--route', 'sub', '--session', 'native', '--stdin'),
             'unrecognized arguments'),
            (('run', '--backend', 'opencode', '--route', 'sub', '--resume-latest', '--stdin'),
             'unrecognized arguments'),
        )
        for command, message in cases:
            with self.subTest(command=command):
                result = self.run_command(*command, task='task\n')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_resume_links_exact_session_inherits_route_model_effort_and_resets_permission(self):
        parent_env = dict(
            self.base_env, OUTSOURCE_JOB_HOST='claude',
            OUTSOURCE_JOB_CONVERSATION_ID='parent-conversation',
            OUTSOURCE_STUB_SESSION_ID='ses-parent-exact',
        )
        parent, _, _ = self.launch_and_collect(
            parent_env, 'parent task\n', repo=self.repo_a, route='sub',
            options=('--model', 'glm', '--effort', 'high', '--write'),
        )
        parent_meta = self.read_meta(parent)
        self.assertEqual(parent_meta['backend_session_id'], 'ses-parent-exact')
        resume_env = dict(
            self.base_env, OUTSOURCE_JOB_HOST='codex',
            OUTSOURCE_JOB_CONVERSATION_ID='new-conversation',
            OUTSOURCE_STUB_SESSION_ID='ses-parent-exact',
        )
        resumed = self.run_command('resume', parent, '--stdin', env=resume_env, task='follow up\n')
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        child = resumed.stdout.strip()
        self.pending.add(child)
        waited = self.run_command('wait', child, '--timeout', '10', '--interval', '0.05', env=resume_env)
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.pending.remove(child)
        child_meta = self.read_meta(child)
        self.assertEqual(child_meta['parent_job_id'], parent)
        self.assertEqual(child_meta['backend'], parent_meta['backend'])
        self.assertEqual(child_meta['route'], parent_meta['route'])
        self.assertEqual(child_meta['dir'], parent_meta['dir'])
        self.assertEqual(child_meta['workspace'], parent_meta['workspace'])
        self.assertEqual(child_meta['backend_session_id'], 'ses-parent-exact')
        self.assertEqual(child_meta['model'], 'glm')
        self.assertEqual(child_meta['effort'], 'high')
        self.assertFalse(child_meta['write'])
        self.assertEqual(child_meta['host'], 'codex')
        self.assertEqual(child_meta['host_conversation_id'], 'new-conversation')
        self.assertEqual(child_meta['host_conversation_key'], 'codex:new-conversation')
        args_text = self.args_file.read_text()
        self.assertIn('ARG=--session\nARG=ses-parent-exact\n', args_text)
        self.assertIn('ARG=--model\nARG=glm\n', args_text)
        self.assertIn('ARG=--effort\nARG=high\n', args_text)
        self.assertNotIn('ARG=--write\n', args_text)

    def test_resume_model_effort_override_and_explicit_write(self):
        parent_env = dict(self.base_env, OUTSOURCE_JOB_HOST='claude',
                          OUTSOURCE_JOB_CONVERSATION_ID='parent',
                          OUTSOURCE_STUB_SESSION_ID='ses-override')
        parent, _, _ = self.launch_and_collect(
            parent_env, 'parent\n', options=('--model', 'glm', '--effort', 'high'))
        child_env = dict(self.base_env, OUTSOURCE_JOB_HOST='claude',
                         OUTSOURCE_JOB_CONVERSATION_ID='follow-up',
                         OUTSOURCE_STUB_SESSION_ID='ses-override')
        resumed = self.run_command(
            'resume', parent, '--model', 'provider/model-x', '--effort', 'low',
            '--write', '--stdin', env=child_env, task='authorized edit\n')
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        child = resumed.stdout.strip()
        self.pending.add(child)
        waited = self.run_command('wait', child, '--timeout', '10', '--interval', '0.05', env=child_env)
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.pending.remove(child)
        meta = self.read_meta(child)
        self.assertEqual(meta['model'], 'provider/model-x')
        self.assertEqual(meta['effort'], 'low')
        self.assertTrue(meta['write'])

    def test_resume_rejects_active_parent_missing_session_and_workspace(self):
        active_env = dict(self.base_env, OUTSOURCE_JOB_HOST='claude',
                          OUTSOURCE_JOB_CONVERSATION_ID='active',
                          OUTSOURCE_STUB_SLEEP='1')
        launch = self.run_command(
            'run', '--backend', 'opencode', '--route', 'sub', '--stdin',
            env=active_env, task='slow\n')
        self.assertEqual(launch.returncode, 0, launch.stderr)
        active = launch.stdout.strip()
        self.pending.add(active)
        resumed = self.run_command('resume', active, '--stdin', env=active_env, task='new task\n')
        self.assertNotEqual(resumed.returncode, 0)
        self.assertIn('cannot resume active parent job', resumed.stderr)
        self.run_command('cancel', active, env=active_env, timeout=15)
        self.pending.remove(active)

        no_session_env = dict(self.base_env, OUTSOURCE_STUB_NO_SESSION='1')
        no_session_launch = self.run_command(
            'run', '--backend', 'opencode', '--route', 'sub', '--dir', str(self.repo_a),
            '--stdin', env=no_session_env, task='no session\n',
        )
        self.assertEqual(no_session_launch.returncode, 0, no_session_launch.stderr)
        no_session = no_session_launch.stdout.strip()
        self.pending.add(no_session)
        no_session_wait = self.run_command(
            'wait', no_session, '--timeout', '10', '--interval', '0.05', env=no_session_env,
        )
        self.assertEqual(no_session_wait.returncode, 2, no_session_wait.stderr)
        self.pending.remove(no_session)
        result = self.run_command(
            'resume', no_session, '--stdin', env=no_session_env, task='follow-up\n',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('has no recorded backend session id', result.stderr)

        parent_env = dict(self.base_env, OUTSOURCE_STUB_SESSION_ID='ses-missing-workspace')
        parent, _, _ = self.launch_and_collect(parent_env, 'has session\n')
        meta = self.read_meta(parent)
        meta['dir'] = str(self.root / 'missing')
        meta['workspace'] = str(self.root / 'missing')
        JOB._write_meta(JOB._job_dir(str(self.state), parent), meta)
        result = self.run_command('resume', parent, '--stdin', task='follow-up\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('workspace is missing', result.stderr)

    def test_claude_backend_strips_foreign_markers_while_opencode_and_codex_queue_keep_them(self):
        # The Codex process checked here is the queue notification, not a Codex execution job;
        # Codex execution coverage lives in test_codex.py.
        wrapper_dir = self.root / 'wrapper-bin'
        wrapper_dir.mkdir()
        claude_env = self.root / 'claude-backend-env.txt'
        opencode_env = self.root / 'opencode-wrapper-env.txt'
        codex_env = self.root / 'codex-wrapper-env.txt'
        claude_stub = wrapper_dir / 'claude'
        claude_stub.write_text(CLAUDE_HOST_STUB, encoding='utf-8')
        claude_stub.chmod(0o700)
        codex_wrapper = wrapper_dir / 'codex'
        codex_wrapper.write_text(
            CODEX_WRAPPER.replace('__DELEGATE__', str(self.bin_dir / 'codex')), encoding='utf-8',
        )
        codex_wrapper.chmod(0o700)
        oc_wrapper = wrapper_dir / 'oc-sub-wrapper.sh'
        oc_wrapper.write_text(
            OPENCODE_WRAPPER.replace('__DELEGATE__', str(self.backend)), encoding='utf-8',
        )
        oc_wrapper.chmod(0o700)
        path = str(wrapper_dir) + os.pathsep + self.base_env['PATH']

        claude_environment = dict(
            self.base_env, OUTSOURCE_JOB_HOST='claude', OUTSOURCE_JOB_CONVERSATION_ID='claude-host-conversation',
            OUTSOURCE_JOB_ENV_LEAK_TEST='must-not-reach-backend',
            CLAUDECODE='foreign-claude-marker', CLAUDE_CODE_ENTRYPOINT='foreign-entrypoint',
            CLAUDE_CODE_SESSION_ID='foreign-claude-session', CLAUDE_CODE_OAUTH_TOKEN='fixture-oauth',
            CLAUDE_PLUGIN_DATA='/fixture/claude-data', PLUGIN_DATA='/fixture/plugin-data',
            CODEX_THREAD_ID='foreign-codex-thread', CODEX_SESSION_ID='foreign-codex-session',
            ANTIGRAVITY_CONVERSATION_ID='foreign-antigravity-conversation',
            OPENCODE_SESSION_ID='foreign-opencode-session',
            ANTHROPIC_API_KEY='fixture-provider-key', PATH=path,
            OUTSOURCE_STUB_CLAUDE_ENV_FILE=str(claude_env),
        )
        launch = self.run_command(
            'run', '--backend', 'claude', '--route', 'api', '--stdin',
            env=claude_environment, task='claude host task\n',
        )
        self.assertEqual(launch.returncode, 0, launch.stderr)
        job_id = launch.stdout.strip()
        self.pending.add(job_id)
        waited = self.run_command(
            'wait', job_id, '--timeout', '10', '--interval', '0.05', '--claude-waiter',
            env=claude_environment,
        )
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.pending.remove(job_id)
        metadata = self.read_meta(job_id)
        self.assertEqual((metadata['backend'], metadata['host']), ('claude', 'claude'))
        captured = dict(line.split('=', 1) for line in claude_env.read_text().splitlines())
        for key in (
            'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_OAUTH_TOKEN',
            'CLAUDE_PLUGIN_DATA', 'PLUGIN_DATA', 'CODEX_THREAD_ID', 'CODEX_SESSION_ID',
            'ANTIGRAVITY_CONVERSATION_ID', 'OPENCODE_SESSION_ID',
            'OUTSOURCE_JOB_HOST', 'OUTSOURCE_JOB_CONVERSATION_ID', 'OUTSOURCE_JOB_STATE_DIR',
            'OUTSOURCE_JOB_ENV_LEAK_TEST',
        ):
            self.assertEqual(captured[key], '<unset>', key)
        self.assertEqual(captured['ANTHROPIC_API_KEY'], 'fixture-provider-key')
        output = self.run_command('result', job_id, env=claude_environment)
        self.assertEqual(output.stdout, 'claude host fixture')

        # OpenCode and the Codex queue process must still receive the Claude marker.
        opencode_environment = dict(
            self.base_env, OUTSOURCE_JOB_HOST='codex', OUTSOURCE_JOB_CONVERSATION_ID='codex-queue-conversation',
            CLAUDECODE='foreign-claude-marker', PATH=path,
            OC_OUTSOURCE_SUB_SCRIPT=str(oc_wrapper),
            OUTSOURCE_STUB_OPENCODE_ENV_FILE=str(opencode_env),
            OUTSOURCE_STUB_CODEX_ENV_FILE=str(codex_env),
        )
        _, _, opencode_output = self.launch_and_collect(
            opencode_environment, 'opencode task\n', route='sub',
        )
        self.assertEqual(opencode_output, 'opencode task\n')
        opencode_captured = dict(line.split('=', 1) for line in opencode_env.read_text().splitlines())
        self.assertEqual(opencode_captured['CLAUDECODE'], 'foreign-claude-marker')
        deadline = time.monotonic() + 10
        while not codex_env.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(codex_env.exists(), 'Codex queue process was not invoked')
        self.assertEqual(codex_env.read_text().strip(), 'CLAUDECODE=foreign-claude-marker')

    def test_wait_exit_codes(self):
        missing = self.run_command('wait', 'outsource-unknown')
        self.assertEqual(missing.returncode, 1)
        usage = self.run_command('wait')
        self.assertEqual(usage.returncode, 1)

        failed_env = dict(self.base_env, OUTSOURCE_STUB_EXIT='7')
        failed_launch = self.run_command(
            'run', '--backend', 'opencode', '--route', 'sub', '--stdin',
            env=failed_env, task='expected failure\n')
        self.assertEqual(failed_launch.returncode, 0, failed_launch.stderr)
        failed = failed_launch.stdout.strip()
        self.pending.add(failed)
        failed_wait = self.run_command(
            'wait', failed, '--timeout', '10', '--interval', '0.05', env=failed_env)
        self.assertEqual(failed_wait.returncode, 2)
        failed_again = self.run_command('wait', failed, env=failed_env, timeout=5)
        self.assertEqual(failed_again.returncode, 2)
        self.pending.remove(failed)

        slow_env = dict(self.base_env, OUTSOURCE_STUB_SLEEP='1')
        launched = self.run_command(
            'run', '--backend', 'opencode', '--route', 'sub', '--stdin',
            env=slow_env, task='timeout then cancel\n')
        self.assertEqual(launched.returncode, 0, launched.stderr)
        slow = launched.stdout.strip()
        self.pending.add(slow)
        timed_out = self.run_command(
            'wait', slow, '--timeout', '0.01', '--interval', '0.01', env=slow_env)
        self.assertEqual(timed_out.returncode, 5)
        self.run_command('cancel', slow, env=slow_env, timeout=15)
        cancelled = self.run_command('wait', slow, env=slow_env)
        self.assertEqual(cancelled.returncode, 3)
        self.pending.remove(slow)

        child = subprocess.Popen([sys.executable, '-c', 'pass'], start_new_session=True)
        child.wait()
        with mock.patch.dict(os.environ, self.base_env, clear=True):
            state_root = JOB._ensure_state_root()
        crashed_id = JOB._make_job_id()
        crashed_dir = pathlib.Path(JOB._job_dir(str(self.state), crashed_id))
        crashed_dir.mkdir(mode=0o700, parents=True)
        sys.path.insert(0, str(SCRIPTS))
        from outsource import lifecycle
        from outsource.store import Store
        db = Store(str(state_root))
        paths = lifecycle.artifact_paths(str(crashed_dir))
        now = '2026-01-01T00:00:00.000000Z'
        with db.transaction() as conn:
            db.insert_job(conn, {
                'id': crashed_id, 'state': 'running', 'host': 'claude',
                'host_conversation_id': 'test', 'host_conversation_key': 'claude:test',
                'backend': 'opencode', 'route': 'sub', 'cwd': str(self.repo_a),
                'workspace': str(self.repo_a), 'supervisor_pid': child.pid,
                'guard_pid': child.pid, 'group_pgid': child.pid, 'created_at': now,
                'updated_at': now, 'artifact_dir': str(crashed_dir),
                'task_path': paths['task'], 'stdout_path': paths['stdout'],
                'stderr_path': paths['stderr'], 'events_path': paths['events'],
                'response_path': paths['response'], 'options': {},
            })
        crashed = self.run_command('wait', crashed_id)
        self.assertEqual(crashed.returncode, 4)


if __name__ == '__main__':
    unittest.main()

