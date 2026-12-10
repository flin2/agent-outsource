# Changelog

## 0.6.1 — 2026-12-10

- Distribute `agent-outsource` on PyPI with the standalone `outsource` command.

## 0.6.0 — 2026-12-10

- Rename the project to `agent-outsource` and the plugin to `outsource`. The run command is now `/outsource:run` in Claude Code, `$outsource:outsource-run` in Codex, `outsource-run` in Antigravity, and `/outsource-run` in OpenCode. The Python package is now `outsource` and the entry script is `outsource-job.py`. The renamed environment variables use `OUTSOURCE_*` and `OC_OUTSOURCE_*`. The default state and configuration directories use `agent-outsource`, and the OpenCode install record is `agent-outsource-install.json`.

### Upgrading from agent-relay

Use the installed plugin directory for the shell commands below.

- Claude Code and Codex use `agent-relay/agent-relay/0.5.0` for the old version and `agent-outsource/outsource/0.6.0` for the new version, under `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/cache/` or `${CODEX_HOME:-$HOME/.codex}/plugins/cache/`, respectively.
- Antigravity CLI uses `$HOME/.gemini/config/plugins/agent-relay` for the old version and `$HOME/.gemini/config/plugins/outsource` for the new version.
- OpenCode uses `plugins/agent-relay` or `plugins/outsource` in the clone you installed that version from. If you already updated that clone, `plugins/agent-relay` is gone: set `CLONE` to the clone's path and `OLD_COPY` to the absolute path of a new directory, run `git -C "$CLONE" worktree add "$OLD_COPY" v0.5.0`, and use `$OLD_COPY/plugins/agent-relay` as the old plugin directory for step 1's shell commands and step 2. After step 2, remove that copy with `git -C "$CLONE" worktree remove "$OLD_COPY"`.

1. With the old plugin still installed, list all jobs, then collect a finished job or stop a running job using your host's commands.
   - Claude Code — `/agent-relay:status --all`, then `/agent-relay:result <job-id>` or `/agent-relay:cancel <job-id>`.
   - Codex — `$agent-relay:relay-status --all`, then `$agent-relay:relay-result <job-id>` or `$agent-relay:relay-cancel <job-id>`.
   - Antigravity CLI — `relay-status --all`, then `relay-result <job-id>` or `relay-cancel <job-id>`.
   - OpenCode — `/relay-status --all`, then `/relay-result <job-id>` or `/relay-cancel <job-id>`.

   From a shell, run `python3 scripts/relay-job.py status --all` from the old plugin's directory. Set `JOB_ID` to a job's ID, then run `python3 scripts/relay-job.py result "$JOB_ID"` or `python3 scripts/relay-job.py cancel "$JOB_ID"`. If you used `--state-dir` or `RELAY_JOB_STATE_DIR`, repeat these commands for each state directory you used: set `STATE_DIR` to its absolute path and put `--state-dir "$STATE_DIR"` before the subcommand, as in `python3 scripts/relay-job.py --state-dir "$STATE_DIR" status --all`.
2. If you installed the OpenCode commands, run `python3 scripts/opencode-install.py uninstall` from the old plugin directory you installed from while it is still present, or from the separate v0.5.0 copy above if you already updated that clone.
3. Remove the old plugin and install the new one for each host you use. Run that host's commands in order.
   - Claude Code — `claude plugin uninstall agent-relay@agent-relay`, `claude plugin marketplace remove agent-relay`, `claude plugin marketplace add flin2/agent-outsource`, `claude plugin install outsource@agent-outsource`.
   - Codex — `codex plugin remove agent-relay@agent-relay`, `codex plugin marketplace remove agent-relay`, `codex plugin marketplace add flin2/agent-outsource`, `codex plugin add outsource@agent-outsource`.
   - Antigravity CLI — `agy plugin uninstall agent-relay`, `agy plugin install https://github.com/flin2/agent-outsource/tree/main/plugins/outsource-antigravity`.
   - OpenCode — after step 2, run `python3 plugins/outsource/scripts/opencode-install.py install` from the root of a clone of the new repository.
4. Wherever you set a `RELAY_*` or `OC_RELAY_*` variable, including shell profiles and launch commands you maintain, rename it to `OUTSOURCE_*` or `OC_OUTSOURCE_*`: `RELAY_JOB_STATE_DIR`, `RELAY_MODEL_CONFIG`, `RELAY_JOB_HOST`, and `RELAY_JOB_CONVERSATION_ID` become `OUTSOURCE_JOB_STATE_DIR`, `OUTSOURCE_MODEL_CONFIG`, `OUTSOURCE_JOB_HOST`, and `OUTSOURCE_JOB_CONVERSATION_ID`.
5. If you have a `config.json` in the old default configuration directory, move it with `mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/agent-outsource" && mv -i "${XDG_CONFIG_HOME:-$HOME/.config}/agent-relay/config.json" "${XDG_CONFIG_HOME:-$HOME/.config}/agent-outsource/config.json"`. If `OUTSOURCE_MODEL_CONFIG` (renamed in step 4) or `OC_HELPER_CONFIG` names the old file, set it to the new path or unset it, because a missing file silently gives no model aliases.
6. If you ran `oc-setup.sh link DIR`, set `DIR` to the same directory and run `bash scripts/oc-setup.sh link "$DIR"` from the new plugin's directory. This replaces the links that point at the old package.
7. Keep the old job history at its original absolute path because jobs store absolute paths. If you used the old default, set `OLD_STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/agent-relay"`; otherwise set it to your original state's absolute path. Set `JOB_ID` to the job's ID, then from the new plugin's directory run `OUTSOURCE_JOB_STATE_DIR="$OLD_STATE_DIR" python3 scripts/outsource-job.py result "$JOB_ID"` or `python3 scripts/outsource-job.py --state-dir "$OLD_STATE_DIR" result "$JOB_ID"`.

Version 0.6.0 reads no old name, so skipping the environment or configuration steps can silently send jobs to the new default state directory and leave model aliases from the old file unresolved.

## 0.5.0 — 2026-12-07

- Add Antigravity and OpenCode as hosts, with host and conversation detection and a background waiter that lets the host resume the originating conversation. The relay records waiter completion, and `status` labels listings without a conversation ID as all conversations.
- Add the Antigravity package with ten skills and its own relay scripts. Skills resolve the package path from their location without templating.
- Add OpenCode TUI commands and an installer with `install`, `check`, and `uninstall`. Headless `opencode run` does not expand commands.
- Host live checks on 2026-12-07 verified run, resume, and cancel on both hosts. Antigravity and OpenCode waiters resumed their conversations after short jobs and after one wait past five minutes on each host. Longer waits remain unverified.
  - Antigravity used `agy` 1.5.25 in print mode (`agy -p`) with `gemini-4-hydrogen-low` and the free OpenCode Zen backend. Waiters woke the conversation after an 18-second job and after a 5 min 36 s wait. Strict package validation passed, and a scratch install listed all ten skills.
  - The OpenCode 2.4.5 TUI used free Zen model `big-pickle`. `/relay-run` recorded the host and TUI session, and the longer waiter ran 5 min 42 s. Inline `/relay-review` took about 54 seconds. Longer inline reviews depend on OpenCode's unverified foreground shell limit. `--zen` and `--go` reached their jobs, and the Go job failed because it did not offer `big-pickle`. One run completed while the model waited in the foreground.
- Generate host files from `host-src/` with `tools/generate-host-files.py`. Add `RELAY_JOB_HOST` to the Claude and Codex `send --follow-up` examples.

## 0.4.1 — 2026-12-07

- The OpenCode backend works with OpenCode 2, whose `opencode run` no longer accepts `--dir`, `--variant`, `--attach`, or `--dangerously-skip-permissions`. The wrapper reads the installed CLI's `run --help` and keeps the older flags where they are still listed. On OpenCode 2 it runs `opencode` in the job's directory, passes effort as `provider/model#variant` (so `--effort` needs `--model`), and maps `OC_SKIP_PERMISSIONS=1` to `--auto`. `send` connects with `--server`. Model shortcuts resolve against the full `opencode models` listing. The completion reason and model are read through `opencode session export` when OpenCode's old message table is absent. `--zen` or `--go` without `--model` now refuses on OpenCode 2, because its `debug config` no longer reports a default model; pass `--model`.
- On OpenCode 2, `opencode run --session ID` creates a session that does not exist, so a resume, a retry, `--resume-latest`, and `send` now first check that the session exists and fail instead of continuing in a new, empty session.
- Live check on 2026-12-06 with OpenCode 2.4.5 and a free Zen model: a read-only run completed with its session and finish reason recorded, a job resume continued the same session, and an external resume of an unknown session was refused without creating one. `send` against OpenCode 2 and every OpenCode 1 path are covered by fixture tests only.

## 0.4.0 — 2026-12-06

- Add the Antigravity backend, setup check, launcher, and host surfaces. A 2026-12-06 subscription-route live check verified fresh and resumed read-only write denials, an authorized edit, permission reset, conversation continuity, cancellation, collection, and read-only Git from a subdirectory. Saved user allow rules, hooks, route attribution and the `api` route, `/tmp` handling when `TMPDIR` points elsewhere, launch from a Codex host, and external `resume --session` remain unverified. Read-only jobs load the user's MCP servers and plugins; plan mode's handling of their tools is unverified.

## 0.3.0 — 2026-12-01

- Codex `send` shows queue acceptance and turn pickup in `status`, prints a pickup check for detached sends, and reports the last observed message phase on cancellation or reply timeout. A conflicting launch identifies the job holding the session. `send --follow-up` queues a correction while the original send is running after queue acceptance. External Codex resume handoffs show the sandbox mode and `approval_policy: never`. Fixture tests cover these send behaviors and both resume sandbox modes. The live check on 2026-12-01 used Codex CLI 0.170.0 in the terminal and 0.172.0 for relay commands. The relay collected the open-session reply and recorded a pickup after terminal exit while the app server still held the thread. After unload, a new message stayed queued through cancellation. Headless resume picked it up and returned its reply.
- Codex `run` and both forms of `resume` accept `--network` together with `--write`. The relay passes `-c sandbox_workspace_write.network_access=true`, so the worker's sandboxed commands can open network connections. The flag is refused without `--write` and for other backends, is recorded in the job's `options.network`, is shown in the handoff, and is never inherited by a resume. Live check on 2026-11-18 (Codex CLI 0.170.0, Linux): with the override a workspace-write worker reached a server over SSH, and a read-only worker did not.
- Codex `run` and both forms of `resume` accept `--service-tier VALUE`, including `default` for Standard and `fast` for Fast, independently of the calling session. The request is stored in job options, shown in the handoff, and inherited by job-ID resumes unless overridden. Omitting it preserves existing Codex behavior; other backends and live-session `send` do not accept the option. Fixture tests cover argument forwarding, persistence, inheritance, overrides, and older jobs without the field.
- `resume --session <id> --backend <backend>` continues a session that relay did not start, as one headless turn, for Codex, OpenCode, and Claude. The working directory defaults to the one the session recorded (Codex and Claude). The relay refuses a Codex session with an unfinished turn and a Claude session that a running Claude Code process has open, and refuses to resume a `send` job headlessly.
- `send --session <id> --backend codex|opencode` delivers a message into a live session and records its reply as the job result. Codex uses `codex queue` and waits in the session rollout for the turn that took the message; OpenCode uses `opencode run --attach <url> --session <id>`. Claude is rejected because Claude Code has no command for messaging a running interactive session. New `/agent-relay:send` command and `relay-send` Codex skill.
- The live check on 2026-11-14 used a Codex CLI session opened by hand in a terminal. `send` delivered the message, the terminal session answered, and the job recorded the reply. Fixture tests covered `resume --session` and OpenCode `send` at that point.

## 0.2.0 — 2026-10-20

- Adds the Claude Code CLI backend: `relay-job.py run --backend claude` runs `claude -p` headless under the same detached job lifecycle, with the `relay-claude` launcher agent and the `scripts/claude-setup.sh` help-level readiness check.
- The Claude route is optional: `--route sub` uses a subscription login and `--route api` uses `ANTHROPIC_API_KEY`. When omitted, the launcher picks one and records the resolved route on the job; `--zen` and `--go` are rejected. A credential source that differs from the selected route fails the job with `route_mismatch`.
- Claude jobs are read-only by default (`--safe-mode --restricted --strict-mcp-config`, Read, Grep, Glob, and a prefix-matched allow list of read-only Git commands with deny rules for file-writing and external-program options); `--write` selects `acceptEdits`. Resume targets the recorded session and returns to read-only unless `--write` is restated.
- Claude commands, Codex skills, runtime contracts, and documentation name the Claude backend and its rules. Package validation checks the new files and requires every backend surface that names OpenCode and Codex to name Claude.
- Claude subscription-route live checks passed on 2026-10-20 (claude 2.1.304, Haiku): denials for `touch`, `git diff --output`, and output redirection on fresh and resumed read-only jobs; read-only Git from a subdirectory; built-in-only plugin loading in read-only jobs; full-configuration write jobs; exact-session resume; cancellation cleanup; and launch from inside a Claude Code session or a Codex session (approved to run outside its sandbox), including Codex queue notification. The API-key route is not yet verified, and Git configuration helpers can still run programs in read-only jobs. Live runs are billable.
- The adapter interface gains `Invocation.env_remove` and `Adapter.resolve_launch`, so a backend can drop inherited variables and resolve launch options once; OpenCode and Codex behavior is unchanged.
- macOS process-group membership runs `/bin/ps` explicitly, so a job launched with an empty or unusual PATH no longer ends `crashed` after a startup failure, and a fast-exiting trampoline is still classified as a startup failure.
- The live-check script reports setup failures with a nonzero exit and keeps user Git hooks out of its fixture repository.

## 0.1.0 — 2026-10-20

- Stage 1 packages the OpenCode subscription and direct API wrappers, model and session helpers, and the independent Claude Code and Codex plugin surfaces.
- Stage 2 replaces file-backed status with a schema-versioned SQLite WAL lifecycle store, detached supervisor and process-group ownership, confirmed cancellation, crash reconciliation, and explicit artifact pruning.
- Stage 3 adds the Codex JSONL execution adapter, current-turn terminal classification, explicit read-only and write modes, and exact-session continuation.
- Stage 4 adds backend selection across Claude commands and Codex skills, persistent manual collection commands, Codex queue delivery records, and Claude waiter registration and completion records.
- OpenCode idle and truncation retries run as separate supervisor-managed attempts; wrappers perform one invocation when called directly.
- macOS guards observe held leader exits with kqueue and report the final reap status.
- Stage 5 now preserves kqueue exit events delivered during registration, checks each shell file independently, and retains Codex write-denial checks when JSONL command events are available.
- Stage 5 live checks identify cancellation fixtures by a unique host-visible command token, classify OpenCode tool children that escape the managed group as a known gap, and skip Codex 0.163 permission enforcement when JSONL contains no command items.
- Stage 5 follow-up matches the cancellation fixture by both its unique token and the `sleep` command name, and reports successful OpenCode plan-agent shell writes as a known gap before removing the probe file.
- State, output, event, and notification outcomes remain separate so a successful task result does not depend on callback delivery.
- Stage 5 added the cross-platform CI matrix and opt-in live-check script; live checks ran on Linux against Codex CLI 0.163.0 and OpenCode's subscription route, with both passing authorized edits, WAL/status concurrency, and collection after launcher exit.
- CI passed on Ubuntu 22.04/Python 3.8, Ubuntu/Python 3.12, and macOS/Python 3.12. Codex event shape and idle-thread queue delivery were verified, including receipt confirmation; Claude background-waiter re-invocation was verified once. Per job, the relay cannot observe whether Claude re-invoked the originating conversation.
- Accepted limitations remain: OpenCode read-only uses an advisory `plan` agent unless OpenCode permissions deny shell; OpenCode tool commands can survive cancellation in their own sessions; Codex tool-child cleanup relies on Codex itself.
- Codex jobs whose fresh run reports conflicting thread identities clear the stored identity and cannot be continued, including older records that still store one.
- Only busy or locked SQLite errors are retried; read-only, corrupt, or I/O storage failures end the job's retry path while process-group cleanup proceeds and the reason is logged.
- Notification rows abandoned by an exited supervisor or Claude waiter settle as uncertain, and reconciliation-created outcomes record uncertain delivery directly, so pruning is no longer blocked by stale pending rows.
- The OpenCode API and subscription wrappers share one runner, `oc-run.sh`, without changing their options or exit status.
