---
description: Show agent-outsource jobs for this conversation or inspect one job, including notification state.
argument-hint: '[job-id] [--all] [--dir PATH] [--json]'
disable-model-invocation: true
allowed-tools: Bash(python3:*)
---

!`OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" status $ARGUMENTS`

Present the actual output. By default it lists this conversation's jobs across the shared state root; `--all` removes the conversation filter and `--dir` filters by canonical workspace. The notification column or field reports delivery state separately from execution state; a sent notification does not certify the result. For an unknown ID, say so and suggest listing jobs.

For a Codex send, use the `Message:` line to report whether the queue has accepted the message and whether a turn has taken it. `running` alone describes the agent-outsource job. Codex can take a queued message as soon as a loaded thread is idle, even after the terminal exits. An unloaded thread can take the message once the app server loads it again. After an aborted turn, the message waited until the next completed turn (observed once).

Use `send` for a session open in a terminal and `resume --session` for one known to be closed. If the session line shows hours without activity, ask the person whether it is still open.

For a detached Codex send, start the printed pickup check once at launch. If it exits 5 after 60 seconds, run the printed `status` command. Keep the regular waiter running. On a Claude host, start the regular printed `wait` command with its `--claude-waiter` option in a background Bash call. Start the pickup check in a second background Bash call using the printed command, which omits `--claude-waiter`.

If the person reopens the session, leave the waiter running and check `status` for pickup. If the terminal is closed and headless work is wanted, check the `Message:` line in `status`. If the queue accepted the message and pickup is still unconfirmed, cancel the send and wait for cancellation to finish. If cancellation still reports unconfirmed pickup, use `resume --session` with a status question. The queued message can still arrive, so avoid resending it.

`send --follow-up JOB` queues a correction for the next turn boundary while the original Codex send is running and the queue has accepted the original message. This includes messages a turn has already taken. It creates no new job and collects no reply. Use the live terminal to stop work already in progress. If the assignment depends on a decision, ask for the decision in its own message before sending the assignment.
