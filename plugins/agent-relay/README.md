# agent-relay

A self-contained plugin for delegating bounded tasks from Claude Code or Codex through the OpenCode CLI, the Codex CLI, or the Claude Code CLI. All three backends use the same detached SQLite job lifecycle.

## Supported execution

- OpenCode jobs select the subscription or direct API route with `--route sub` or `--route api`; `--zen` and `--go` apply only to the subscription route.
- Codex jobs use `codex exec --json`, pass task text through stdin, require current-turn terminal evidence, and continue the exact thread recorded by the parent job.
- New jobs require an explicit `--backend opencode|codex|claude`; OpenCode also requires an explicit route, and the Claude route is optional.
- Claude jobs run `claude -p` headless under the same job lifecycle.
  - Without `--route`, the launcher picks `sub` when a Claude subscription login is detected, otherwise `api` when `ANTHROPIC_API_KEY` is set, and otherwise fails before launch. The handoff marks an automatic choice `(default)`, and the job records the resolved route.
  - Route `sub` removes `ANTHROPIC_API_KEY` from the backend environment, route `api` removes `CLAUDE_CODE_OAUTH_TOKEN`, and both remove gateway and third-party provider overrides. A job whose reported credential source differs from its route fails with `route_mismatch`.
  - Read-only is the default: `--safe-mode --restricted --strict-mcp-config` and tools limited to Read, Grep, and Glob.
    - Bash is limited to a prefix-matched allow list of read-only Git commands: `status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `merge-base`, `blame`, and `branch --show-current`.
    - Deny rules block options that write files or run external programs (`--output`, `--ext-diff`, `--textconv`, `--open-files-in-pager`), redirection, pipes, and command chaining or substitution.
    - User plugins, hooks, skills, MCP servers, user settings, and repository `CLAUDE.md` are not loaded in read-only jobs; only Claude Code's built-in plugins load.
  - `--write` selects `acceptEdits` and loads the user's full Claude configuration. Shell commands not already allowed by the user's settings are denied rather than prompted. `--zen` and `--go` are rejected.
- Jobs default to backend-specific read-only modes. Codex read-only is enforced by its sandbox; OpenCode selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them. Configure OpenCode to deny shell for the plan agent when enforcement is required. Use `--write` only for authorized edits; a continuation returns to the backend's read-only mode unless `--write` is repeated.
- OpenCode relay jobs apply the adapter's idle timeout and separate-session retry policy. Each wrapper runs one invocation when called directly, outside the relay.
- Claude commands and launcher agents, and Codex skills, can select any of the three backends.

## Setup

Install the plugin in Claude Code or Codex. For OpenCode jobs, install and configure the OpenCode CLI, then run the OpenCode setup check. For Codex jobs, run `bash "<plugin-root>/scripts/codex-setup.sh"`; it checks Codex availability and required help options without requiring OpenCode or running a task. For Claude jobs, run `bash "<plugin-root>/scripts/claude-setup.sh"`; it checks the Claude Code CLI version and required help options without logging in or running a task. Login status is read at launch when no `--route` is given or when `--route sub` is requested.

## Usage

The job manager requires a backend and, for OpenCode, a route:

    python3 "<plugin-root>/scripts/relay-job.py" run --backend opencode --route sub --dir /path/to/repo --label "Review changes" --stdin

Provide the task on stdin. Use `--route api` for a direct provider API. Use `--zen` or `--go` only with `--route sub`. OpenCode accepts model aliases and full provider/model IDs; set `RELAY_MODEL_CONFIG` or create `$XDG_CONFIG_HOME/agent-relay/config.json` to define aliases.

Codex jobs use `codex exec --json` and are read-only by default. The relay passes `--sandbox read-only` for new jobs and sets `sandbox_mode="read-only"` for resumed jobs, so Codex's sandbox enforces the mode:

    python3 "<plugin-root>/scripts/relay-job.py" run --backend codex --dir /path/to/repo --stdin

Add `--write` only for an authorized edit. `--model` and `--effort` map to Codex model and reasoning-effort controls. Codex 0.163 JSONL contains no command-execution items, so the event stream alone does not expose sandbox enforcement; authorized rollout logs confirmed writes failed in fresh and resumed read-only jobs.

Use `--service-tier default` to request Standard for a Codex worker while the calling session stays Fast:

    python3 "<plugin-root>/scripts/relay-job.py" run --backend codex --service-tier default --dir /path/to/repo --stdin

`--service-tier fast` requests Fast. Other nonempty values, such as `priority`, `flex`, or `ultrafast`, are forwarded to the installed Codex CLI; tier availability depends on Codex, the selected model, and the account. The relay passes the value as a quoted `-c service_tier="..."` override, stores it in the job's `options.service_tier`, and shows the requested tier in the handoff. Omitting the option on a new job leaves the worker's normal Codex configuration in effect. The option applies only to Codex `run` and `resume`; `send` uses the live session's tier.

Add `--network` with `--write` when the worker itself must reach the network, for example to run a check on a server over SSH:

    python3 "<plugin-root>/scripts/relay-job.py" run --backend codex --write --network --dir /path/to/repo --stdin

The relay passes `-c sandbox_workspace_write.network_access=true`. Codex applies that setting only to its workspace-write sandbox, so the relay refuses `--network` without `--write`. With it, the worker can reach any host the machine can, with the user's credentials and open connections, so request it per job. A resume never inherits it.

Claude jobs are read-only by default. The route is optional, so omit it to let the launcher choose and read the `(default)` marker in the handoff:

    python3 "<plugin-root>/scripts/relay-job.py" run --backend claude --dir /path/to/repo --stdin

Claude `--model` is passed verbatim, and `--effort` accepts `low`, `medium`, `high`, `xhigh`, or `max`.

A detached launch prints the job ID, backend, resolved state root, and exact `wait`, `result`, and `cancel` commands to stderr. A launch returns after starting the detached supervisor; use `wait` and then `result` to collect the response after the launcher exits. `--wait` performs collection inline and prints the recovery commands first.

Continue a recorded session by relay job ID and provide new task text:

    python3 "<plugin-root>/scripts/relay-job.py" --state-dir "<state-root>" resume <job-id> --stdin

Resume inherits the parent's backend, route, workspace, model, effort, and requested Codex service tier. Set a new model, effort, or `--service-tier` explicitly when needed; `--service-tier default` switches a Fast worker to Standard, and subsequent resumes inherit that choice. Permission resets to the backend's read-only mode: Codex uses `sandbox_mode="read-only"`, OpenCode selects the `plan` agent, and Claude returns to its read-only flags. Claude resumes the exact recorded session with `--resume` from the recorded workspace; a parent whose stream reported a different session identity cannot be resumed. Restate `--write` only when the follow-up is authorized to edit. A session can have only one active managed writer in the shared state root.

Sessions that relay did not start, such as one opened by hand in a terminal, take a session ID instead of a job ID:

    python3 "<plugin-root>/scripts/relay-job.py" resume --session <session-id> --backend codex --stdin
    python3 "<plugin-root>/scripts/relay-job.py" send --session <session-id> --backend codex --stdin

- `resume --session` runs one headless turn in a closed session, for any backend, with the usual read-only defaults. The working directory defaults to the one Codex or Claude recorded for the session; OpenCode uses `--dir` or the current directory and needs `--route`. The relay refuses a Codex session with an unfinished turn and a Claude session that a running Claude Code process has open.
  - For Codex, add `--service-tier default` or another requested tier to override the resumed session's tier. Omitting it leaves Codex's normal resume behavior in effect.
- Use `send` for a session open in a terminal and `resume --session` for one known to be closed. `send` records the reply as the job result without a second writer. If the session line shows hours without activity, ask the person whether it is still open.
  - Codex uses `codex queue --thread <id>`. The turn uses the live session's model and permissions. Codex can take a queued message as soon as a loaded thread is idle, even after the terminal exits. An unloaded thread can take the message once the app server loads it again. After an aborted turn, the message waited until the next completed turn (observed once). A successful `codex queue` means the queue accepted the message. Use the `Message:` line in `status` to report whether the queue has accepted it and whether a turn has taken it.
  - For a detached Codex send, start the printed pickup check once at launch. If it exits 5 after 60 seconds, run the printed `status` command. Keep the regular waiter running. On a Claude host, start the regular printed `wait` command with its `--claude-waiter` option in a background Bash call. Start the pickup check in a second background Bash call using the printed command, which omits `--claude-waiter`.
  - If the person reopens the session, leave the waiter running and check `status` for pickup. If the terminal is closed and headless work is wanted, check the `Message:` line in `status`. If the queue accepted the message and pickup is still unconfirmed, cancel the send and wait for cancellation to finish. If cancellation still reports unconfirmed pickup, use `resume --session` with a status question. The queued message can still arrive, so avoid resending it.
  - Each session can have one open send job. `send --follow-up JOB` queues a correction for the next turn boundary while the original Codex send is running and the queue has accepted the original message. This includes messages a turn has already taken. It creates no new job and collects no reply. Use the live terminal to stop work already in progress. If the assignment depends on a decision, ask for the decision in its own message before sending the assignment. Set `--state-dir` to the original job's state root.
  - OpenCode uses `opencode run --attach <url> --session <id>` against a server started with a known port (`--attach` is required). Claude Code has no command for messaging a running interactive session, so `send` rejects Claude.

## Host commands

Claude commands are `/agent-relay:setup`, `/agent-relay:run`, `/agent-relay:review`, `/agent-relay:adversarial-review`, `/agent-relay:status`, `/agent-relay:result`, `/agent-relay:resume`, `/agent-relay:send`, and `/agent-relay:cancel`. Claude launcher agents are `relay-opencode-sub`, `relay-opencode-api`, `relay-codex`, and `relay-claude`.

Codex skills are `$agent-relay:relay-setup`, `$agent-relay:relay-run`, `$agent-relay:relay-review`, `$agent-relay:relay-adversarial-review`, `$agent-relay:relay-status`, `$agent-relay:relay-result`, `$agent-relay:relay-resume`, `$agent-relay:relay-send`, and `$agent-relay:relay-cancel`. Setup and new work require an explicit backend choice. OpenCode requires a route, Claude accepts an optional route, and Codex rejects route options.

## State and collection

The state root resolves in this order: global `--state-dir PATH`, `RELAY_JOB_STATE_DIR`, `$XDG_STATE_HOME/agent-relay`, then `$HOME/.local/state/agent-relay`. The selected path must be absolute. Use a local state directory outside Dropbox or shared network directories; host plugin-data variables do not select the relay root.

SQLite stores lifecycle metadata at `jobs.sqlite3` in WAL mode. Job artifacts live under `jobs/<uuid>/`. Task, output, event, response, and diagnostic artifacts are kept separately, and Codex's raw JSONL is retained in stdout.

`status --json <job-id>` reports the recorded job, attempts, and notification state. `result <job-id>` prints the final response when available, else labeled partial stdout. Use `result --stderr` for diagnostics and `result --events` for lifecycle events. `status --all` removes the current conversation filter; `status --dir PATH` filters by canonical workspace.

`prune --older-than DAYS` explicitly removes artifacts for old terminal jobs that have no active session claim or pending notification. Job metadata and continuation links remain.

`wait` exit codes are 0 done, 1 unknown job or usage error, 2 failed, 3 cancelled, 4 crashed, 5 timeout, 6 ownership unresolved, and 7 storage unavailable or contended. A wait timeout leaves the job running.

## Notifications

Codex-host jobs attempt one `codex queue` notification when an originating thread is recorded. Status records `sent`, `failed`, `uncertain`, or `pending` separately from execution outcome. `sent` means the CLI returned success; it does not by itself verify delivery. Receipt and automatic re-invocation were confirmed once for an idle thread.

Claude background waiters record local registration and completion, while waiter delivery status remains uncertain. Per job, the relay cannot observe whether Claude re-invoked the originating conversation; re-invocation was verified once in a live check. Use the printed manual `wait`, `result`, and `cancel` commands when a notification is missing or unavailable.

## Verification

CI passed on Ubuntu 22.04/Python 3.8, Ubuntu/Python 3.12, and macOS/Python 3.12. Bash syntax passed in the matrix, and ShellCheck passed on Linux.

Live checks ran on Linux against Codex CLI 0.163.0 and OpenCode's subscription route. Both backends passed authorized edits, WAL/status concurrency, and collection after launcher exit; Codex event shape and delivery to an idle thread passed with user-confirmed receipt and automatic re-invocation. Claude background-waiter re-invocation was verified once. Claude subscription-route live checks passed on 2026-10-20; the verified cases are listed after the commands below. To inspect or repeat bounded live checks after confirming the isolated workspace and prompts:

    RELAY_LIVE_CHECKS=1 bash tests/live/live-check.sh --backend codex
    RELAY_LIVE_CHECKS=1 bash tests/live/live-check.sh --backend opencode

To repeat the optional Codex queue check, add `--notify-thread UUID` for an idle thread you control. A CLI-reported `sent` result still requires confirming the message arrived in that thread.

Claude subscription-route live checks ran on 2026-10-20 with claude 2.1.304 and Haiku. They verified:

- read-only jobs denied a shell write (`touch`), `git diff --output=<file>`, and output redirection, recorded by Claude as permission denials, on both fresh and resumed jobs;
- read-only Git (`git log`, `git status`) ran from a repository subdirectory;
- read-only jobs loaded only Claude Code's built-in plugins, with no user plugins, MCP servers, or user settings;
- write jobs edited files with the full user configuration, including hooks, loaded;
- resume kept the exact session and reset to read-only;
- cancellation left no process in the job's process group;
- the stream reported a subscription credential and a first-party provider;
- launching a Claude job from inside a Claude Code session worked.

Live runs are billable.

## KNOWN-LIMITATIONS

- Authorized rollout logs confirmed that Codex read-only write attempts failed in fresh and resumed jobs, but Codex 0.163 JSONL contains no command-execution items and does not expose those results. OpenCode's live read-only check created a file with a shell command; its `plan` agent is advisory, so shell-write enforcement depends on OpenCode permissions denying shell for that agent.
- Cancelling an OpenCode job stops OpenCode and its managed process group, but tool commands it starts in their own session can survive. Codex tool commands run outside the relay's group and were observed to stop when Codex was cancelled; child cleanup relies on Codex itself, and a hard kill of Codex could leave them.
- Processes that deliberately leave the managed process group are outside the cancellation guarantee; unsupported platforms fail clearly rather than signaling sampled PIDs.
- Shell wrappers run one attempt when used directly. Retry handling belongs to the relay supervisor.
- OpenCode model aliases now use `RELAY_MODEL_CONFIG` or `$XDG_CONFIG_HOME/agent-relay/config.json` (default `$HOME/.config/agent-relay/config.json`). `OC_HELPER_CONFIG` remains a compatibility override.
- OpenCode's text wrapper does not produce a structured event stream, so its events artifact is empty.
- The Claude API-key route is not yet verified by live runs. Live runs are billable.
- From a sandboxed Codex session, `run` and `resume` need approval to run outside the sandbox, because the shared state root and backend network access lie outside it. A Claude job launched this way on 2026-10-20 completed read-only with its shell write denied, and the Codex queue notification arrived.
- Claude read-only mode is application-level enforcement inside Claude Code, not an OS sandbox. Live checks covered only the write attempts listed under Verification; other deny rules are not separately verified.
  - Helpers defined in Git configuration files (for example `diff.external` or a textconv driver) can still run programs in read-only jobs, although inherited helper variables such as `GIT_EXTERNAL_DIFF` are removed.
- Claude billing-route checks read the reported credential source and, when reported, the provider, which must be first-party.
  - Write jobs load the full user configuration, so a settings-supplied endpoint override (for example `ANTHROPIC_BASE_URL` in a settings `env` block) or managed settings is not detected. Read-only jobs ignore user settings files.
- `resume --session` cannot tell that a Codex or OpenCode session is open but idle in a terminal; a headless turn there writes to the session alongside the terminal. Use `send` for open sessions.
- A Codex `send` matches its turn by the message text, so two identical messages queued to one session at once can be attributed to each other. Cancelling a Codex `send` stops the relay wait. A queued message can still arrive. Avoid sending the same message again while it remains queued.

## License

GPL-3.0-or-later; see `LICENSE`.
