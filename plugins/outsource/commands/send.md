---
description: Send a message to a live Codex or OpenCode session that agent-outsource did not start, and collect its reply.
argument-hint: '(--backend codex|opencode --session <id> [--attach <url>] [--reply-timeout <seconds>]) | --follow-up <job-id>'
allowed-tools: Bash(python3:*)
---

For a new send, ask for the backend, the session ID, and the message text if any is missing. For OpenCode also ask for the URL of the running OpenCode server. Then run the new send with:

```bash
OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" send --backend <codex|opencode> --session "<session-id>" [--attach <url>] [--reply-timeout <seconds>] --stdin <<'OUTSOURCE_TASK_EOF'
<message text>
OUTSOURCE_TASK_EOF
```

`send` delivers the message into the session as it is, so the person sees it arrive in their open terminal, and the job's result is the reply to that message. Nothing else writes to the session.

Use `send` for a session open in a terminal. Use `resume --session` for a session known to be closed. If the session line shows hours without activity, ask the person whether it is still open before relying on `send`.

- Codex: the job manager runs `codex queue --thread <id>`, then reads the session's rollout until the turn that took the message finishes, and records that turn's last agent message. The turn runs with the live session's own model, sandbox, and approval policy, so `--model`, `--effort`, and `--write` are rejected. Cancelling the job stops the wait but does not withdraw a message already queued.
- OpenCode: the job manager runs `opencode run --attach <url> --session <id>` (`--server <url>` on OpenCode 2, after checking that the server has the session). This needs a server the person started with a known port, such as `opencode --port 4096`. The `plan` agent is used unless `--write` is authorized.
- Antigravity: not supported. Use `resume --session` for a closed Antigravity conversation.
- Claude: not supported. Claude Code has no command for putting a message into a running interactive session. Use `resume --session` for a closed Claude session instead.

Codex can take a queued message as soon as a loaded thread is idle, even after the terminal exits. An unloaded thread can take the message once the app server loads it again. After an aborted turn, the message waited until the next completed turn (observed once). A successful `codex queue` means the queue accepted the message. Use the `Message:` line in `status` to report whether the queue has accepted it and whether a turn has taken it.

For a detached send, start the printed `wait` command with its `--claude-waiter` option through Bash with `run_in_background: true` and no timeout from the originating conversation. When it exits, run the printed `result` command. For an inline exchange, pass `--wait` and return the captured reply.

For a detached Codex send, start the printed pickup check once at launch in a second background Bash call. The printed pickup-check command omits `--claude-waiter`. If the check exits 5 after 60 seconds, run the printed `status` command.

If the person reopens the session, leave the waiter running and check `status` for pickup. If the terminal is closed and headless work is wanted, check the `Message:` line in `status`. If the queue accepted the message and pickup is still unconfirmed, cancel the send and wait for cancellation to finish. If cancellation still reports unconfirmed pickup, use `resume --session` with a status question. The queued message can still arrive, so avoid resending it.

Each session can have one open send job. `send --follow-up JOB` queues a correction for the next turn boundary while the original Codex send is running and the queue has accepted the original message. This includes messages a turn has already taken. It creates no new job and collects no reply. Use the live terminal to stop work already in progress. If the assignment depends on a decision, ask for the decision in its own message before sending the assignment.

For a correction, use the original job ID, its state root, and the correction text in the follow-up command.

```bash
OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" --state-dir "<original-state-root>" send --follow-up "<original-job-id>" --stdin <<'OUTSOURCE_TASK_EOF'
<correction text>
OUTSOURCE_TASK_EOF
```

The job waits for a reply or cancellation by default. `--reply-timeout` ends the wait with `reply_timeout`. Preserve the message text verbatim.
