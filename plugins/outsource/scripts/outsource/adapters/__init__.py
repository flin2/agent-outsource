# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Backend adapter registry and shared invocation/result values."""

import os
import sys
from dataclasses import dataclass


@dataclass
class Invocation:
    argv: list
    cwd: str
    env_overrides: dict
    stdin_path: str = None
    env_remove: tuple = ()


@dataclass
class ExitInfo:
    exit_code: int = None
    exit_signal: int = None
    spawn_error: str = None


@dataclass
class Outcome:
    state: str
    reason: str = None
    session_id: str = None
    final_response_written: bool = False
    clear_session_id: bool = False

    def __post_init__(self):
        if self.state not in ('done', 'failed'):
            raise ValueError('adapter outcome state must be done or failed')


class Adapter:
    name = None

    def validate(self, options):
        return dict(options)

    def resolve_launch(self, options):
        # Called only for fresh jobs, after validate and before the job row is written.
        return dict(options)

    def prepare(self, job, artifacts, resume_session_id=None):
        raise NotImplementedError

    def observe_session(self, artifacts):
        return None

    def has_conflicting_session_identity(self, artifacts):
        return False

    def idle_timeout(self, job):
        return None

    def next_attempt(self, job, artifacts, attempt_index, attempt_result):
        return None

    def classify(self, exit_info, artifacts, attempt_result=None, attempt_history=None):
        raise NotImplementedError


SEND_SESSION_KEY = '_send_session_id'

SEND_EXIT_REASONS = {
    2: 'send_usage',
    3: 'delivery_failed',
    4: 'turn_aborted',
    5: 'reply_timeout',
    6: 'empty_reply',
    7: 'session_not_found',
}


def is_send_job(job):
    return (job.get('options') or {}).get('mode') == 'send'


def send_invocation(job, artifacts):
    """Build the `_send` invocation that delivers a message to a live session."""
    options = job.get('options') or {}
    entry = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'outsource-job.py')
    argv = [
        sys.executable, entry, '_send', '--backend', job['backend'],
        '--session', job['backend_session_id'], '--message-file', artifacts['task'],
        '--response', artifacts['response'],
    ]
    if job['backend'] == 'codex':
        argv.extend(('--events', artifacts['events']))
    if options.get('attach'):
        argv.extend(('--attach', options['attach']))
    if options.get('session_dir'):
        argv.extend(('--dir', options['session_dir']))
    if job.get('model'):
        argv.extend(('--model', job['model']))
    if job.get('effort'):
        argv.extend(('--effort', job['effort']))
    if job.get('write'):
        argv.append('--write')
    if options.get('reply_timeout'):
        argv.extend(('--timeout', str(options['reply_timeout'])))
    artifacts[SEND_SESSION_KEY] = job['backend_session_id']
    return Invocation(argv, job['cwd'], {}, None)


def classify_send(exit_info, artifacts, session_id):
    """Classify a `_send` process: done only when it exited 0 with a written reply."""
    if exit_info.spawn_error:
        return Outcome('failed', 'startup', session_id, False)
    if exit_info.exit_signal is not None:
        return Outcome('failed', 'signal_{}'.format(exit_info.exit_signal), session_id, False)
    if exit_info.exit_code != 0:
        reason = SEND_EXIT_REASONS.get(exit_info.exit_code, 'exit_{}'.format(exit_info.exit_code))
        return Outcome('failed', reason, session_id, False)
    response = artifacts.get('response')
    written = bool(response) and os.path.isfile(response) and os.path.getsize(response) > 0
    if not written:
        return Outcome('failed', 'empty_reply', session_id, False)
    return Outcome('done', None, session_id, True)


_REGISTRY = {}


def register_adapter(adapter):
    """Register an adapter class; production registers only built-in adapters."""
    instance = adapter() if isinstance(adapter, type) else adapter
    if not instance.name:
        raise ValueError('adapter must define a name')
    _REGISTRY[instance.name] = instance
    return instance


def get_adapter(name):
    try:
        return _REGISTRY[name]
    except KeyError:
        raise ValueError('backend adapter is not registered: {}'.format(name))


def registered_adapters():
    return dict(_REGISTRY)


from .opencode import OpenCodeAdapter
from .codex import CodexAdapter
from .claude import ClaudeAdapter
from .antigravity import AntigravityAdapter

register_adapter(OpenCodeAdapter)
register_adapter(CodexAdapter)
register_adapter(ClaudeAdapter)
register_adapter(AntigravityAdapter)

