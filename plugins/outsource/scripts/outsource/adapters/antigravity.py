# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Antigravity CLI adapter for the shared agent-outsource lifecycle."""
import json
import os

from . import Adapter, Invocation, Outcome
from .claude import EFFORTS, READ_ONLY_GIT_ENV_REMOVALS, _write_response

MAX_TASK_BYTES = 100 * 1024
_GIT_SUBCOMMANDS = ('status', 'diff', 'log', 'show', 'rev-parse', 'ls-files', 'merge-base', 'blame')
_GIT_OPTIONS = (
    '--', '--stat', '--numstat', '--shortstat', '--name-only', '--name-status', '--cached',
    '--staged', '--oneline', '-p', '--patch', '--no-color', '--short', '-s', '-b',
    '--branch', '--porcelain', '--abbrev-ref', '--verify', '--show-toplevel',
    '--is-inside-work-tree', '--all', '--graph', '--decorate', '--no-ext-diff', '--no-textconv',
    '--check', '--summary', '--word-diff', '--merges', '--no-merges', '--first-parent',
    '--reverse', '--follow', '--others', '--exclude-standard', '--modified', '--deleted', '-w', '-M',
)
_GIT_OPTION_PATTERNS = (
    '-n[0-9]*', '-[0-9]+', '-U[0-9]+', '--unified=[0-9]+', '--max-count=[0-9]+',
    '--stat=[0-9,]+', '--diff-filter=[ACDMRTUXB]+', '--(since|until)=[0-9A-Za-z.:-]+',
)
# Go's \s covers fewer whitespace characters than Python's, so include the rest explicitly.
_GIT_ARGUMENT_EXCLUSIONS = (
    r'\s\v\x1c-\x1f\x85\xa0'
    '\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000'
    r""";|&<>$`'"(){}\[\]\\*?!#"""
)
_GIT_PLAIN_ARGUMENT = f'[^{_GIT_ARGUMENT_EXCLUSIONS}-][^{_GIT_ARGUMENT_EXCLUSIONS}]*'
_GIT_TOKEN = '|'.join((*_GIT_OPTIONS, *_GIT_OPTION_PATTERNS, _GIT_PLAIN_ARGUMENT))
READ_ONLY_GIT = (
    f'command(regex:^git ({"|".join(_GIT_SUBCOMMANDS)})( ({_GIT_TOKEN}))*$)',
    'command(regex:^git branch --show-current$)',
)
# A-D9 probes found that command deny rules had no effect against a matching allow.
READ_ONLY_GIT_DENY = ('write_file(*)',)  # A-D8 verified this blocks plan-mode writes in scratch.
# Stream-json event shapes observed in agy 1.5.25; unknown event types are tolerated.
EVENT_SHAPES = {
    'init': 'conversation_id; init.model, cwd, tools, permission_mode',
    'step_update': 'step_update.conversation_id, step_index, state, step_type, text_delta, tool_name, tool_info.error',
    'result': 'result.conversation_id, status, response, duration_seconds, num_turns, usage, denied_actions, finished_reason, error',
}
_EXPECTED = '_antigravity_expected_session_id'
_DIAGNOSTICS = '_antigravity_diagnostics_written'


def _identity(payload):
    if not isinstance(payload, dict):
        return None
    kind = payload.get('event')
    source = payload if kind == 'init' else payload.get(kind) if kind in ('step_update', 'result') else None
    value = source.get('conversation_id') if isinstance(source, dict) else None
    return value if isinstance(value, str) and value else None


def _scan(artifacts):
    scan = {'ids': [], 'init': None, 'results': [], 'hard_denials': [],
            'malformed': [], 'truncated': False, 'lines': 0}
    try:
        stream = open(artifacts['stdout'], 'rb')
    except (OSError, KeyError):
        return scan
    with stream:
        for number, line in enumerate(stream, 1):
            complete = line.endswith(b'\n')
            if not complete:
                scan['truncated'] = True
            try:
                payload = json.loads(line.decode('utf-8'))
            except (UnicodeDecodeError, ValueError) as exc:
                if complete:
                    scan['malformed'].append((number, str(exc)))
                continue
            identity = _identity(payload)
            if identity:
                scan['ids'].append(identity)
            if not complete:
                continue
            scan['lines'] += 1
            if not isinstance(payload, dict) or not isinstance(payload.get('event'), str) or not payload['event']:
                scan['malformed'].append((number, 'event has no string event type'))
                continue
            kind = payload['event']
            if kind == 'init':
                if not identity:
                    scan['malformed'].append((number, 'init has no conversation_id'))
                elif scan['init'] is None:
                    scan['init'] = identity
            elif kind in ('step_update', 'result'):
                body = payload.get(kind)
                if not isinstance(body, dict):
                    scan['malformed'].append((number, '{} is not an object'.format(kind)))
                    continue
                if 'conversation_id' in body and not identity:
                    scan['malformed'].append((number, '{} has invalid conversation_id'.format(kind)))
                if kind == 'result':
                    if not identity or not isinstance(body.get('status'), str):
                        scan['malformed'].append((number, 'result lacks conversation_id or status'))
                    if body.get('response') is not None and not isinstance(body['response'], str):
                        scan['malformed'].append((number, 'result response is not a string'))
                    if body.get('denied_actions') is not None and not isinstance(body['denied_actions'], list):
                        scan['malformed'].append((number, 'denied_actions is not a list'))
                    if body.get('finished_reason') is not None and not isinstance(body['finished_reason'], str):
                        scan['malformed'].append((number, 'finished_reason is not a string'))
                    scan['results'].append(body)
                elif body.get('step_type') == 'tool' and body.get('state') == 'ERROR':
                    info = body.get('tool_info')
                    error = info.get('error') if isinstance(info, dict) else None
                    message = error.get('message') if isinstance(error, dict) else None
                    if isinstance(message, str) and 'permission check failed' in message:
                        scan['hard_denials'].append(message)
    return scan


def _expected(artifacts, scan):
    expected = artifacts.get(_EXPECTED)
    if expected:
        return expected
    try:
        with open(artifacts['invocation'], encoding='utf-8') as stream:
            argv = json.load(stream)['argv']
        if '--conversation' in argv:
            return argv[argv.index('--conversation') + 1]
    except (OSError, KeyError, ValueError, TypeError, IndexError):
        pass
    return scan['init']


def _diagnose(artifacts, scan):
    lines = ['malformed Antigravity stream-json event on line {}: {}'.format(n, reason)
             for n, reason in scan['malformed']]
    for result in scan['results']:
        if result.get('denied_actions'):
            lines.append('Antigravity denied actions: {}'.format(json.dumps(result['denied_actions'])))
    lines.extend('Antigravity denied tool action: {}'.format(message) for message in scan['hard_denials'])
    path = artifacts.get('stderr')
    if lines and path and not artifacts.get(_DIAGNOSTICS):
        artifacts[_DIAGNOSTICS] = True
        try:
            with open(path, 'a', encoding='utf-8') as stream:
                stream.write('\n'.join(lines) + '\n')
        except OSError:
            pass


class AntigravityAdapter(Adapter):
    name = 'antigravity'

    def validate(self, options):
        if options.get('mode') == 'send':
            raise ValueError('Antigravity has no command for messaging a running session; use resume --session for a closed session')
        if options.get('gateway'):
            raise ValueError('OpenCode-only flags --zen and --go cannot be used with --backend antigravity')
        if options.get('route') not in (None, 'sub', 'api'):
            raise ValueError('Antigravity route must be sub or api')
        if options.get('effort') is not None and options['effort'] not in EFFORTS:
            raise ValueError('Antigravity effort must be one of: {}'.format(', '.join(EFFORTS)))
        return dict(options)

    def resolve_launch(self, options):
        resolved = dict(options)
        resolved['route_defaulted'] = not bool(resolved.get('route'))
        resolved['route'] = resolved.get('route') or 'sub'
        if resolved['route'] == 'api' and not os.environ.get('GEMINI_API_KEY'):
            raise ValueError('--route api requires GEMINI_API_KEY for Antigravity')
        return resolved

    def prepare(self, job, artifacts, resume_session_id=None):
        self.validate(job.get('options') or {})
        route = job.get('route')
        if route not in ('sub', 'api'):
            raise ValueError('Antigravity job has no resolved billing route')
        if route == 'api' and not os.environ.get('GEMINI_API_KEY'):
            raise ValueError('--route api requires GEMINI_API_KEY for Antigravity')
        with open(artifacts['task'], encoding='utf-8') as stream:
            task = stream.read()
        if len(task.encode('utf-8')) > MAX_TASK_BYTES:
            raise ValueError('Antigravity task exceeds 100 KiB UTF-8 limit')
        argv = ['agy', '--output-format', 'stream-json']
        for flag in ('model', 'effort'):
            if job.get(flag):
                argv.extend(('--' + flag, job[flag]))
        argv.extend(('--mode', 'accept-edits' if job.get('write') else 'plan'))
        env_overrides = {}
        if not job.get('write'):
            settings = {'permissions': {'allow': READ_ONLY_GIT, 'deny': READ_ONLY_GIT_DENY}}
            argv.extend(('--settings', json.dumps(settings)))
            temp_dir = os.path.join(artifacts['dir'], 'tmp')
            os.makedirs(temp_dir, mode=0o700, exist_ok=True)
            os.chmod(temp_dir, 0o700)
            env_overrides = dict.fromkeys(('TMPDIR', 'TMP', 'TEMP'), temp_dir)
        if resume_session_id:
            artifacts[_EXPECTED] = resume_session_id
            argv.extend(('--conversation', resume_session_id))
        argv.append('--print=' + task)
        removed = ('AGY_ADC_AUTH',)
        if route == 'sub':
            removed += ('GEMINI_API_KEY', 'GOOGLE_API_KEY')
        if not job.get('write'):
            removed += READ_ONLY_GIT_ENV_REMOVALS
        return Invocation(argv, job['cwd'], env_overrides, None, removed)

    def observe_session(self, artifacts):
        scan = _scan(artifacts)
        expected = _expected(artifacts, scan)
        if expected and scan['ids'] and all(value == expected for value in scan['ids']):
            return expected
        return None

    def has_conflicting_session_identity(self, artifacts):
        scan = _scan(artifacts)
        expected = _expected(artifacts, scan)
        return bool(expected and any(value != expected for value in scan['ids']))

    def classify(self, exit_info, artifacts, attempt_result=None, attempt_history=None):
        scan = _scan(artifacts)
        _diagnose(artifacts, scan)
        expected = _expected(artifacts, scan)
        if exit_info.spawn_error:
            return Outcome('failed', 'startup', None, False)
        if expected and any(value != expected for value in scan['ids']):
            return Outcome('failed', 'session_identity_mismatch', None, False, clear_session_id=True)
        session = expected if expected and scan['ids'] else None
        results = scan['results']
        written = False
        if len(results) == 1 and isinstance(results[0].get('response'), str) and results[0]['response']:
            ok, written = _write_response(artifacts.get('response'), results[0]['response'])
            if not ok:
                return Outcome('failed', 'response_write_failed', session, False)
        if exit_info.exit_signal is not None:
            return Outcome('failed', 'signal_{}'.format(exit_info.exit_signal), session, written)
        if exit_info.exit_code == 3:
            return Outcome('failed', 'agent_error', session, written)
        if exit_info.exit_code != 0:
            return Outcome('failed', 'exit_{}'.format(exit_info.exit_code), session, written)
        if scan['truncated']:
            return Outcome('failed', 'truncated_stream', session, written)
        if scan['malformed']:
            return Outcome('failed', 'malformed_stream', session, written)
        if not scan['lines']:
            return Outcome('failed', 'startup', session, written)
        if not session:
            return Outcome('failed', 'missing_session_identity', None, written)
        if len(results) != 1:
            return Outcome('failed', 'missing_terminal_event' if not results else 'multiple_results', session, written)
        result = results[0]
        if result.get('denied_actions'):
            return Outcome('failed', 'permission_denied', session, written)
        if result.get('finished_reason') is not None:
            return Outcome('failed', 'finished_{}'.format(result['finished_reason']), session, written)
        if result['status'] != 'SUCCESS':
            return Outcome('failed', 'error_status', session, written)
        if not written:
            return Outcome('failed', 'empty_response', session, False)
        return Outcome('done', None, session, True)
