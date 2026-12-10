# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line interface for the shared agent-outsource lifecycle."""

import argparse
import datetime
import fcntl
import json
import os
import subprocess
import sys
import time

from . import store as store_module
from . import lifecycle
from .adapters import get_adapter, is_send_job
from . import sessions as sessions_module


WAIT_CODES = {
    'done': 0, 'failed': 2, 'cancelled': 3, 'crashed': 4,
    'ownership_unresolved': 6,
}


class _WaitArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, '{}: error: {}\n'.format(self.prog, message))


def _arg_parser(prog, description):
    parser_type = _WaitArgumentParser if prog.endswith(' wait') else argparse.ArgumentParser
    return parser_type(prog=prog, description=description, allow_abbrev=False)


def _current_conversation():
    host = lifecycle._host()
    conversation_id = lifecycle._conversation_id(host)
    return host, conversation_id, lifecycle._conversation_key(host, conversation_id)


def _canonical_workspace(target_dir):
    real_target = os.path.realpath(os.path.abspath(target_dir))
    try:
        top = subprocess.check_output(
            ['git', '-C', real_target, 'rev-parse', '--show-toplevel'],
            stderr=subprocess.DEVNULL, text=True,
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        top = real_target
    return os.path.realpath(top)


def _service_tier(value, backend):
    if value is not None:
        if backend != 'codex':
            raise ValueError('--service-tier is supported only with --backend codex')
        if not value.strip():
            raise ValueError('--service-tier must not be empty')
    return value


def _network(requested, backend, write):
    if requested:
        if backend != 'codex':
            raise ValueError('--network is supported only with --backend codex')
        if not write:
            raise ValueError('--network requires --write; the Codex read-only sandbox has no network access')
    return bool(requested)


def _read_task(args):
    sources = int(bool(getattr(args, 'stdin', False))) + int(bool(getattr(args, 'task_file', None)))
    words = getattr(args, 'task_words', [])
    if words:
        sources += 1
    if sources != 1:
        raise ValueError('pass task text in exactly one way: positional text, --task-file, or --stdin')
    if args.stdin:
        task = sys.stdin.read()
    elif args.task_file:
        try:
            with open(args.task_file, 'r', encoding='utf-8') as stream:
                task = stream.read()
        except OSError as exc:
            raise ValueError('cannot read --task-file {}: {}'.format(args.task_file, exc))
    else:
        task = ' '.join(words)
    if not task.strip():
        raise ValueError('task text is empty')
    return task


def _collection_command(state_root, job_id, operation, host=None):
    return lifecycle.collection_command(state_root, job_id, operation, host=host)


def _emit_handoff(job_id, job, state_root, inline=False):
    wait_command = _collection_command(state_root, job_id, 'wait', host=job.get('host'))
    result_command = _collection_command(state_root, job_id, 'result')
    cancel_command = _collection_command(state_root, job_id, 'cancel')
    route_text = job.get('route') or '(none)'
    if (job.get('options') or {}).get('route_defaulted') is True:
        route_text = '{} (default)'.format(route_text)
    sys.stderr.write(
        '[outsource] launched {}: {} (backend={}, route={})\n'.format(
            'inline' if inline else 'detached', job_id, job.get('backend'), route_text,
        )
        + '[outsource] state root: {}\n'.format(state_root)
        + '[outsource] wait: {}\n'.format(wait_command)
        + '[outsource] result: {}\n'.format(result_command)
        + '[outsource] cancel: {}\n'.format(cancel_command)
    )
    service_tier = (job.get('options') or {}).get('service_tier')
    if service_tier is not None:
        sys.stderr.write('[outsource] requested Codex service tier: {}\n'.format(service_tier))
    if (job.get('options') or {}).get('network'):
        sys.stderr.write('[outsource] Codex sandbox network access: enabled\n')
    options = job.get('options') or {}
    if job.get('backend') == 'codex' and options.get('external_session'):
        sandbox = 'workspace-write' if options.get('write') else 'read-only'
        sys.stderr.write(
            '[outsource] Codex sandbox: {}; approval_policy: never\n'.format(sandbox)
        )
    if inline:
        sys.stderr.write(
            '[outsource] Inline collection is in progress. If interrupted, recover this '
            'job with the exact wait, result, and cancel commands above.\n'
        )
    elif job.get('host') == 'claude':
        sys.stderr.write(
            '[outsource] Claude: start the wait command as a BACKGROUND Bash call '
            '(run_in_background, no timeout) from this conversation. The waiter records '
            'local completion; {}. If that waiter is absent after a session restart, '
            'use the manual commands above.\n'.format(
                lifecycle.host_waiter_config('claude')['reinvocation_note'],
            )
        )
    elif job.get('host') == 'antigravity':
        sys.stderr.write(
            '[outsource] Antigravity: start the printed wait command with run_command and '
            'a short WaitMsBeforeAsync (for example 500) so it runs in the background. '
            'Antigravity resumes the conversation when it exits. The waiter records local '
            'completion; {}. If that waiter is absent after a session restart, use the '
            'manual commands above.\n'.format(
                lifecycle.host_waiter_config('antigravity')['reinvocation_note'],
            )
        )
    elif job.get('host') == 'opencode':
        sys.stderr.write(
            '[outsource] OpenCode: start the printed wait command with the shell tool '
            'using background: true. OpenCode resumes the session when it exits. The waiter '
            'records local completion; {}. If that waiter is absent after a session restart, '
            'use the manual commands above.\n'.format(
                lifecycle.host_waiter_config('opencode')['reinvocation_note'],
            )
        )
    elif job.get('host') == 'codex':
        sys.stderr.write(
            '[outsource] Codex: a queue notification is attempted when eligible; use '
            'the manual commands above if it is absent or fails.\n'
        )
    if job.get('backend') == 'codex' and is_send_job(job):
        session_activity = _codex_session_activity(job.get('backend_session_id'))
        sys.stderr.write('[outsource] session: {}\n'.format(_format_session_activity(session_activity)))
        if not inline:
            status_command = _collection_command(state_root, job_id, 'status')
            pickup_command = _collection_command(state_root, job_id, 'wait') + ' --timeout 60'
            sys.stderr.write(
                '[outsource] status: {}\n'.format(status_command)
                + '[outsource] pickup check: {}\n'.format(pickup_command)
                + '[outsource] Codex send: Run the pickup check once (Claude: as a second background Bash call); it exits 5 while the job runs. Then run status and report the observed Message phase. Report pickup only when the message is taken.\n'
            )


def _job_fields(options, parent=None):
    host, conversation_id, conversation_key = _current_conversation()
    now = store_module.now_utc()
    fields = {
        'host': host,
        'host_conversation_id': conversation_id,
        'host_conversation_key': conversation_key,
        'backend': options['backend'],
        'route': options.get('route'),
        'gateway': options.get('gateway'),
        'workspace': options['workspace'],
        'cwd': options['cwd'],
        'label': options.get('label'),
        'model': options.get('model'),
        'effort': options.get('effort'),
        'write': bool(options.get('write')),
        'parent_job_id': options.get('parent_job_id'),
        'backend_session_id': options.get('backend_session_id'),
        'created_at': now,
        'updated_at': now,
        'options': options,
    }
    if parent:
        fields['backend'] = parent['backend']
    return fields


def _run_wait(job_id, db, inline=False, timeout=None, interval=0.25):
    try:
        job = lifecycle.wait_for_job(db, job_id, timeout=timeout, interval=interval)
    except KeyboardInterrupt:
        requested = lifecycle.request_cancel(db, job_id)
        if not requested:
            print('error: unknown job id: {}'.format(job_id), file=sys.stderr)
            return 1
        if requested['state'] in lifecycle.TERMINAL:
            job = requested
        else:
            job = lifecycle.wait_for_job(db, job_id, timeout=7.0, interval=0.1)
        if job == 'timeout' or not job or job['state'] not in lifecycle.TERMINAL:
            print('Cancellation was requested but is not confirmed; job id: {}'.format(job_id), file=sys.stderr)
            return 6
    if not job:
        print('error: unknown job id: {}'.format(job_id), file=sys.stderr)
        return 1
    if job == 'timeout':
        print('Job {} is still running (wait timed out).'.format(job_id))
        return 5
    if inline:
        _print_result(job, 'stdout')
        if job.get('stderr_path'):
            _copy_artifact(job['stderr_path'], sys.stderr.buffer, ignore_missing=True)
    if job['state'] == 'done':
        if not inline:
            print('Job {} completed.'.format(job_id))
        return 0
    if not inline:
        print('Job {} ended with state {}{}.'.format(
            job_id, job['state'],
            ' ({})'.format(job.get('failure_reason')) if job.get('failure_reason') else '',
        ))
    else:
        print('Job {} ended with state {}{}.'.format(
            job_id, job['state'],
            ' ({})'.format(job.get('failure_reason')) if job.get('failure_reason') else '',
        ), file=sys.stderr)
    return WAIT_CODES.get(job['state'], 1)


def cmd_run(raw_args):
    parser = _arg_parser('outsource-job.py run', 'Launch a detached OpenCode, Codex, Claude, or Antigravity adapter job.')
    parser.add_argument('--backend', required=True, choices=('opencode', 'codex', 'claude', 'antigravity'))
    parser.add_argument('--route', choices=('sub', 'api'))
    parser.add_argument('--zen', action='store_true')
    parser.add_argument('--go', action='store_true')
    parser.add_argument('--wait', action='store_true')
    parser.add_argument('--background', action='store_true')
    task_group = parser.add_mutually_exclusive_group()
    task_group.add_argument('--stdin', action='store_true')
    task_group.add_argument('--task-file')
    parser.add_argument('--dir', default=os.getcwd())
    parser.add_argument('--label')
    parser.add_argument('--model')
    parser.add_argument('--effort')
    parser.add_argument('--service-tier')
    parser.add_argument('--network', action='store_true')
    parser.add_argument('--write', action='store_true')
    parser.add_argument('task_words', nargs='*')
    args = parser.parse_args(raw_args)
    if args.wait and args.background:
        raise ValueError('choose only one of --wait or --background')
    service_tier = _service_tier(args.service_tier, args.backend)
    network = _network(args.network, args.backend, args.write)
    if args.backend == 'codex' and (args.route or args.zen or args.go):
        raise ValueError('OpenCode-only flags --route, --zen, and --go cannot be used with --backend codex')
    if args.backend in ('claude', 'antigravity') and (args.zen or args.go):
        raise ValueError('OpenCode-only flags --zen and --go cannot be used with --backend {}'.format(args.backend))
    if args.zen and args.go:
        raise ValueError('choose only one of --zen or --go')
    gateway = 'go' if args.go else ('zen' if args.zen else None)
    adapter = get_adapter(args.backend)
    task_text = _read_task(args)
    target_dir = os.path.realpath(os.path.abspath(args.dir))
    if not os.path.isdir(target_dir):
        raise ValueError('working directory does not exist: {}'.format(args.dir))
    options = {
        'backend': args.backend,
        'route': args.route,
        'gateway': gateway,
        'cwd': target_dir,
        'workspace': _canonical_workspace(target_dir),
        'label': args.label,
        'model': args.model,
        'effort': args.effort,
        'service_tier': service_tier,
        'network': network,
        'write': args.write,
        'title': _session_title(args.label, task_text) if args.backend == 'opencode' else None,
    }
    options = adapter.validate(options)
    options = adapter.resolve_launch(options)
    root = lifecycle._ensure_state_root(lifecycle._resolve_state_root())
    job = _job_fields(options)
    job_id = _launch_job(root, job, task_text)
    _emit_handoff(job_id, job, root, inline=args.wait)
    if args.wait:
        db = store_module.Store(root)
        return _run_wait(job_id, db, inline=True)
    print(job_id)
    return 0


def _session_title(label, task_text):
    base = (label or '').strip()
    if not base:
        base = next((line.strip() for line in task_text.splitlines() if line.strip()), 'OpenCode task')
    # The job UUID is added after allocation by the wrapper's title policy below.
    return base[:64]


def cmd_resume(raw_args):
    if '--session' in raw_args or any(arg.startswith('--session=') for arg in raw_args):
        return cmd_resume_external(raw_args)
    parser = _arg_parser('outsource-job.py resume', 'Continue the exact backend session recorded by a parent job.')
    parser.add_argument('parent_id')
    task_group = parser.add_mutually_exclusive_group()
    task_group.add_argument('--stdin', action='store_true')
    task_group.add_argument('--task-file')
    parser.add_argument('--label')
    parser.add_argument('--model')
    parser.add_argument('--effort')
    parser.add_argument('--service-tier')
    parser.add_argument('--network', action='store_true')
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--wait', action='store_true')
    parser.add_argument('--background', action='store_true')
    parser.add_argument('task_words', nargs='*')
    args = parser.parse_args(raw_args)
    if args.wait and args.background:
        raise ValueError('choose only one of --wait or --background')
    task_text = _read_task(args)
    root = lifecycle._ensure_state_root(lifecycle._resolve_state_root())
    db = store_module.Store(root)
    parent = lifecycle.reconcile_job(db, args.parent_id)
    if not parent:
        raise ValueError(
            'unknown parent job id: {} (to continue a session agent-outsource did not start, '
            'use resume --session ID --backend BACKEND)'.format(args.parent_id)
        )
    if is_send_job(parent):
        raise ValueError(
            'parent job {} delivered a message to a live session; use send again '
            'instead of resuming it headlessly'.format(args.parent_id)
        )
    if parent['state'] in ('created', 'launching', 'running', 'ownership_unresolved'):
        raise ValueError('cannot resume active parent job {} (status: {})'.format(args.parent_id, parent['state']))
    failure_component = (parent.get('failure_reason') or '').split(';', 1)[0].strip()
    if failure_component == 'ambiguous_session_identity':
        raise ValueError(
            'cannot resume parent job {} with ambiguous backend session identity'.format(
                args.parent_id,
            ),
        )
    adapter = get_adapter(parent['backend'])
    if adapter.has_conflicting_session_identity(lifecycle._job_artifacts(parent)):
        raise ValueError(
            'cannot resume parent job {} with ambiguous backend session identity'.format(
                args.parent_id,
            ),
        )
    session_id = parent.get('backend_session_id')
    if not session_id:
        raise ValueError('parent job {} has no recorded backend session id'.format(args.parent_id))
    target_dir = parent.get('cwd')
    workspace = parent.get('workspace') or target_dir
    if not target_dir or not os.path.isdir(target_dir) or not workspace or not os.path.isdir(workspace):
        raise ValueError('parent job workspace is missing: {}'.format(workspace or target_dir or '(unknown)'))
    options = {
        'backend': parent['backend'], 'route': parent.get('route'),
        'gateway': parent.get('gateway'), 'cwd': target_dir, 'workspace': workspace,
        'label': args.label or 'resume {}'.format(args.parent_id),
        'model': args.model if args.model is not None else parent.get('model'),
        'effort': args.effort if args.effort is not None else parent.get('effort'),
        'service_tier': _service_tier(
            args.service_tier if args.service_tier is not None
            else (parent.get('options') or {}).get('service_tier'), parent['backend'],
        ),
        'network': _network(args.network, parent['backend'], args.write),
        'write': args.write, 'parent_job_id': args.parent_id,
        'backend_session_id': session_id,
        'title': None,
    }
    options = adapter.validate(options)
    job = _job_fields(options, parent=parent)
    job_id = _launch_job(root, job, task_text)
    _emit_handoff(job_id, job, root, inline=args.wait)
    if args.wait:
        return _run_wait(job_id, db, inline=True)
    print(job_id)
    return 0


def _task_parser(prog, description):
    parser = _arg_parser(prog, description)
    task_group = parser.add_mutually_exclusive_group()
    task_group.add_argument('--stdin', action='store_true')
    task_group.add_argument('--task-file')
    parser.add_argument('--label')
    parser.add_argument('--model')
    parser.add_argument('--effort')
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--wait', action='store_true')
    parser.add_argument('--background', action='store_true')
    parser.add_argument('task_words', nargs='*')
    return parser


def _claim_refusal_detail(state_root, error):
    """Add holder status and recovery commands after the launch transaction closes."""
    db = store_module.Store(state_root)
    holder = db.get_job(error.holder_id) if error.holder_id else None
    if not holder:
        return str(error)

    options = holder.get('options') or {}
    if is_send_job(holder):
        mode = 'send'
    elif holder.get('parent_job_id') or options.get('external_session'):
        mode = 'resume'
    else:
        mode = 'run'
    started = holder.get('supervisor_started_at')
    time_label = 'started' if started else 'created'
    time_value = started or holder.get('created_at') or '(unknown)'
    lines = [
        '{} (mode={}, state={}, {}={})'.format(
            str(error), mode, holder.get('state') or '(unknown)', time_label, time_value,
        ),
    ]
    if holder.get('backend') == 'codex' and is_send_job(holder):
        phase = _codex_send_message(holder)['phase']
        lines.append('Message: {}'.format(phase))
        if phase != 'unavailable' and holder.get('state') == 'running':
            lines.append('Send a correction with send --follow-up {}'.format(holder['id']))
    lines.extend((
        'Status: {}'.format(_collection_command(state_root, holder['id'], 'status')),
        'Cancel: {}'.format(_collection_command(state_root, holder['id'], 'cancel')),
    ))
    return '\n'.join(lines)


def _launch_job(root, job, task_text):
    if job.get('backend') == 'antigravity':
        if len(task_text.encode('utf-8')) > 100 * 1024:
            raise ValueError('Antigravity task exceeds 100 KiB UTF-8 limit')
        if job.get('route') == 'api' and not os.environ.get('GEMINI_API_KEY'):
            raise ValueError('--route api requires GEMINI_API_KEY for Antigravity')
    try:
        return lifecycle.launch(root, job, task_text)
    except lifecycle.SessionClaimedError as exc:
        raise ValueError(_claim_refusal_detail(root, exc)) from exc


def _launch_and_handoff(root, job, task_text, wait):
    job_id = _launch_job(root, job, task_text)
    _emit_handoff(job_id, job, root, inline=wait)
    if wait:
        return _run_wait(job_id, store_module.Store(root), inline=True)
    print(job_id)
    return 0


def cmd_resume_external(raw_args):
    parser = _task_parser(
        'outsource-job.py resume --session',
        'Continue, headlessly, a backend session that agent-outsource did not start.',
    )
    parser.add_argument('--session', required=True)
    parser.add_argument('--backend', required=True, choices=('opencode', 'codex', 'claude', 'antigravity'))
    parser.add_argument('--route', choices=('sub', 'api'))
    parser.add_argument('--zen', action='store_true')
    parser.add_argument('--go', action='store_true')
    parser.add_argument('--dir')
    parser.add_argument('--service-tier')
    parser.add_argument('--network', action='store_true')
    args = parser.parse_args(raw_args)
    if args.wait and args.background:
        raise ValueError('choose only one of --wait or --background')
    service_tier = _service_tier(args.service_tier, args.backend)
    network = _network(args.network, args.backend, args.write)
    if args.backend != 'opencode' and (args.zen or args.go):
        raise ValueError('OpenCode-only flags --zen and --go cannot be used with --backend {}'.format(args.backend))
    if args.backend == 'codex' and args.route:
        raise ValueError('--route cannot be used with --backend codex')
    if args.zen and args.go:
        raise ValueError('choose only one of --zen or --go')
    session_id = args.session.strip()
    if not session_id:
        raise ValueError('--session needs a session id')
    sessions_module.check_resumable(args.backend, session_id)
    target_dir = args.dir or sessions_module.external_session_cwd(args.backend, session_id) or os.getcwd()
    target_dir = os.path.realpath(os.path.abspath(target_dir))
    if not os.path.isdir(target_dir):
        raise ValueError('working directory does not exist: {}'.format(target_dir))
    task_text = _read_task(args)
    adapter = get_adapter(args.backend)
    options = {
        'backend': args.backend, 'route': args.route,
        'gateway': 'go' if args.go else ('zen' if args.zen else None),
        'cwd': target_dir, 'workspace': _canonical_workspace(target_dir),
        'label': args.label or 'resume session {}'.format(session_id),
        'model': args.model, 'effort': args.effort, 'write': args.write,
        'service_tier': service_tier, 'network': network,
        'backend_session_id': session_id, 'external_session': True, 'title': None,
    }
    options = adapter.validate(options)
    options = adapter.resolve_launch(options)
    root = lifecycle._ensure_state_root(lifecycle._resolve_state_root())
    return _launch_and_handoff(root, _job_fields(options), task_text, args.wait)


def _send_follow_up(root, job_id, task_text):
    from . import send as send_module
    db = store_module.Store(root)
    lifecycle.reconcile_job(db, job_id)
    # A terminal transition may release the claim during queueing. Hold the launch lock until the queue command exits so a replacement cannot enter ahead of this correction.
    prep_fd = lifecycle._lock_file(lifecycle._preparation_lock(root))
    if prep_fd is None:
        raise store_module.StorageError('could not acquire preparation lock')
    try:
        job = db.get_job(job_id)
        if not job:
            raise ValueError('unknown follow-up job id: {}'.format(job_id))
        if job.get('backend') != 'codex' or not is_send_job(job):
            raise ValueError('--follow-up requires a running Codex send job')
        state = job['state']
        if state in lifecycle.TERMINAL:
            raise ValueError(
                'Codex send job {} is {}; use plain send --session {} --backend codex '
                'to start a new message'.format(
                    job_id, state, job.get('backend_session_id') or '(unknown)',
                ),
            )
        if state == 'ownership_unresolved':
            raise ValueError(
                'Cannot send a follow-up for job {} while its ownership is unresolved.'
                '\nStatus: {}'.format(job_id, _collection_command(root, job_id, 'status')),
            )
        phase = _codex_send_message(job)['phase']
        if phase == 'unavailable' and (
            not (job.get('options') or {}).get('message_events')
            or job.get('prune_state') == 'pruned'
        ):
            raise ValueError(
                'Cannot send a follow-up for job {} because its message events are unavailable.'
                '\nStatus: {}\nCancel: {}'.format(
                    job_id, _collection_command(root, job_id, 'status'),
                    _collection_command(root, job_id, 'cancel'),
                ),
            )
        if state != 'running' or phase not in ('queued', 'taken'):
            raise ValueError(
                'queue acceptance is unconfirmed for the original message of job {}; '
                'retry in a few seconds'.format(job_id),
            )
        try:
            completed = send_module.queue_codex(
                job['backend_session_id'], task_text, timeout=lifecycle.CODEX_QUEUE_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            print('error: codex queue timed out. ' + send_module.stop_line(None), file=sys.stderr)
            return 3
        except OSError as exc:
            print('error: codex queue could not start: {}'.format(exc), file=sys.stderr)
            return 3
    finally:
        os.close(prep_fd)
    sys.stderr.write(completed.stderr)
    if completed.returncode != 0:
        print('error: codex queue exited {}'.format(completed.returncode), file=sys.stderr)
        return 3
    sys.stdout.write(completed.stdout)
    sys.stdout.flush()
    return 0


def cmd_send(raw_args):
    parser = _task_parser(
        'outsource-job.py send',
        'Deliver a message to a live backend session and capture its reply.',
    )
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument('--session')
    destination.add_argument('--follow-up', metavar='JOB')
    parser.add_argument('--backend', choices=('opencode', 'codex', 'claude', 'antigravity'))
    parser.add_argument('--attach')
    parser.add_argument('--dir')
    parser.add_argument('--reply-timeout', type=float)
    args = parser.parse_args(raw_args)

    if args.follow_up is not None:
        refused_flags = []
        for flag, present in (
            ('--attach', args.attach is not None),
            ('--model', args.model is not None),
            ('--effort', args.effort is not None),
            ('--write', args.write),
            ('--reply-timeout', args.reply_timeout is not None),
            ('--wait', args.wait),
            ('--background', args.background),
        ):
            if present:
                refused_flags.append(flag)
        if refused_flags:
            raise ValueError(
                '{} cannot be used with --follow-up'.format(', '.join(refused_flags)),
            )
        if args.backend and args.backend != 'codex':
            raise ValueError('--follow-up supports only --backend codex')
        task_text = _read_task(args)
        root = lifecycle._ensure_state_root(lifecycle._resolve_state_root())
        return _send_follow_up(root, args.follow_up, task_text)

    if not args.backend:
        raise ValueError('--backend is required for ordinary sends')
    if args.wait and args.background:
        raise ValueError('choose only one of --wait or --background')
    if args.backend == 'codex':
        if args.attach:
            raise ValueError('--attach applies only to --backend opencode')
        if args.model or args.effort or args.write:
            raise ValueError(
                'a queued Codex message runs with the live session\'s own model and permissions; '
                '--model, --effort, and --write do not apply'
            )
    session_id = args.session.strip()
    if not session_id:
        raise ValueError('--session needs a session id')
    if args.backend == 'codex' and not sessions_module.codex_rollout(session_id):
        raise ValueError('no Codex rollout found for session {}'.format(session_id))
    if args.reply_timeout is not None and args.reply_timeout <= 0:
        raise ValueError('--reply-timeout must be positive')
    session_dir = None
    if args.dir:
        session_dir = os.path.realpath(os.path.abspath(args.dir))
    target_dir = session_dir or sessions_module.external_session_cwd(args.backend, session_id) or os.getcwd()
    if not os.path.isdir(target_dir):
        target_dir = os.getcwd()
    target_dir = os.path.realpath(target_dir)
    task_text = _read_task(args)
    adapter = get_adapter(args.backend)
    options = {
        'backend': args.backend, 'route': None, 'gateway': None,
        'cwd': target_dir, 'workspace': _canonical_workspace(target_dir),
        'label': args.label or 'send {}'.format(session_id),
        'model': args.model, 'effort': args.effort, 'write': args.write,
        'backend_session_id': session_id, 'mode': 'send', 'attach': args.attach,
        'session_dir': session_dir, 'reply_timeout': args.reply_timeout, 'title': None,
    }
    if args.backend == 'codex':
        options['message_events'] = True
    options = adapter.validate(options)
    root = lifecycle._ensure_state_root(lifecycle._resolve_state_root())
    return _launch_and_handoff(root, _job_fields(options), task_text, args.wait)


def _iso_timestamp(timestamp):
    if timestamp is None:
        return None
    return datetime.datetime.fromtimestamp(timestamp, tz=datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _codex_session_activity(session_id):
    path = sessions_module.codex_rollout(session_id) if session_id else None
    return sessions_module.codex_activity(path) if path else None


def _timestamp_age(timestamp):
    if not timestamp:
        return None
    try:
        if isinstance(timestamp, str):
            parsed = datetime.datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            seconds = max(0, int(datetime.datetime.now(datetime.timezone.utc).timestamp() - parsed.timestamp()))
        else:
            seconds = max(0, int(datetime.datetime.now(datetime.timezone.utc).timestamp() - float(timestamp)))
    except (TypeError, ValueError, OverflowError):
        return None
    if seconds < 60:
        return '{} s'.format(seconds)
    if seconds < 3600:
        return '{} min'.format(seconds // 60)
    if seconds < 86400:
        return '{} h {} min'.format(seconds // 3600, (seconds % 3600) // 60)
    return '{} d {} h'.format(seconds // 86400, (seconds % 86400) // 3600)


def _format_session_activity(activity):
    if not activity or activity.get('mtime') is None:
        return 'activity unknown'
    state = activity.get('state')
    event = activity.get('event')
    if state == 'idle' and event:
        description = 'idle after {}'.format(event)
    elif state == 'busy':
        description = 'turn in progress'
    else:
        description = 'activity unknown'
    age = _timestamp_age(activity.get('mtime'))
    if state == 'idle':
        last_write = _iso_timestamp(activity['mtime'])
        if age:
            last_write += ' ({} ago)'.format(age)
    else:
        last_write = '{} ago'.format(age) if age else _iso_timestamp(activity['mtime'])
    return '{}, last write {}'.format(description, last_write)


def _format_message_state(message, running):
    if not isinstance(message, dict) or message.get('phase') == 'unavailable':
        return 'unavailable'
    phase = message.get('phase')
    if phase == 'submitting':
        return 'not yet accepted by the queue' if running else 'queue acceptance unconfirmed'
    if phase == 'queued':
        queued_at = message.get('queued_at') or '(time unavailable)'
        if running:
            age = _timestamp_age(queued_at)
            age_text = ' ({} ago)'.format(age) if age else ''
            return 'queued {}{}, waiting for pickup'.format(queued_at, age_text)
        return 'queue accepted at {}; pickup unconfirmed when the job manager stopped waiting'.format(queued_at)
    if phase == 'taken':
        taken_at = message.get('taken_at') or '(time unavailable)'
        turn_id = message.get('turn_id')
        turn = 'turn {}'.format(turn_id) if turn_id is not None else 'a turn with unavailable id'
        if running:
            return 'taken by {} at {}, awaiting the final reply'.format(turn, taken_at)
        return 'taken by {} at {}'.format(turn, taken_at)
    return 'unavailable'


def _codex_send_message(job):
    from . import send as send_module
    options = job.get('options') or {}
    message = None
    if options.get('message_events') and job.get('prune_state') != 'pruned':
        message = send_module.message_state(job.get('events_path'))
    return message or {
        'phase': 'unavailable', 'queued_at': None, 'taken_at': None, 'turn_id': None,
    }


def _decorate_job(job, db=None):
    if not job:
        return None
    decorated = dict(job)
    decorated['status'] = job['state']
    decorated['started'] = job.get('created_at')
    decorated['ended'] = job.get('ended_at')
    decorated['pid'] = job.get('supervisor_pid')
    decorated['pgid'] = job.get('group_pgid')
    decorated['artifacts_pruned'] = job.get('prune_state') == 'pruned'
    if job.get('backend') == 'codex' and is_send_job(job):
        decorated['send_message'] = _codex_send_message(job)
        if job.get('state') == 'running':
            decorated['session_activity'] = _codex_session_activity(job.get('backend_session_id')) or {
                'state': 'unknown', 'event': None, 'mtime': None,
            }
    if db is not None:
        decorated['notifications'] = db.notifications(job['id'])
        notification_states = []
        for item in decorated['notifications']:
            state = '{}={}'.format(item['transport'], item['state'])
            waiter_config = next((config for config in lifecycle.HOST_WAITER_CONFIG.values()
                                  if config['transport'] == item['transport']), None)
            if waiter_config:
                state += ' ({})'.format(waiter_config['reinvocation_note'])
            notification_states.append(state)
        decorated['notification_state'] = ', '.join(notification_states) or 'none (manual collection)'
    started = job.get('created_at')
    try:
        decorated['started_ts'] = datetime.datetime.fromisoformat(started.replace('Z', '+00:00')).timestamp() if started else 0
    except (ValueError, TypeError):
        decorated['started_ts'] = 0
    return decorated


def _list_jobs(db, show_all=False, directory=None):
    _, _, conversation_key = _current_conversation()
    canonical_dir = _canonical_workspace(directory) if directory else None
    jobs = []
    for raw_job in lifecycle.reconcile_all(db):
        job = _decorate_job(raw_job, db)
        if not show_all and conversation_key and job.get('host_conversation_key') != conversation_key:
            continue
        if canonical_dir and job.get('workspace') != canonical_dir:
            continue
        jobs.append(job)
    jobs.sort(key=lambda item: item.get('started_ts') or 0, reverse=True)
    if not show_all:
        jobs = jobs[:20]
    return jobs


def cmd_status(raw_args):
    parser = _arg_parser('outsource-job.py status', 'Show one job or list jobs for this conversation.')
    parser.add_argument('job_id', nargs='?')
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--dir')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(raw_args)
    db = store_module.Store(lifecycle._resolve_state_root())
    if args.job_id:
        job = _decorate_job(lifecycle.reconcile_job(db, args.job_id), db)
        if not job or (args.dir and job.get('workspace') != _canonical_workspace(args.dir)):
            print('error: unknown job id: {}'.format(args.job_id), file=sys.stderr)
            return 1
        if args.json:
            job['attempts'] = db.attempts(job['id'])
            json.dump(job, sys.stdout, sort_keys=True)
            sys.stdout.write('\n')
            return 0
        _print_job(job)
        return 0
    jobs = _list_jobs(db, args.all, args.dir)
    if args.json:
        json.dump(jobs, sys.stdout, sort_keys=True)
        sys.stdout.write('\n')
        return 0
    _, _, conversation_key = _current_conversation()
    _print_job_table(jobs, args.all, has_conversation=bool(conversation_key))
    return 0


def _print_job(job):
    print('Job: {}'.format(job['id']))
    print('  Host:                  {}'.format(job.get('host') or '(unknown)'))
    print('  Host conversation:     {}'.format(job.get('host_conversation_id') or '(unknown)'))
    print('  Host conversation key: {}'.format(job.get('host_conversation_key') or '(unknown)'))
    print('  Backend:               {}'.format(job.get('backend')))
    print('  Route:                 {}'.format(job.get('route') or '(none)'))
    print('  Backend session:       {}'.format(job.get('backend_session_id') or '(not recorded)'))
    print('  Parent job:            {}'.format(job.get('parent_job_id') or '(none)'))
    print('  Model:                 {}'.format(job.get('model') or '(backend default)'))
    print('  Effort:                {}'.format(job.get('effort') or '(default)'))
    print('  Write:                 {}'.format('yes' if job.get('write') else 'no'))
    print('  Status:                {}'.format(job['state']))
    if 'send_message' in job:
        running = job.get('state') == 'running'
        print('  Message:               {}'.format(_format_message_state(job['send_message'], running)))
        if 'session_activity' in job:
            print('  Session:               {}'.format(_format_session_activity(job['session_activity'])))
    print('  Notification:          {}'.format(job.get('notification_state') or 'not shown'))
    for host, waiter_config in lifecycle.HOST_WAITER_CONFIG.items():
        waiter = (job.get('options') or {}).get(waiter_config['option_key'])
        if waiter and (host == 'claude' or job.get('host') == host):
            label = waiter_config['label']
            print('  {:<22} {} ({})'.format(
                label + ' waiter:', waiter.get('state'), waiter_config['reinvocation_note'],
            ))
            print('  {:<22} {}'.format(label + ' wait command:', waiter.get('command')))
    print('  Working directory:     {}'.format(job.get('cwd')))
    print('  Workspace:             {}'.format(job.get('workspace')))
    print('  Started:               {}'.format(job.get('created_at')))
    print('  Ended:                 {}'.format(job.get('ended_at') or '(still running)'))
    print('  Exit:                  {}'.format(job.get('exit_code') if job.get('exit_code') is not None else '(N/A)'))
    print('  Supervisor PID:        {}'.format(job.get('supervisor_pid') or '(N/A; diagnostic only)'))
    print('  Guard PID:             {}'.format(job.get('guard_pid') or '(N/A)'))
    print('  Backend group PGID:    {}'.format(job.get('group_pgid') or '(N/A)'))
    print('  Label:                 {}'.format(job.get('label') or '(none)'))
    if job.get('failure_reason'):
        print('  Failure:               {}'.format(job['failure_reason']))
    if job.get('prune_state') == 'pruned':
        print('  Artifacts:             pruned')
    if job.get('state') == 'ownership_unresolved':
        print('  Ownership evidence:    {}'.format(job.get('ownership_evidence') or '(not recorded)'))
        print('  Manual recovery:       Verify each recorded group member is stopped; reconciliation never signals processes.')
    print('  Output:                {}'.format(job.get('stdout_path')))


def _print_job_table(jobs, show_all, has_conversation=True):
    if not jobs:
        print('No jobs found.')
        return
    print('{:<36} {:<10} {:<8} {:<20} {:<20} {}'.format(
        'ID', 'BACKEND', 'ROUTE', 'STATUS', 'NOTIFICATION', 'LABEL',
    ))
    print('-' * 126)
    for job in jobs:
        status = job['state']
        if job.get('backend') == 'codex' and is_send_job(job) and status == 'running':
            message = job.get('send_message') or {}
            phase = message.get('phase')
            if phase == 'queued':
                age = _timestamp_age(message.get('queued_at'))
                short_age = '{}{}'.format(age.split()[0], age.split()[1][0]) if age else None
                status = 'running (queued{})'.format(' {}'.format(short_age) if short_age else '')
            elif phase == 'taken':
                status = 'running (taken)'
            elif phase == 'submitting':
                status = 'running (submitting)'
        print('{:<36} {:<10} {:<8} {:<20} {:<20} {}'.format(
            job['id'], job.get('backend') or '?', job.get('route') or '-', status,
            job.get('notification_state', 'not shown'),
            (job.get('label') or job.get('created_at') or '')[:40],
        ))
    if not show_all:
        if has_conversation:
            print('(current conversation jobs; pass --all for all conversations)')
        else:
            print('(20 most recent jobs across all conversations; this host gave no conversation ID; pass --all for every job)')


def cmd_list(raw_args):
    parser = _arg_parser('outsource-job.py list', 'List jobs.')
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--dir')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(raw_args)
    forwarded = []
    if args.all:
        forwarded.append('--all')
    if args.dir:
        forwarded.extend(('--dir', args.dir))
    if args.json:
        forwarded.append('--json')
    return cmd_status(forwarded)


def _copy_artifact(path, destination, ignore_missing=False, tail=None):
    try:
        with open(path, 'rb') as stream:
            if tail is not None:
                data = stream.read()
                lines = data.splitlines(keepends=True)
                data = b''.join(lines[-tail:])
                destination.write(data)
            else:
                shutil = __import__('shutil')
                shutil.copyfileobj(stream, destination)
        return True
    except OSError:
        if not ignore_missing:
            return False
        return False


def _result_artifact(job, selection='stdout'):
    if job.get('prune_state') == 'pruned' or not os.path.isdir(job['artifact_dir']):
        return None, 'pruned', 'Output artifacts were pruned for job {}.'.format(job['id'])
    if selection == 'stdout' and os.path.isfile(job.get('response_path') or ''):
        path = job['response_path']
        message = 'final response'
    else:
        key = {'stdout': 'stdout_path', 'stderr': 'stderr_path', 'events': 'events_path'}[selection]
        path = job.get(key)
        message = 'partial stdout' if selection == 'stdout' else selection
    if not path or not os.path.isfile(path):
        return None, 'unavailable', '{} artifact is unavailable for job {}.'.format(selection, job['id'])
    return path, message, None


def _print_result(job, selection='stdout', tail=None, output=None):
    if output is None:
        output = sys.stdout.buffer
    path, label, error = _result_artifact(job, selection)
    if error:
        print(error, file=sys.stderr)
        return False
    if selection == 'stdout' and label != 'final response':
        print('No final response artifact; showing {}.'.format(label), file=sys.stderr)
    return _copy_artifact(path, output, tail=tail)


def cmd_result(raw_args):
    parser = _arg_parser('outsource-job.py result', 'Print a final response or an artifact stream.')
    parser.add_argument('job_id')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--stderr', action='store_true')
    selection.add_argument('--events', action='store_true')
    parser.add_argument('--tail', type=int)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(raw_args)
    if args.tail is not None and args.tail < 0:
        raise ValueError('--tail must be nonnegative')
    db = store_module.Store(lifecycle._resolve_state_root())
    job = _decorate_job(lifecycle.reconcile_job(db, args.job_id))
    if not job:
        print('error: unknown job id: {}'.format(args.job_id), file=sys.stderr)
        return 1
    selected = 'stderr' if args.stderr else ('events' if args.events else 'stdout')
    if args.json:
        path, label, error = _result_artifact(job, selected)
        content = ''
        availability = 'pruned' if label == 'pruned' else ('unavailable' if error else 'available')
        if path:
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as stream:
                    content = stream.read()
            except OSError:
                availability = 'unavailable'
                error = '{} artifact is unavailable for job {}.'.format(selected, job['id'])
        if error:
            print(error, file=sys.stderr)
        json.dump({'id': job['id'], 'state': job['state'], 'output': content,
                   'selection': selected, 'label': label,
                   'availability': availability}, sys.stdout, sort_keys=True)
        sys.stdout.write('\n')
        return 1 if availability != 'available' else 0
    success = _print_result(job, selected, args.tail)
    return 0 if success else 1


def cmd_wait(raw_args):
    parser = _arg_parser('outsource-job.py wait', 'Wait for a job to reach a terminal state.')
    parser.add_argument('job_id')
    parser.add_argument('--timeout', type=float)
    parser.add_argument('--interval', type=float, default=0.25)
    parser.add_argument('--claude-waiter', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--host-waiter', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(raw_args)
    if args.timeout is not None and args.timeout < 0:
        raise ValueError('--timeout must be nonnegative')
    if args.interval <= 0:
        raise ValueError('--interval must be positive')
    db = store_module.Store(lifecycle._resolve_state_root())
    if args.claude_waiter and args.host_waiter:
        raise ValueError('--claude-waiter and --host-waiter cannot be used together')
    waiter_flag = '--claude-waiter' if args.claude_waiter else (
        '--host-waiter' if args.host_waiter else None
    )
    if waiter_flag is None:
        return _run_wait(args.job_id, db, inline=False, timeout=args.timeout, interval=args.interval)
    job = db.get_job(args.job_id)
    if not job:
        return _run_wait(args.job_id, db, inline=False, timeout=args.timeout, interval=args.interval)
    host = job.get('host')
    waiter_config = lifecycle.host_waiter_config(host)
    if not waiter_config or waiter_config['flag'] != waiter_flag:
        if args.claude_waiter:
            raise ValueError('--claude-waiter is only valid for Claude host jobs')
        raise ValueError('--host-waiter is only valid for Antigravity and OpenCode host jobs')
    command = _collection_command(db.root, args.job_id, 'wait', host=host)
    waiter_fd = lifecycle._lock_file(
        lifecycle.artifact_paths(job)[waiter_config['lock_key']], blocking=True,
    )
    try:
        _record_host_waiter(db, args.job_id, host, 'registered', command=command)
        try:
            exit_code = _run_wait(
                args.job_id, db, inline=False, timeout=args.timeout, interval=args.interval,
            )
        except BaseException as exc:
            _record_host_waiter(db, args.job_id, host, 'uncertain', error=str(exc))
            raise
        lifecycle._fault(waiter_config['fault_point'])
        _record_host_waiter(db, args.job_id, host, 'completed', exit_code=exit_code)
        return exit_code
    finally:
        try:
            fcntl.flock(waiter_fd, fcntl.LOCK_UN)
            os.close(waiter_fd)
        except OSError:
            pass


def _record_host_waiter(db, job_id, host, state, command=None, exit_code=None, error=None):
    now = store_module.now_utc()
    waiter_config = lifecycle.host_waiter_config(host)
    if not waiter_config:
        raise ValueError('host waiter is not supported for {} jobs'.format(host or 'host-less'))
    with db.transaction() as conn:
        job = db.get_job(job_id, conn)
        if not job:
            raise ValueError('unknown job id: {}'.format(job_id))
        if job.get('host') != host:
            raise ValueError('{} is only valid for {} host jobs'.format(
                waiter_config['flag'], waiter_config['label'],
            ))
        options = dict(job.get('options') or {})
        option_key = waiter_config['option_key']
        transport = waiter_config['transport']
        waiter = dict(options.get(option_key) or {})
        if state == 'registered':
            waiter.update({
                'command': command,
                'state': 'registered',
                'pid': os.getpid(),
                'registered_at': now,
                'exit_code': None,
                'ended_at': None,
                'error': None,
            })
            db.insert_notification(conn, job_id, transport, 'pending')
            db.update_notification(
                conn, job_id, transport, 'pending', last_error=None, attempts=0,
            )
        else:
            waiter.update({
                'state': state,
                'exit_code': exit_code,
                'ended_at': now,
                'error': error,
            })
            db.update_notification(
                conn, job_id, transport, 'uncertain',
                last_error=error or waiter_config['reinvocation_note'], attempts=1,
            )
        options[option_key] = waiter
        db.update_job(conn, job_id, options=options)


def cmd_cancel(raw_args):
    parser = _arg_parser('outsource-job.py cancel', 'Request cancellation and wait for confirmation.')
    parser.add_argument('job_id')
    parser.add_argument('--timeout', type=float, default=7.0)
    args = parser.parse_args(raw_args)
    if args.timeout < 0:
        raise ValueError('--timeout must be nonnegative')
    db = store_module.Store(lifecycle._resolve_state_root())
    job = lifecycle.reconcile_job(db, args.job_id)
    if not job:
        print('error: unknown job id: {}'.format(args.job_id), file=sys.stderr)
        return 1
    if job['state'] in lifecycle.TERMINAL:
        print('Job {} already {}. Nothing to cancel.'.format(args.job_id, job['state']))
        return WAIT_CODES.get(job['state'], 1)
    if job['state'] == 'ownership_unresolved':
        print('Job {} ownership is unresolved; no process was signalled.'.format(args.job_id), file=sys.stderr)
        return 6
    lifecycle.request_cancel(db, args.job_id)
    result = lifecycle.wait_for_job(db, args.job_id, timeout=args.timeout, interval=0.1)
    if result == 'timeout' or not result or result['state'] not in lifecycle.TERMINAL:
        print('Cancellation requested but not confirmed; job id: {}'.format(args.job_id), file=sys.stderr)
        return 6
    if result['state'] == 'cancelled':
        print('Job {} cancelled; the owned process group has exited.'.format(args.job_id))
        if result.get('backend') == 'codex' and is_send_job(result):
            from . import send as send_module
            message = _decorate_job(result)['send_message']
            print(send_module.stop_line(message))
        return 3
    print('Job {} completed as {} before cancellation took effect.'.format(args.job_id, result['state']))
    return WAIT_CODES.get(result['state'], 1)


def cmd_prune(raw_args):
    parser = _arg_parser('outsource-job.py prune', 'Prune artifacts for old terminal jobs; metadata is retained.')
    parser.add_argument('--older-than', type=float, required=True, metavar='DAYS')
    args = parser.parse_args(raw_args)
    if args.older_than < 0:
        raise ValueError('--older-than must be nonnegative')
    db = store_module.Store(lifecycle._resolve_state_root())
    jobs = lifecycle.reconcile_all(db)
    cutoff = time.time() - args.older_than * 86400
    count = sum(1 for job in jobs if lifecycle.prune_job(db, job['id'], cutoff))
    print('Pruned artifacts for {} job(s); job records were retained.'.format(count))
    return 0


def _compat_read_meta(job_dir):
    root = os.path.dirname(os.path.dirname(os.path.realpath(job_dir)))
    db = store_module.Store(root)
    row = db.get_job(os.path.basename(job_dir))
    if not row:
        raise FileNotFoundError(job_dir)
    return row


def _compat_write_meta(job_dir, job):
    root = os.path.dirname(os.path.dirname(os.path.realpath(job_dir)))
    db = store_module.Store(root)
    allowed = (
        'state', 'failure_reason', 'ownership_evidence', 'host', 'host_conversation_id',
        'host_conversation_key', 'backend', 'route', 'gateway', 'workspace', 'cwd',
        'label', 'model', 'effort', 'write', 'parent_job_id', 'backend_session_id',
        'cancel_requested_at', 'cancel_confirmed_at', 'supervisor_token', 'supervisor_pid',
        'supervisor_started_at', 'guard_pid', 'group_pgid', 'exit_code', 'exit_signal',
        'ended_at', 'task_ready', 'prune_state', 'options',
    )
    updates = {key: job[key] for key in allowed if key in job}
    if 'status' in job and 'state' not in updates:
        updates['state'] = job['status']
    if 'dir' in job and 'cwd' not in updates:
        updates['cwd'] = job['dir']
    job_id = os.path.basename(job_dir)
    if 'state' in updates:
        state = updates.pop('state')
        with db.transaction() as conn:
            current = db.get_job(job_id, conn)
            if current:
                transitioned = db.cas_state(
                    conn, job_id, (current['state'],), state,
                    expected_token=current.get('supervisor_token'), **updates,
                )
                if transitioned and state in lifecycle.TERMINAL:
                    db.release_claim(conn, job_id)
    else:
        with db.transaction() as conn:
            db.update_job(conn, job_id, **updates)


def _print_help():
    print('''outsource-job.py — shared SQLite job manager for OpenCode, Codex, Claude, and Antigravity adapters.

Usage:
    outsource-job.py [--state-dir PATH] run --backend {opencode|codex|claude|antigravity} [--route {sub|api}] [options] (task text | --task-file PATH | --stdin)
    outsource-job.py [--state-dir PATH] resume JOB_ID [options] (task text | --task-file PATH | --stdin)
    outsource-job.py [--state-dir PATH] resume --session ID --backend {opencode|codex|claude|antigravity} [options] (task ...)
    outsource-job.py [--state-dir PATH] send --session ID --backend {codex|opencode} [--attach URL] [options] (task ...)
    outsource-job.py [--state-dir PATH] send --follow-up JOB [options] (task ...)
    outsource-job.py [--state-dir PATH] status [JOB_ID] [--all] [--dir PATH] [--json]
    outsource-job.py [--state-dir PATH] result JOB_ID [--stderr|--events]
    outsource-job.py [--state-dir PATH] wait JOB_ID [--timeout SECONDS] [--interval SECONDS]
    outsource-job.py [--state-dir PATH] list [--all] [--dir PATH] [--json]
    outsource-job.py [--state-dir PATH] cancel JOB_ID [--timeout SECONDS]
    outsource-job.py [--state-dir PATH] prune --older-than DAYS

Global options:
    --state-dir PATH              absolute state root; overrides OUTSOURCE_JOB_STATE_DIR

Host identity:
    OUTSOURCE_JOB_HOST may be claude, codex, antigravity, or opencode. When unset, host
    identity falls back to the host-specific conversation environment variables.

Use send for a session open in a terminal. resume --session runs one headless turn in
a session known to be closed that agent-outsource did not start. If the session activity line shows
hours without activity, ask whether it is still open.
External Codex resume handoffs report read-only or workspace-write and approval_policy: never.

Codex send uses codex queue, which confirms queue acceptance. Codex can take a queued
message as soon as a loaded thread is idle, even after the terminal exits. An unloaded
thread can take the message once the app server loads it again. After an aborted turn,
a queued message waited until the next completed turn (observed once).
For a detached send, start the printed pickup check once at launch and keep the regular
waiter running. If the check exits 5 after 60 seconds, run status. Use the Message line
to report queue acceptance and whether a turn has taken it.

send --follow-up JOB queues a correction for the next turn boundary while the original
Codex send is running and the queue has accepted the original message. This includes
messages a turn has already taken. Set --state-dir to the original job's state root.
The follow-up creates no job and collects no reply.

OpenCode send uses opencode run --attach URL (--server URL on OpenCode 2). Claude Code and Antigravity have no such command.

All four backends use the shared detached lifecycle.'''.rstrip())


def _print_run_help():
    print('''outsource-job.py run — launch a detached adapter job.

Required:
    --backend opencode|codex|claude|antigravity
    --route sub|api                 required for --backend opencode; optional for claude,
                                    which defaults per login (sub, else api with ANTHROPIC_API_KEY);
                                    antigravity defaults to sub

Shared options:
    --stdin | --task-file PATH     provide task text without shell quoting
    --dir PATH                     working directory (default: current directory)
    --label TEXT                   label shown in job listings
    --model MODEL                  backend model or model ID
    --effort VALUE                 backend effort setting where supported (claude and antigravity: low|medium|high|xhigh|max)
    --write                        allow edits (default: read-only)
    --wait | --background          wait for the detached job or return its ID

Codex run and resume options:
    --service-tier VALUE           request default (Standard), fast, or another Codex tier;
                                    resume inherits the parent's request unless overridden
    --network                      with --write, let sandboxed commands open network
                                    connections; not inherited by resume

OpenCode subscription route options:
    --zen | --go                   select a subscription gateway with route sub'''.rstrip())


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    state_dir = None
    if argv and argv[0] == '--state-dir':
        if len(argv) < 2:
            raise ValueError('--state-dir requires an absolute PATH')
        state_dir, argv = argv[1], argv[2:]
    elif argv and argv[0].startswith('--state-dir='):
        state_dir, argv = argv[0].split('=', 1)[1], argv[1:]

    if state_dir is not None:
        if not state_dir or not os.path.isabs(state_dir):
            raise ValueError('state root must be an absolute path: {}'.format(state_dir))
        state_dir = store_module.resolve_state_root({'OUTSOURCE_JOB_STATE_DIR': state_dir})
        was_set = 'OUTSOURCE_JOB_STATE_DIR' in os.environ
        previous_state_dir = os.environ.get('OUTSOURCE_JOB_STATE_DIR')
        os.environ['OUTSOURCE_JOB_STATE_DIR'] = state_dir
        try:
            return _dispatch(argv)
        finally:
            if was_set:
                os.environ['OUTSOURCE_JOB_STATE_DIR'] = previous_state_dir
            else:
                os.environ.pop('OUTSOURCE_JOB_STATE_DIR', None)
    return _dispatch(argv)


def _dispatch(argv):
    if not argv or argv[0] in ('-h', '--help'):
        _print_help()
        return 0
    command, args = argv[0], argv[1:]
    if command == 'run':
        if args and args[0] in ('-h', '--help'):
            _print_run_help()
            return 0
        return cmd_run(args)
    if command == 'resume':
        return cmd_resume(args)
    if command == 'send':
        return cmd_send(args)
    if command == '_send':
        from . import send as send_module
        return send_module.main(args)
    if command == '_supervisor':
        parser = _arg_parser('outsource-job.py _supervisor', 'Internal supervisor entry point.')
        parser.add_argument('job_id')
        parser.add_argument('--lock-fd', type=int)
        parsed = parser.parse_args(args)
        return lifecycle.supervise(
            lifecycle._resolve_state_root(), parsed.job_id, parsed.lock_fd,
        )
    if command == '_guard':
        parser = _arg_parser('outsource-job.py _guard', 'Internal guard entry point.')
        parser.add_argument('job_id')
        parser.add_argument('control_fd', type=int)
        parser.add_argument('status_fd', type=int)
        parser.add_argument('invocation_path')
        parsed = parser.parse_args(args)
        return lifecycle.guard(parsed.job_id, parsed.control_fd, parsed.status_fd, parsed.invocation_path)
    if command == 'status':
        return cmd_status(args)
    if command == 'list':
        return cmd_list(args)
    if command == 'result':
        return cmd_result(args)
    if command == 'wait':
        return cmd_wait(args)
    if command == 'cancel':
        return cmd_cancel(args)
    if command == 'prune':
        return cmd_prune(args)
    print('error: unknown subcommand: {}'.format(command), file=sys.stderr)
    _print_help()
    return 1


# Kept as data helpers for the existing host regression tests; lifecycle metadata stays in
# SQLite, and these aliases never read or write a file-based status store.
_host = lifecycle._host
_conversation_id = lifecycle._conversation_id
_conversation_key = lifecycle._conversation_key
_resolve_state_root = lifecycle._resolve_state_root
_ensure_state_root = lifecycle._ensure_state_root
_job_dir = lifecycle._job_dir
_make_job_id = lifecycle._make_job_id
_read_meta = _compat_read_meta
_write_meta = _compat_write_meta

