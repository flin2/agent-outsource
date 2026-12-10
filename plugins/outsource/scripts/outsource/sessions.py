# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Locate and inspect backend sessions that agent-outsource did not start.

These helpers read the backends' own session stores so that `resume --session` and `send` can check a session before acting on it. They never write to those stores.
"""

import glob
import json
import os
import subprocess


def _codex_homes(environ=None):
    environ = os.environ if environ is None else environ
    homes = []
    configured = environ.get('CODEX_HOME')
    if configured:
        homes.append(configured)
    home = environ.get('HOME') or os.path.expanduser('~')
    homes.append(os.path.join(home, '.codex'))
    seen = []
    for path in homes:
        real = os.path.realpath(path)
        if real not in seen:
            seen.append(real)
    return seen


def codex_rollout(session_id, environ=None):
    """Return the rollout JSONL path of a Codex session, or None when it is not found."""
    if not session_id or '/' in session_id or '*' in session_id:
        return None
    matches = []
    for home in _codex_homes(environ):
        pattern = os.path.join(home, 'sessions', '*', '*', '*', 'rollout-*-{}.jsonl'.format(session_id))
        matches.extend(glob.glob(pattern))
    if not matches:
        return None
    return max(matches, key=lambda path: os.path.getmtime(path))


def _read_records(path, limit=None):
    records = []
    try:
        with open(path, 'rb') as stream:
            for raw_line in stream:
                if not raw_line.endswith(b'\n'):
                    break
                try:
                    records.append(json.loads(raw_line.decode('utf-8')))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if limit and len(records) >= limit:
                    break
    except OSError:
        return []
    return records


def codex_session_cwd(path):
    for record in _read_records(path, limit=5):
        if record.get('type') == 'session_meta':
            payload = record.get('payload') or {}
            cwd = payload.get('cwd')
            if isinstance(cwd, str) and cwd:
                return cwd
    return None


def codex_turn_in_progress(path):
    """Return True when the rollout's last turn started but has not finished."""
    open_turns = set()
    for record in _read_records(path):
        if record.get('type') != 'event_msg':
            continue
        payload = record.get('payload') or {}
        kind = payload.get('type')
        turn_id = payload.get('turn_id')
        if kind == 'task_started' and turn_id:
            open_turns.add(turn_id)
        elif kind in ('task_complete', 'turn_aborted') and turn_id:
            open_turns.discard(turn_id)
    return bool(open_turns)


def codex_activity(path):
    """Report the last turn activity in the rollout tail and its file modification time."""
    if not path:
        return None
    try:
        with open(path, 'rb') as stream:
            stat = os.fstat(stream.fileno())
            start = max(0, stat.st_size - 65536)
            begins_at_line = False
            if start:
                stream.seek(start - 1)
                begins_at_line = stream.read(1) == b'\n'
            stream.seek(start)
            tail = stream.read(65536)
        modified = stat.st_mtime
    except OSError:
        return None
    if start and not begins_at_line:
        _, separator, tail = tail.partition(b'\n')
        if not separator:
            tail = b''
    state = 'unknown'
    event_type = None
    for raw_line in tail.splitlines():
        try:
            record = json.loads(raw_line.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(record, dict) or record.get('type') != 'event_msg':
            continue
        payload = record.get('payload') or {}
        kind = payload.get('type')
        if kind == 'task_started':
            state = 'busy'
            event_type = kind
        elif kind in ('task_complete', 'turn_aborted'):
            state = 'idle'
            event_type = kind
    return {'state': state, 'event': event_type, 'mtime': modified}


def _claude_home(environ=None):
    environ = os.environ if environ is None else environ
    configured = environ.get('CLAUDE_CONFIG_DIR')
    if configured:
        return configured
    home = environ.get('HOME') or os.path.expanduser('~')
    return os.path.join(home, '.claude')


def claude_transcript(session_id, environ=None):
    if not session_id or '/' in session_id or '*' in session_id:
        return None
    pattern = os.path.join(_claude_home(environ), 'projects', '*', '{}.jsonl'.format(session_id))
    matches = glob.glob(pattern)
    if not matches:
        return None
    return max(matches, key=lambda path: os.path.getmtime(path))


def claude_session_cwd(path):
    for record in _read_records(path, limit=50):
        cwd = record.get('cwd') if isinstance(record, dict) else None
        if isinstance(cwd, str) and cwd:
            return cwd
    return None


def _pid_alive(pid):
    """Report whether a process exists, without signalling it."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if os.path.isdir('/proc/self'):
        return os.path.exists('/proc/{}'.format(pid))
    try:
        completed = subprocess.run(
            ['ps', '-p', str(pid), '-o', 'pid='], capture_output=True, text=True, check=False,
        )
    except OSError:
        return False
    return completed.returncode == 0 and completed.stdout.strip() == str(pid)


def claude_live_pid(session_id, environ=None):
    """Return the pid of a running Claude Code process that has this session open, if any."""
    pattern = os.path.join(_claude_home(environ), 'sessions', '*.json')
    for path in glob.glob(pattern):
        try:
            with open(path, 'r', encoding='utf-8') as stream:
                record = json.load(stream)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or record.get('sessionId') != session_id:
            continue
        pid = record.get('pid')
        if pid and _pid_alive(pid):
            return int(pid)
    return None


def external_session_cwd(backend, session_id, environ=None):
    """Return the working directory a backend recorded for the session, when it can be read."""
    if backend == 'codex':
        path = codex_rollout(session_id, environ)
        return codex_session_cwd(path) if path else None
    if backend == 'claude':
        path = claude_transcript(session_id, environ)
        return claude_session_cwd(path) if path else None
    return None


def check_resumable(backend, session_id, environ=None):
    """Raise ValueError when an external session cannot safely take a headless turn."""
    if backend == 'codex':
        path = codex_rollout(session_id, environ)
        if not path:
            raise ValueError('no Codex rollout found for session {}'.format(session_id))
        if codex_turn_in_progress(path):
            raise ValueError(
                'Codex session {} has a turn in progress; use send to message a live session'.format(
                    session_id,
                )
            )
    elif backend == 'antigravity':
        env = os.environ if environ is None else environ
        home = env.get('HOME') or os.path.expanduser('~')
        if (not session_id or session_id in ('.', '..') or '/' in session_id
                or not os.path.isfile(os.path.join(home, '.gemini', 'antigravity-cli',
                                                   'conversations', session_id + '.db'))):
            raise ValueError('no Antigravity conversation found for session {}'.format(session_id))
    elif backend == 'claude':
        if not claude_transcript(session_id, environ):
            raise ValueError('no Claude transcript found for session {}'.format(session_id))
        pid = claude_live_pid(session_id, environ)
        if pid:
            raise ValueError(
                'Claude session {} is open in a running Claude Code process (pid {}); '
                'close it before resuming it headlessly'.format(session_id, pid)
            )
