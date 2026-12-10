---
@@ opencode
description: Continue an agent-outsource job.
@@ end
@@ claude
description: Continue a completed agent-outsource job in its exact recorded backend session.
argument-hint: '<job-id> | --session <id> --backend <backend> [--model <alias|id>] [--effort <value>] [--service-tier <value>] [--write] [--network]'
allowed-tools: Bash(python3:*)
@@ end
@@ codex,antigravity
name: outsource-resume
@@ end
@@ codex
description: Continue an agent-outsource job in its recorded backend session.
@@ end
@@ antigravity
description: Use only when the user asks to resume an agent-outsource job.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-resume/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

@@ claude
Ask for a parent job ID and the new task text if either is missing. Then create a linked job with:
@@ end
@@ codex,antigravity,opencode
Ask for a parent job ID and new task text if either is missing. Then run:
@@ end

```bash
@@ claude
OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" resume "<job-id>" [--model <value>] [--effort <value>] [--service-tier <value>] [--write] [--network] --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
@@ codex,antigravity,opencode
OUTSOURCE_JOB_HOST=<host> python3 "<plugin-root>/scripts/outsource-job.py" resume "<job-id>" [--model <value>] [--effort <value>] [--service-tier <value>] [--write] [--network] --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
<new task text>
OUTSOURCE_TASK_EOF
```

For Codex, both resume forms accept `--service-tier VALUE`: `default` requests Standard and `fast` requests Fast. A job-ID resume inherits the parent's recorded tier unless explicitly overridden; an external-session resume without the option leaves Codex's normal resume behavior in effect. Forward a requested tier unchanged, and omit the option for other backends.

Add `--network` only when the user asks for network access and `--write` is also given: it lets the Codex worker's sandboxed commands open network connections, for example SSH to a server. It is never inherited, so restate it on each resume that needs it. Other backends and read-only jobs reject it.

@@ claude
The new job uses the parent's recorded backend session, backend, route when applicable (the OpenCode route, or the Claude route recorded on the parent), workspace, and model/effort unless explicitly overridden. Claude resumes the exact recorded session with `--resume` from the recorded workspace and keeps the recorded route; a parent whose stream reported a different session identity cannot be resumed. Permission resets to the backend's read-only mode: Codex uses `sandbox_mode="read-only"`, OpenCode selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them, and Claude runs with `--safe-mode --restricted --strict-mcp-config` and its read-only tool allow list. Configure OpenCode to deny shell for the plan agent when enforcement is required. Add `--write` only when the user authorizes edits; for Claude, restate it on the resume call. Preserve the new task text and any stated verification requirement verbatim. For a detached launch, start the printed `wait` command through Bash with `run_in_background: true` and no timeout from this originating conversation; when it exits, run the printed `result` command. If the waiter is absent after a session restart, use the printed manual `wait`, `result`, and `cancel` commands. For an explicit inline continuation, pass `--wait`, keep the stderr handoff for recovery if collection is interrupted, and return the captured stdout response.
@@ end
@@ codex
The manager inherits the backend, route when applicable (OpenCode or Claude), workspace, model, and effort from the parent unless model or effort is overridden. Claude resumes the exact recorded session with `--resume` from the recorded workspace; a parent whose stream reported a different session identity cannot be resumed. Permission resets to the backend's read-only mode: Codex uses `sandbox_mode="read-only"`, OpenCode selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them, and Claude runs with `--safe-mode --restricted --strict-mcp-config` and its read-only tool allow list. Configure OpenCode to deny shell for the plan agent when enforcement is required. Add `--write` only when authorized; for Claude, restate it on the resume call. Preserve the new task text and any stated verification requirement verbatim. Return the handoff's job ID, backend, state root, and exact wait, result, and cancel commands. Codex queue notification is best effort; the printed manual commands remain available.
@@ end
@@ antigravity
The manager inherits the backend, route when applicable (OpenCode, Claude, or Antigravity), workspace, model, and effort from the parent unless model or effort is overridden. Claude resumes the exact recorded session with `--resume` from the recorded workspace; a parent whose stream reported a different session identity cannot be resumed. Permission resets to the backend's read-only mode: Codex uses `sandbox_mode="read-only"`, OpenCode selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them, and Claude runs with `--safe-mode --restricted --strict-mcp-config` and its read-only tool allow list. Configure OpenCode to deny shell for the plan agent when enforcement is required. Add `--write` only when authorized; for Claude, restate it on the resume call. Preserve the new task text and any stated verification requirement verbatim. Return the handoff's job ID, backend, state root, and exact wait, result, and cancel commands. For a detached launch, start the printed `wait` command using `run_command` with `WaitMsBeforeAsync` 500 so it runs in the background. Antigravity resumes this conversation when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root.
@@ end

## Sessions agent-outsource did not start

To continue a Codex, OpenCode, Claude, or Antigravity session that the person started outside agent-outsource, use its session ID instead of a parent job ID:

```bash
@@ claude
OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" resume --session "<session-id>" --backend <codex|opencode|claude|antigravity> [--route <sub|api>] [--zen|--go] [--dir <path>] [--model <value>] [--effort <value>] [--service-tier <value>] [--write] [--network] --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
@@ codex,antigravity,opencode
OUTSOURCE_JOB_HOST=<host> python3 "<plugin-root>/scripts/outsource-job.py" resume --session "<session-id>" --backend <codex|opencode|claude|antigravity> [--route <sub|api>] [--zen|--go] [--dir <path>] [--model <value>] [--effort <value>] [--service-tier <value>] [--write] [--network] --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
<new task text>
OUTSOURCE_TASK_EOF
```

This runs one headless turn in the session, with the same read-only defaults as other resumed jobs. The working directory defaults to the one the session recorded (Codex and Claude) or the current directory (OpenCode, which needs `--route`, and Antigravity). The job manager refuses a Codex session whose last turn has not finished and a Claude session that a running Claude Code process has open. It cannot tell that a Codex or OpenCode session is merely open and idle in a terminal, and a headless turn there would write to the session alongside the terminal. Ask the person whether the session is closed; for an open Codex or OpenCode session, use `send` instead.

@@ claude
For an external Codex session, the handoff reports `[outsource] Codex sandbox: read-only; approval_policy: never` by default, or `workspace-write; approval_policy: never` when `--write` is authorized. A headless resume never asks for approval.
@@ end

Antigravity resumes the recorded conversation with `--conversation`, inherits its route, and resets to plan mode with a read-only Git allow list unless `--write` is restated. For an external Antigravity session, confirm it is closed before resuming; `send` does not support Antigravity.
@@ claude

Use `send` for a Codex or OpenCode session open in a terminal and `resume --session` for one known to be closed. If the session line shows hours without activity, ask the person whether it is still open.

Codex can take a queued message as soon as a loaded thread is idle, even after the terminal exits. An unloaded thread can take the message once the app server loads it again. After an aborted turn, the message waited until the next completed turn (observed once). A successful `codex queue` means the queue accepted the message. Use the `Message:` line in `status` to report whether the queue has accepted it and whether a turn has taken it.

For a detached Codex send, start the printed pickup check once at launch. If it exits 5 after 60 seconds, run the printed `status` command. Keep the regular waiter running. On a Claude host, start the regular printed `wait` command with its `--claude-waiter` option in a background Bash call. Start the pickup check in a second background Bash call using the printed command, which omits `--claude-waiter`.

If the person reopens the session, leave the waiter running and check `status` for pickup. If the terminal is closed and headless work is wanted, check the `Message:` line in `status`. If the queue accepted the message and pickup is still unconfirmed, cancel the send and wait for cancellation to finish. If cancellation still reports unconfirmed pickup, use `resume --session` with a status question. The queued message can still arrive, so avoid resending it.

`send --follow-up JOB` queues a correction for the next turn boundary while the original Codex send is running and the queue has accepted the original message. This includes messages a turn has already taken. It creates no new job and collects no reply. Use the live terminal to stop work already in progress. If the assignment depends on a decision, ask for the decision in its own message before sending the assignment.
@@ end
@@ opencode
For a detached launch, start the printed `wait` command with the shell tool using `background: true`. OpenCode resumes this session when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root.
@@ end
