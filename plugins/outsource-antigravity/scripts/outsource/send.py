# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deliver a message to a live backend session and capture the reply.

The supervisor runs this module through `outsource-job.py _send` as the job's backend process. It exits 0 only after it has written the reply to the response file.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time

from . import sessions


EXIT_DELIVERY_FAILED = 3
EXIT_TURN_ABORTED = 4
EXIT_TIMEOUT = 5
EXIT_EMPTY_REPLY = 6
EXIT_NOT_FOUND = 7

ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]')


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _append_message_event(path, event_type, **fields):
    if not path:
        return
    event = {'type': event_type, 'at': _utc_now()}
    event.update(fields)
    with open(path, 'a', encoding='utf-8') as stream:
        stream.write(json.dumps(event, separators=(',', ':')) + '\n')
        stream.flush()


def message_state(events_path):
    """Read the Codex send pickup phase, or return None when its events are unavailable."""
    if not events_path:
        return None
    phase = 'submitting'
    queued_at = None
    taken_at = None
    turn_id = None
    try:
        stream = open(events_path, 'r', encoding='utf-8')
    except OSError:
        return None
    with stream:
        for line in stream:
            try:
                event = json.loads(line)
            except (TypeError, ValueError):
                continue
            if not isinstance(event, dict):
                continue
            if event.get('type') == 'send.queued' and queued_at is None:
                phase = 'queued'
                queued_at = event.get('at')
            elif event.get('type') == 'send.taken' and queued_at is not None and taken_at is None:
                phase = 'taken'
                taken_at = event.get('at')
                turn_id = event.get('turn_id')
    return {
        'phase': phase, 'queued_at': queued_at, 'taken_at': taken_at,
        'turn_id': turn_id,
    }


def stop_line(state):
    """Describe what the job manager observed when it stopped waiting for a Codex send."""
    phase = state.get('phase') if isinstance(state, dict) else None
    if phase == 'taken':
        turn_id = state.get('turn_id')
        if turn_id is None:
            turn = 'a turn with an unavailable id'
        else:
            turn = 'turn {}'.format(turn_id)
        return (
            'The session took the message in {}. That turn may continue after the job manager '
            'stops waiting.'
        ).format(turn)
    if phase == 'queued':
        return (
            'Queue accepted the message; pickup unconfirmed when the job manager stopped waiting. '
            'It can still run at the session\'s next turn, and the job manager cannot withdraw it. '
            'Check the session before sending it again.'
        )
    return 'Queue acceptance unconfirmed. Check the session before sending the message again.'


def _write_response(path, text):
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as stream:
        stream.write(text)
        if not text.endswith('\n'):
            stream.write('\n')
    os.replace(temporary, path)


def _message_text(record):
    payload = record.get('payload') or {}
    if record.get('type') == 'event_msg' and payload.get('type') == 'user_message':
        message = payload.get('message')
        return message if isinstance(message, str) else None
    if record.get('type') == 'response_item' and payload.get('type') == 'message' \
            and payload.get('role') == 'user':
        parts = [
            item.get('text') for item in payload.get('content') or []
            if isinstance(item, dict) and isinstance(item.get('text'), str)
        ]
        return ''.join(parts)
    return None


class _CodexTurnWatcher:
    """Follow a rollout from a byte offset and find the turn that consumed our message."""

    def __init__(self, path, offset, message):
        self.path = path
        self.offset = offset
        self.message = message.strip()
        self.current_turn = None
        self.our_turn = None
        self.buffer = b''

    def poll(self):
        """Return ('done', text), ('aborted', reason), or None while the turn is pending."""
        try:
            with open(self.path, 'rb') as stream:
                stream.seek(self.offset)
                chunk = stream.read()
        except OSError:
            return None
        self.offset += len(chunk)
        self.buffer += chunk
        *lines, self.buffer = self.buffer.split(b'\n')
        for raw_line in lines:
            try:
                record = json.loads(raw_line.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            result = self._consume(record)
            if result:
                return result
        return None

    def _consume(self, record):
        payload = record.get('payload') or {}
        kind = payload.get('type') if record.get('type') == 'event_msg' else None
        if kind == 'task_started':
            self.current_turn = payload.get('turn_id')
            return None
        if self.our_turn is None:
            text = _message_text(record)
            if text is not None and text.strip() == self.message:
                self.our_turn = self.current_turn or '?'
            return None
        if self.our_turn != '?' and payload.get('turn_id') != self.our_turn:
            return None
        if kind == 'task_complete':
            return ('done', payload.get('last_agent_message') or '')
        if kind == 'turn_aborted':
            return ('aborted', payload.get('reason') or 'turn aborted')
        return None


def queue_codex(session_id, message, timeout=None):
    """Send one message to Codex's queue and return its completed process."""
    return subprocess.run(
        ['codex', 'queue', '--thread', session_id, '--message', message],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False,
    )


def send_codex(session_id, message, response_path, events_path=None, timeout=None, interval=0.5):
    path = sessions.codex_rollout(session_id)
    if not path:
        print('error: no Codex rollout found for session {}'.format(session_id), file=sys.stderr)
        return EXIT_NOT_FOUND
    offset = os.path.getsize(path)
    watcher = _CodexTurnWatcher(path, offset, message)
    completed = queue_codex(session_id, message)
    sys.stderr.write(completed.stderr)
    print(completed.stdout.strip())
    sys.stdout.flush()
    if completed.returncode != 0:
        print('error: codex queue exited {}'.format(completed.returncode), file=sys.stderr)
        return EXIT_DELIVERY_FAILED
    _append_message_event(events_path, 'send.queued')
    print('Waiting for session {} to take the queued message.'.format(session_id))
    sys.stdout.flush()
    deadline = time.monotonic() + timeout if timeout else None
    announced = False
    while True:
        result = watcher.poll()
        if watcher.our_turn and not announced:
            print('Session started turn {}.'.format(watcher.our_turn))
            sys.stdout.flush()
            _append_message_event(
                events_path, 'send.taken',
                turn_id=None if watcher.our_turn == '?' else watcher.our_turn,
            )
            announced = True
        if result:
            state, text = result
            if state == 'aborted':
                print('error: the session aborted the turn: {}'.format(text), file=sys.stderr)
                return EXIT_TURN_ABORTED
            if not text.strip():
                print('error: the turn finished without a final message', file=sys.stderr)
                return EXIT_EMPTY_REPLY
            _write_response(response_path, text)
            return 0
        if deadline and time.monotonic() > deadline:
            observed_state = {
                'phase': 'taken' if watcher.our_turn is not None else 'queued',
                'turn_id': None if watcher.our_turn == '?' else watcher.our_turn,
            }
            print(stop_line(observed_state))
            sys.stdout.flush()
            print('error: no reply within {} seconds'.format(timeout), file=sys.stderr)
            return EXIT_TIMEOUT
        time.sleep(interval)


def _opencode_run_flags():
    # OpenCode 2 dropped `run --attach`, `--dir`, and `--variant` (it connects with
    # `--server`, takes the directory from the process, and reads `provider/model#variant`),
    # and its `--session` creates a session that does not exist. Use the older flags only
    # where the installed CLI still lists them.
    try:
        completed = subprocess.run(
            ['opencode', 'run', '--help'], stdin=subprocess.DEVNULL, capture_output=True,
            text=True, check=False, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    text = completed.stdout + completed.stderr
    return {flag for flag in ('--attach', '--dir', '--variant')
            if re.search(r'(^|[\s,])' + re.escape(flag) + r'([\s,=]|$)', text)}


def send_opencode(session_id, message, response_path, attach, cwd, write=False,
                  model=None, effort=None, timeout=None):
    flags = _opencode_run_flags()
    server_flag = '--attach' if '--attach' in flags else '--server'
    if server_flag == '--server':
        try:
            exists = subprocess.run(
                ['opencode', 'session', 'export', session_id, '--server', attach],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                cwd=cwd or None, check=False, timeout=60,
            ).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            exists = False
        if not exists:
            print('error: OpenCode session not found on {}: {}'.format(attach, session_id),
                  file=sys.stderr)
            return EXIT_DELIVERY_FAILED
    argv = [
        'opencode', 'run', server_flag, attach, '--session', session_id,
        '--agent', 'build' if write else 'plan', '--format', 'default',
    ]
    if cwd and '--dir' in flags:
        argv.extend(('--dir', cwd))
    if model:
        if effort and '--variant' not in flags:
            model = '{}#{}'.format(model, effort)
        argv.extend(('-m', model))
    if effort and '--variant' in flags:
        argv.extend(('--variant', effort))
    elif effort and not model:
        print('error: --effort needs --model with this OpenCode version', file=sys.stderr)
        return EXIT_DELIVERY_FAILED
    argv.append(message)
    try:
        completed = subprocess.run(
            argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
            timeout=timeout, cwd=cwd or None,
        )
    except subprocess.TimeoutExpired:
        print('error: no reply within {} seconds'.format(timeout), file=sys.stderr)
        return EXIT_TIMEOUT
    sys.stderr.write(completed.stderr)
    text = ANSI_RE.sub('', completed.stdout)
    sys.stdout.write(text)
    sys.stdout.flush()
    if completed.returncode != 0:
        print('error: opencode run {} exited {}'.format(server_flag, completed.returncode), file=sys.stderr)
        return EXIT_DELIVERY_FAILED
    if not text.strip():
        print('error: the session returned no reply text', file=sys.stderr)
        return EXIT_EMPTY_REPLY
    _write_response(response_path, text.strip())
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog='outsource-job.py _send')
    parser.add_argument('--backend', required=True, choices=('codex', 'opencode'))
    parser.add_argument('--session', required=True)
    parser.add_argument('--message-file', required=True)
    parser.add_argument('--response', required=True)
    parser.add_argument('--events')
    parser.add_argument('--attach')
    parser.add_argument('--dir')
    parser.add_argument('--model')
    parser.add_argument('--effort')
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--timeout', type=float)
    args = parser.parse_args(argv)
    with open(args.message_file, 'r', encoding='utf-8') as stream:
        message = stream.read()
    if not message.strip():
        print('error: empty message', file=sys.stderr)
        return 2
    if args.backend == 'codex':
        return send_codex(
            args.session, message, args.response, events_path=args.events, timeout=args.timeout,
        )
    if not args.attach:
        print('error: --attach is required for OpenCode', file=sys.stderr)
        return 2
    return send_opencode(
        args.session, message, args.response, args.attach, args.dir,
        write=args.write, model=args.model, effort=args.effort, timeout=args.timeout,
    )
