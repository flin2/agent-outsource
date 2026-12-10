---
name: outsource-send
description: Send a message to a live Codex or OpenCode session that agent-outsource did not start, and collect its reply.
---

For a new send, ask for the backend, the session ID, and the message text if any is missing. For OpenCode also ask for the URL of the running OpenCode server. Then run the new send with:

```bash
OUTSOURCE_JOB_HOST=codex python3 "<plugin-root>/scripts/outsource-job.py" send --backend <codex|opencode> --session "<session-id>" [--attach <url>] [--reply-timeout <seconds>] --stdin <<'OUTSOURCE_TASK_EOF'
<message text>
OUTSOURCE_TASK_EOF
```

`send` delivers the message into the live session and records the reply as the job result; nothing else writes to the session. For Codex the job manager runs `codex queue --thread <id>` and waits in the session's rollout for the turn that took the message; that turn uses the live session's own model and permissions, so `--model`, `--effort`, and `--write` are rejected, and cancelling the job does not withdraw a queued message. For OpenCode the job manager runs `opencode run --attach <url> --session <id>` (`--server <url>` on OpenCode 2, after checking that the server has the session) against a server started with a known port, using the `plan` agent unless `--write` is authorized. Claude is not supported, because Claude Code has no command for messaging a running interactive session; use `resume --session` for a closed Claude session. Antigravity is also unsupported by `send`; use `resume --session` for a closed Antigravity conversation. Preserve the message text verbatim. Return the handoff's job ID, backend, state root, and exact wait, result, and cancel commands.

Use `send` for a session open in a terminal and `resume --session` for one known to be closed. If the session line shows hours without activity, ask the person whether it is still open.

Codex can take a queued message as soon as a loaded thread is idle, even after the terminal exits. An unloaded thread can take the message once the app server loads it again. After an aborted turn, the message waited until the next completed turn (observed once). A successful `codex queue` means the queue accepted the message. Use the `Message:` line in `status` to report whether the queue has accepted it and whether a turn has taken it.

For a detached Codex send, keep the regular waiter running and start the printed pickup check once at launch in a separate background Bash call. If the check exits 5 after 60 seconds, run the printed `status` command. When the regular waiter exits, run the printed `result` command.

On a Claude host, start the regular printed `wait` command with its `--claude-waiter` option in the first background Bash call. Use the printed pickup-check command for the second call, which omits that option.

If the person reopens the session, leave the waiter running and check `status` for pickup. If the terminal is closed and headless work is wanted, check the `Message:` line in `status`. If the queue accepted the message and pickup is still unconfirmed, cancel the send and wait for cancellation to finish. If cancellation still reports unconfirmed pickup, use `resume --session` with a status question. The queued message can still arrive, so avoid resending it.

Each session can have one open send job. `send --follow-up JOB` queues a correction for the next turn boundary while the original Codex send is running and the queue has accepted the original message. This includes messages a turn has already taken. It creates no new job and collects no reply. Use the live terminal to stop work already in progress. If the assignment depends on a decision, ask for the decision in its own message before sending the assignment.

For a correction, use the original job ID, its state root, and the correction text in the follow-up command.

```bash
OUTSOURCE_JOB_HOST=codex python3 "<plugin-root>/scripts/outsource-job.py" --state-dir "<original-state-root>" send --follow-up "<original-job-id>" --stdin <<'OUTSOURCE_TASK_EOF'
<correction text>
OUTSOURCE_TASK_EOF
```
