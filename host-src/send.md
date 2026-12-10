---
@@ opencode
description: Send a message to a live session through agent-outsource.
@@ end
@@ codex,antigravity
name: outsource-send
@@ end
@@ claude,codex
description: Send a message to a live Codex or OpenCode session that agent-outsource did not start, and collect its reply.
@@ end
@@ claude
argument-hint: '(--backend codex|opencode --session <id> [--attach <url>] [--reply-timeout <seconds>]) | --follow-up <job-id>'
allowed-tools: Bash(python3:*)
@@ end
@@ antigravity
description: Use only when the user asks to send a message through agent-outsource.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-send/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

For a new send, ask for the backend, the session ID, and the message text if any is missing. For OpenCode also ask for the URL of the running OpenCode server. Then run the new send with:

```bash
@@ claude
OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" send --backend <codex|opencode> --session "<session-id>" [--attach <url>] [--reply-timeout <seconds>] --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
@@ codex,antigravity,opencode
OUTSOURCE_JOB_HOST=<host> python3 "<plugin-root>/scripts/outsource-job.py" send --backend <codex|opencode> --session "<session-id>" [--attach <url>] [--reply-timeout <seconds>] --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
<message text>
OUTSOURCE_TASK_EOF
```

@@ claude
`send` delivers the message into the session as it is, so the person sees it arrive in their open terminal, and the job's result is the reply to that message. Nothing else writes to the session.
@@ end
@@ codex,antigravity,opencode
`send` delivers the message into the live session and records the reply as the job result; nothing else writes to the session. For Codex the job manager runs `codex queue --thread <id>` and waits in the session's rollout for the turn that took the message; that turn uses the live session's own model and permissions, so `--model`, `--effort`, and `--write` are rejected, and cancelling the job does not withdraw a queued message. For OpenCode the job manager runs `opencode run --attach <url> --session <id>` (`--server <url>` on OpenCode 2, after checking that the server has the session) against a server started with a known port, using the `plan` agent unless `--write` is authorized. Claude is not supported, because Claude Code has no command for messaging a running interactive session; use `resume --session` for a closed Claude session. Antigravity is also unsupported by `send`; use `resume --session` for a closed Antigravity conversation. Preserve the message text verbatim. Return the handoff's job ID, backend, state root, and exact wait, result, and cancel commands.
@@ end

@@ claude
Use `send` for a session open in a terminal. Use `resume --session` for a session known to be closed. If the session line shows hours without activity, ask the person whether it is still open before relying on `send`.

- Codex: the job manager runs `codex queue --thread <id>`, then reads the session's rollout until the turn that took the message finishes, and records that turn's last agent message. The turn runs with the live session's own model, sandbox, and approval policy, so `--model`, `--effort`, and `--write` are rejected. Cancelling the job stops the wait but does not withdraw a message already queued.
- OpenCode: the job manager runs `opencode run --attach <url> --session <id>` (`--server <url>` on OpenCode 2, after checking that the server has the session). This needs a server the person started with a known port, such as `opencode --port 4096`. The `plan` agent is used unless `--write` is authorized.
- Antigravity: not supported. Use `resume --session` for a closed Antigravity conversation.
- Claude: not supported. Claude Code has no command for putting a message into a running interactive session. Use `resume --session` for a closed Claude session instead.
@@ end
@@ codex,antigravity,opencode
Use `send` for a session open in a terminal and `resume --session` for one known to be closed. If the session line shows hours without activity, ask the person whether it is still open.
@@ end

Codex can take a queued message as soon as a loaded thread is idle, even after the terminal exits. An unloaded thread can take the message once the app server loads it again. After an aborted turn, the message waited until the next completed turn (observed once). A successful `codex queue` means the queue accepted the message. Use the `Message:` line in `status` to report whether the queue has accepted it and whether a turn has taken it.

@@ claude
For a detached send, start the printed `wait` command with its `--claude-waiter` option through Bash with `run_in_background: true` and no timeout from the originating conversation. When it exits, run the printed `result` command. For an inline exchange, pass `--wait` and return the captured reply.
@@ end
@@ codex
For a detached Codex send, keep the regular waiter running and start the printed pickup check once at launch in a separate background Bash call. If the check exits 5 after 60 seconds, run the printed `status` command. When the regular waiter exits, run the printed `result` command.
@@ end
@@ antigravity
For a detached Codex send, keep the regular waiter running and start the printed pickup check once at launch in a separate `run_command` call with `WaitMsBeforeAsync` 500. If the check exits 5 after 60 seconds, run the printed `status` command. When the regular waiter exits, run the printed `result` command.
@@ end

@@ claude
For a detached Codex send, start the printed pickup check once at launch in a second background Bash call. The printed pickup-check command omits `--claude-waiter`. If the check exits 5 after 60 seconds, run the printed `status` command.
@@ end
@@ codex
On a Claude host, start the regular printed `wait` command with its `--claude-waiter` option in the first background Bash call. Use the printed pickup-check command for the second call, which omits that option.
@@ end
@@ antigravity
For a detached launch, start the printed `wait` command using `run_command` with `WaitMsBeforeAsync` 500 so it runs in the background. Antigravity resumes this conversation when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root.
@@ end

If the person reopens the session, leave the waiter running and check `status` for pickup. If the terminal is closed and headless work is wanted, check the `Message:` line in `status`. If the queue accepted the message and pickup is still unconfirmed, cancel the send and wait for cancellation to finish. If cancellation still reports unconfirmed pickup, use `resume --session` with a status question. The queued message can still arrive, so avoid resending it.

Each session can have one open send job. `send --follow-up JOB` queues a correction for the next turn boundary while the original Codex send is running and the queue has accepted the original message. This includes messages a turn has already taken. It creates no new job and collects no reply. Use the live terminal to stop work already in progress. If the assignment depends on a decision, ask for the decision in its own message before sending the assignment.

For a correction, use the original job ID, its state root, and the correction text in the follow-up command.

```bash
@@ claude
OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" --state-dir "<original-state-root>" send --follow-up "<original-job-id>" --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
@@ codex,antigravity,opencode
OUTSOURCE_JOB_HOST=<host> python3 "<plugin-root>/scripts/outsource-job.py" --state-dir "<original-state-root>" send --follow-up "<original-job-id>" --stdin <<'OUTSOURCE_TASK_EOF'
@@ end
<correction text>
OUTSOURCE_TASK_EOF
```
@@ claude

The job waits for a reply or cancellation by default. `--reply-timeout` ends the wait with `reply_timeout`. Preserve the message text verbatim.
@@ end
@@ opencode
For a detached launch, start the printed `wait` command with the shell tool using `background: true`. OpenCode resumes this session when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root.
For a detached Codex send, keep the regular waiter running and start the printed pickup check once in a separate shell call with `background: true`. If it exits 5 after 60 seconds, run the printed `status` command.
@@ end
