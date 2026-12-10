---
description: Continue an agent-outsource job.
---

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.

Ask for a parent job ID and new task text if either is missing. Then run:

```bash
OUTSOURCE_JOB_HOST=opencode python3 "<package-root>/scripts/outsource-job.py" resume "<job-id>" [--model <value>] [--effort <value>] [--service-tier <value>] [--write] [--network] --stdin <<'OUTSOURCE_TASK_EOF'
<new task text>
OUTSOURCE_TASK_EOF
```

For Codex, both resume forms accept `--service-tier VALUE`: `default` requests Standard and `fast` requests Fast. A job-ID resume inherits the parent's recorded tier unless explicitly overridden; an external-session resume without the option leaves Codex's normal resume behavior in effect. Forward a requested tier unchanged, and omit the option for other backends.

Add `--network` only when the user asks for network access and `--write` is also given: it lets the Codex worker's sandboxed commands open network connections, for example SSH to a server. It is never inherited, so restate it on each resume that needs it. Other backends and read-only jobs reject it.

## Sessions agent-outsource did not start

To continue a Codex, OpenCode, Claude, or Antigravity session that the person started outside agent-outsource, use its session ID instead of a parent job ID:

```bash
OUTSOURCE_JOB_HOST=opencode python3 "<package-root>/scripts/outsource-job.py" resume --session "<session-id>" --backend <codex|opencode|claude|antigravity> [--route <sub|api>] [--zen|--go] [--dir <path>] [--model <value>] [--effort <value>] [--service-tier <value>] [--write] [--network] --stdin <<'OUTSOURCE_TASK_EOF'
<new task text>
OUTSOURCE_TASK_EOF
```

This runs one headless turn in the session, with the same read-only defaults as other resumed jobs. The working directory defaults to the one the session recorded (Codex and Claude) or the current directory (OpenCode, which needs `--route`, and Antigravity). The job manager refuses a Codex session whose last turn has not finished and a Claude session that a running Claude Code process has open. It cannot tell that a Codex or OpenCode session is merely open and idle in a terminal, and a headless turn there would write to the session alongside the terminal. Ask the person whether the session is closed; for an open Codex or OpenCode session, use `send` instead.

Antigravity resumes the recorded conversation with `--conversation`, inherits its route, and resets to plan mode with a read-only Git allow list unless `--write` is restated. For an external Antigravity session, confirm it is closed before resuming; `send` does not support Antigravity.
For a detached launch, start the printed `wait` command with the shell tool using `background: true`. OpenCode resumes this session when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root.
