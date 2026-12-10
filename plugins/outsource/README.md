# agent-outsource

A self-contained plugin for delegating bounded tasks from Claude Code, Codex, Antigravity CLI, or OpenCode through the OpenCode CLI, the Codex CLI, the Claude Code CLI, or the Antigravity CLI. All four backends use the same detached SQLite job lifecycle, and each host can select any of them.

Contents:

- [Setup](#setup)
- [Start a job](#start-a-job)
- [Backends](#backends): [OpenCode](#opencode), [Codex](#codex), [Claude](#claude), [Antigravity](#antigravity)
- [Hosts](#hosts)
- [Continue a job](#continue-a-job)
- [Sessions that agent-outsource did not start](#sessions-that-agent-outsource-did-not-start)
- [Host commands](#host-commands)
- [State and collection](#state-and-collection)
- [Notifications](#notifications)
- [Verification](#verification)
- [Known limitations](#known-limitations)

## Setup

Install the plugin for your [host](#hosts). In the commands below, `<plugin-root>` is the directory that holds this file.

Each backend has a readiness check, and none of them runs a task.

| Backend | Check | What it does |
| --- | --- | --- |
| OpenCode | `bash "<plugin-root>/scripts/oc-setup.sh"` | Checks the OpenCode CLI and its configured credentials. Install and configure the OpenCode CLI first. |
| Codex | `bash "<plugin-root>/scripts/codex-setup.sh"` | Checks Codex availability and required help options. It does not require OpenCode. |
| Claude | `bash "<plugin-root>/scripts/claude-setup.sh"` | Checks the Claude Code CLI version and required help options, without logging in. Login status is read at launch instead, when no `--route` is given or when `--route sub` is requested. |
| Antigravity | `bash "<plugin-root>/scripts/antigravity-setup.sh"` | Checks the version and required help options, without reading credentials. |

## Start a job

`run` starts a new job. It requires a backend and, for OpenCode, a route:

```sh
python3 "<plugin-root>/scripts/outsource-job.py" run --backend opencode --route sub --dir /path/to/repo --label "Review changes" --stdin
```

- `--backend` is one of `opencode`, `codex`, `claude`, or `antigravity`. It is always explicit for new work.
- The task text comes from exactly one source: stdin with `--stdin`, a file with `--task-file PATH`, or words after the options.
- `--dir` sets the working directory and defaults to the current one. `--label` names the job in listings.
- Jobs default to the backend's read-only mode. Use `--write` only for authorized edits; a continuation returns to read-only unless `--write` is repeated.

### What a launch prints

- A detached launch prints the job ID, backend, resolved state root, and exact `wait`, `result`, and `cancel` commands to stderr.
- The launch returns after starting the detached supervisor. Use `wait` and then `result` to collect the response after the launcher exits.
- `--wait` performs collection inline and prints the recovery commands first.

### Options by backend

| Option | OpenCode | Codex | Claude | Antigravity |
| --- | --- | --- | --- | --- |
| `--route` (`sub` or `api`) | Required | Rejected | Optional; chosen automatically when omitted | Optional; defaults to `sub` |
| `--zen`, `--go` | Only with `--route sub` | Rejected | Rejected | Rejected |
| `--model` | An alias or a full provider/model ID | Maps to the Codex model control | Passed verbatim | Passed verbatim |
| `--effort` | Passed as the OpenCode variant (`provider/model#variant` on OpenCode 2, which needs `--model`) | Maps to the Codex reasoning-effort control | `low`, `medium`, `high`, `xhigh`, or `max` | `low`, `medium`, `high`, `xhigh`, or `max`, passed verbatim |
| `--service-tier` | Rejected | Optional | Rejected | Rejected |
| `--network` | Rejected | Only with `--write` | Rejected | Rejected |

## Backends

### OpenCode

- **Routes.** `--route sub` selects the subscription route and `--route api` a direct provider API. `--zen` and `--go` apply only to the subscription route.
- **Models.** OpenCode accepts model aliases and full provider/model IDs. Define aliases in the file named by `OUTSOURCE_MODEL_CONFIG`, or in `$XDG_CONFIG_HOME/agent-outsource/config.json` (default `$HOME/.config/agent-outsource/config.json`). `OC_HELPER_CONFIG` remains a compatibility override.
- **Read-only.** The job manager selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them. Configure OpenCode to deny shell for the plan agent when enforcement is required.
- **Retries.** For OpenCode jobs, the job manager applies the adapter's idle timeout and separate-session retry policy. Each wrapper script runs one invocation when called directly, outside the job manager.

### Codex

- **Execution.** Codex jobs use `codex exec --json`, pass task text through stdin, require current-turn terminal evidence, and continue the exact thread recorded by the parent job.
- **Read-only.** The job manager passes `--sandbox read-only` for new jobs and sets `sandbox_mode="read-only"` for resumed jobs, so Codex's sandbox enforces the mode.

```sh
python3 "<plugin-root>/scripts/outsource-job.py" run --backend codex --dir /path/to/repo --stdin
```

#### Service tier

Use `--service-tier default` to request Standard for a Codex worker while the calling session stays Fast:

```sh
python3 "<plugin-root>/scripts/outsource-job.py" run --backend codex --service-tier default --dir /path/to/repo --stdin
```

- `--service-tier fast` requests Fast.
- Other nonempty values, such as `priority`, `flex`, or `ultrafast`, are forwarded to the installed Codex CLI. Tier availability depends on Codex, the selected model, and the account.
- The job manager passes the value as a quoted `-c service_tier="..."` override, stores it in the job's `options.service_tier`, and shows the requested tier in the handoff.
- Omitting the option on a new job leaves the worker's normal Codex configuration in effect.
- The option applies only to Codex `run` and `resume`; `send` uses the live session's tier.

#### Network access

Add `--network` with `--write` when the worker itself must reach the network, for example to run a check on a server over SSH:

```sh
python3 "<plugin-root>/scripts/outsource-job.py" run --backend codex --write --network --dir /path/to/repo --stdin
```

- The job manager passes `-c sandbox_workspace_write.network_access=true`. Codex applies that setting only to its workspace-write sandbox, so the job manager refuses `--network` without `--write`.
- With it, the worker can reach any host the machine can, with the user's credentials and open connections, so request it per job.
- A resume never inherits it.

### Claude

Claude jobs run `claude -p` headless under the same job lifecycle.

```sh
python3 "<plugin-root>/scripts/outsource-job.py" run --backend claude --dir /path/to/repo --stdin
```

- **Route.** The route is optional.
  - Without `--route`, the launcher picks `sub` when a Claude subscription login is detected, otherwise `api` when `ANTHROPIC_API_KEY` is set, and otherwise fails before launch.
  - The handoff marks an automatic choice `(default)`, and the job records the resolved route.
  - Route `sub` removes `ANTHROPIC_API_KEY` from the backend environment, route `api` removes `CLAUDE_CODE_OAUTH_TOKEN`, and both remove gateway and third-party provider overrides.
  - A job whose reported credential source differs from its route fails with `route_mismatch`.
- **Read-only.** The default is `--safe-mode --restricted --strict-mcp-config` with tools limited to Read, Grep, and Glob.
  - Bash is limited to a prefix-matched allow list of read-only Git commands: `status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `merge-base`, `blame`, and `branch --show-current`.
  - Deny rules block options that write files or run external programs (`--output`, `--ext-diff`, `--textconv`, `--open-files-in-pager`), redirection, pipes, and command chaining or substitution.
  - User plugins, hooks, skills, MCP servers, user settings, and repository `CLAUDE.md` are not loaded in read-only jobs; only Claude Code's built-in plugins load.
- **Write.** `--write` selects `acceptEdits` and loads the user's full Claude configuration. Shell commands not already allowed by the user's settings are denied rather than prompted.

### Antigravity

```sh
python3 "<plugin-root>/scripts/outsource-job.py" run --backend antigravity --dir /path/to/repo --stdin
```

- **Route.** `--route` is optional and defaults to `sub`.
  - Route `sub` removes `GEMINI_API_KEY`, `GOOGLE_API_KEY`, and `AGY_ADC_AUTH` from the backend environment.
  - Route `api` requires `GEMINI_API_KEY` and removes `AGY_ADC_AUTH`.
  - The route is recorded and inherited on continuation. There is no post-run route check, and settings can name another authentication method.
- **Read-only.** The job manager uses application-level `--mode plan` with session settings that explicitly deny `write_file(*)`.
  - Anchored regex allow rules limit Git to a fixed set of read-only subcommands and options. Git calls outside the allow list end the job with `permission_denied`.
  - The job manager sets `TMPDIR`, `TMP`, and `TEMP` to a job-private directory under the job artifacts.
  - A soft denial ends the turn and fails the job with `permission_denied`. A hard denial blocks the tool call, is recorded in stderr, and allows the turn to continue.
- **Write.** `--write` selects `--mode accept-edits` with the user's saved permission rules and full configuration.
- **Task text.** It is limited to 100 KiB UTF-8 and visible in the process table.

## Hosts

| Host | Install | Completion notice | Manual collection |
| --- | --- | --- | --- |
| Claude Code | `claude plugin marketplace add flin2/agent-outsource`, then `claude plugin install outsource@agent-outsource` | Background waiter; the host resumes the conversation when it exits. | `/outsource:status`, then `/outsource:result <job-id>`, or the printed `wait` and `result` commands. |
| Codex | `codex plugin marketplace add flin2/agent-outsource`, then `codex plugin add outsource@agent-outsource` | `codex queue` to the recorded thread. | `$outsource:outsource-status`, then `$outsource:outsource-result <job-id>`, or the printed commands. |
| Antigravity CLI | `agy plugin install https://github.com/flin2/agent-outsource/tree/main/plugins/outsource-antigravity` | Background waiter; the host resumes the conversation when it exits. | `outsource-status`, then `outsource-result`, or the printed commands. |
| OpenCode | From a clone or installed copy, run `python3 "<plugin-root>/scripts/opencode-install.py" install`. | Background waiter; the host resumes the conversation when it exits. | `/outsource-status`, then `/outsource-result <job-id>`, or the printed commands. |

- Antigravity skills are named `outsource-<command>`. OpenCode commands are `/outsource-<command>` in the TUI; headless `opencode run` does not expand them.
- Rerun the OpenCode installer after every package update: plugin caches put the version in the package path. The installer also supports `check` and `uninstall`.

## Continue a job

Continue a recorded session by job ID and provide new task text:

```sh
python3 "<plugin-root>/scripts/outsource-job.py" --state-dir "<state-root>" resume <job-id> --stdin
```

- **Inherited.** The parent's backend, route, workspace, model, effort, and requested Codex service tier.
- **Overridable.** Set a new model, effort, or `--service-tier` explicitly when needed. `--service-tier default` switches a Fast worker to Standard, and subsequent resumes inherit that choice.
- **Reset.** Permission returns to the backend's read-only mode. Restate `--write` only when the follow-up is authorized to edit.
  - Codex uses `sandbox_mode="read-only"`.
  - OpenCode selects the `plan` agent.
  - Claude returns to its read-only flags.
  - Antigravity returns to plan mode with its anchored Git allow rules, `write_file(*)` deny rule, and job-private temp directory.
- **Session.** A session can have only one active managed writer in the shared state root.
  - Claude resumes the exact recorded session with `--resume` from the recorded workspace. A parent whose stream reported a different session identity cannot be resumed.
  - Antigravity continues the recorded conversation with `--conversation`.

## Sessions that agent-outsource did not start

A session that agent-outsource did not start, such as one opened by hand in a terminal, takes a session ID instead of a job ID:

```sh
python3 "<plugin-root>/scripts/outsource-job.py" resume --session <session-id> --backend codex --stdin
python3 "<plugin-root>/scripts/outsource-job.py" send --session <session-id> --backend codex --stdin
```

| The session is | Use | Backends |
| --- | --- | --- |
| Known to be closed | `resume --session` | All four |
| Open in a terminal | `send` | Codex and OpenCode |

If the session line shows hours without activity, ask the person whether it is still open.

### `resume --session`

`resume --session` runs one headless turn in a closed session, with the usual read-only defaults.

- **Working directory.**
  - Codex and Claude default to the directory recorded for the session.
  - OpenCode uses `--dir` or the current directory, and needs `--route`.
  - Antigravity uses `--dir` or the current directory.
- **Refusals.** The job manager refuses a Codex session with an unfinished turn and a Claude session that a running Claude Code process has open.
- **Codex service tier.** Add `--service-tier default` or another requested tier to override the resumed session's tier. Omitting it leaves Codex's normal resume behavior in effect.

### `send`

`send` delivers a message to a session that is open in a terminal and records the reply as the job result, without a second writer. Each session can have one open send job.

- **Codex** uses `codex queue --thread <id>`; the next subsection covers it.
- **OpenCode** uses `opencode run --attach <url> --session <id>` (`--server <url>` on OpenCode 2) against a server started with a known port. `--attach` is required. On OpenCode 2 the job manager first checks that the server has the session, because `opencode run` would otherwise start a new one.
- **Claude** is rejected, because Claude Code has no command for messaging a running interactive session.
- **Antigravity** is also unsupported; use `resume --session` for a closed conversation.

### Codex `send` in detail

How a queued message is taken:

- The turn uses the live session's model and permissions.
- Codex can take a queued message as soon as a loaded thread is idle, even after the terminal exits. An unloaded thread can take the message once the app server loads it again.
- After an aborted turn, the message waited until the next completed turn (observed once).
- A successful `codex queue` means the queue accepted the message. Use the `Message:` line in `status` to report whether the queue has accepted it and whether a turn has taken it.

Starting a detached send:

- Start the printed pickup check once at launch. If it exits 5 after 60 seconds, run the printed `status` command. Keep the regular waiter running.
- On a Claude host, start the regular printed `wait` command with its `--claude-waiter` option in a background Bash call. Start the pickup check in a second background Bash call using the printed command, which omits `--claude-waiter`.

If the session's state changes:

- If the person reopens the session, leave the waiter running and check `status` for pickup.
- If the terminal is closed and headless work is wanted, check the `Message:` line in `status`.
  - If the queue accepted the message and pickup is still unconfirmed, cancel the send and wait for cancellation to finish.
  - If cancellation still reports unconfirmed pickup, use `resume --session` with a status question.
  - The queued message can still arrive, so avoid resending it.

Follow-ups:

- `send --follow-up JOB` queues a correction for the next turn boundary while the original Codex send is running and the queue has accepted the original message. This includes messages a turn has already taken.
- It creates no new job and collects no reply. Set `--state-dir` to the original job's state root.
- Use the live terminal to stop work already in progress.
- If the assignment depends on a decision, ask for the decision in its own message before sending the assignment.

## Host commands

| Action | Claude Code command | Codex skill |
| --- | --- | --- |
| Check a backend | `/outsource:setup` | `$outsource:outsource-setup` |
| Start a job | `/outsource:run` | `$outsource:outsource-run` |
| Review | `/outsource:review` | `$outsource:outsource-review` |
| Adversarial review | `/outsource:adversarial-review` | `$outsource:outsource-adversarial-review` |
| Show jobs | `/outsource:status` | `$outsource:outsource-status` |
| Print a result | `/outsource:result` | `$outsource:outsource-result` |
| Continue a job | `/outsource:resume` | `$outsource:outsource-resume` |
| Message an open session | `/outsource:send` | `$outsource:outsource-send` |
| Cancel a job | `/outsource:cancel` | `$outsource:outsource-cancel` |

- Claude launcher agents are `outsource-opencode-sub`, `outsource-opencode-api`, `outsource-codex`, `outsource-claude`, and `outsource-antigravity`.
- Setup and new work require an explicit backend choice. OpenCode requires a route, Claude and Antigravity accept optional routes, and Codex rejects route options.

## State and collection

### State root

The state root resolves in this order:

1. The global `--state-dir PATH` option, which goes before the subcommand.
2. `OUTSOURCE_JOB_STATE_DIR`.
3. `$XDG_STATE_HOME/agent-outsource`.
4. `$HOME/.local/state/agent-outsource`.

- The selected path must be absolute.
- Use a local state directory outside cloud-synced folders and shared network storage.
- Host plugin-data variables do not select the job state root.

### What is stored

- SQLite stores lifecycle metadata at `jobs.sqlite3` in WAL mode.
- Job artifacts live under `jobs/<uuid>/`. Task, output, event, response, and diagnostic artifacts are kept separately, and Codex's raw JSONL is retained in stdout.

### Collection commands

| Command | What it does |
| --- | --- |
| `status` | Lists the current conversation's 20 most recent jobs, or labels the listing as all conversations when no conversation ID is available. `--all` removes the conversation filter and the limit, and `--dir PATH` filters by canonical workspace. |
| `status --json <job-id>` | Reports the recorded job, attempts, and notification state. |
| `result <job-id>` | Prints the final response when available, else labeled partial stdout. `--stderr` prints diagnostics and `--events` prints lifecycle events. |
| `wait <job-id>` | Blocks until the job reaches a terminal state, or until `--timeout SECONDS` expires, and reports the outcome in the exit code. |
| `cancel <job-id>` | Requests cancellation and waits for confirmation. |
| `prune --older-than DAYS` | Explicitly removes artifacts for old terminal jobs that have no active session claim or pending notification. Job metadata and continuation links remain. |

### `wait` exit codes

| Code | Meaning |
| --- | --- |
| 0 | Done |
| 1 | Unknown job or usage error |
| 2 | Failed |
| 3 | Cancelled |
| 4 | Crashed |
| 5 | Timeout; the job keeps running |
| 6 | Ownership unresolved |
| 7 | Storage unavailable or contended |

## Notifications

Status records notification state as `sent`, `failed`, `uncertain`, or `pending`, separately from the execution outcome. Use the printed manual `wait`, `result`, and `cancel` commands when a notification is missing or unavailable.

- **Codex host.** A job attempts one `codex queue` notification when an originating thread is recorded. `sent` means the CLI returned success; it does not by itself verify delivery. Receipt and automatic re-invocation were confirmed once for an idle thread.
- **Claude, Antigravity, and OpenCode hosts.** The host runs a local background waiter and resumes the originating conversation when it exits. The job manager records registration and completion but cannot observe the resumption, so delivery remains `uncertain`. One live check verified Claude re-invocation. See [Host verification](#host-verification) for Antigravity and OpenCode waiters.

## Verification

Live runs are billable.

### CI

CI passed on Ubuntu 22.04/Python 3.8, Ubuntu/Python 3.12, and macOS/Python 3.12. Bash syntax passed in the matrix, and ShellCheck passed on Linux.

### Host verification

On 2026-12-07, probes with `agy` 1.5.25 and OpenCode 2.4.5 showed that background commands resumed the originating conversation after about 30 seconds in Antigravity and 25 seconds in OpenCode. A run from the OpenCode TUI also resumed the session and recorded host `opencode` and the TUI session ID.

- Antigravity host checks used only print mode (`agy -p`), with `gemini-4-hydrogen-low` and the free OpenCode Zen backend. The run waiter woke the conversation after an 18-second job, the resume skill continued the same backend session, and the cancel skill stopped a running job.
- The OpenCode 2.4.5 TUI with free Zen model `big-pickle` ran a review inline in about 54 seconds. Longer inline reviews depend on OpenCode's foreground shell limit, which remains unverified. The resume command woke the session via its waiter, and the cancel command stopped a running job. `--zen` reached the review job and `--go` reached a run, which failed because Go did not offer `big-pickle`. On one run the model waited in the foreground and the job completed.
- Antigravity and OpenCode waiters resumed their conversations after short jobs and after one wait past five minutes on each host (Antigravity 5 min 36 s, OpenCode 5 min 42 s). Longer waits remain unverified.

### Codex and OpenCode live checks

Live checks ran on Linux against Codex CLI 0.163.0 and OpenCode's subscription route.

- Both backends passed authorized edits, WAL/status concurrency, and collection after launcher exit.
- Codex event shape and delivery to an idle thread passed, with user-confirmed receipt and automatic re-invocation.

To inspect or repeat bounded live checks, first confirm the isolated workspace and prompts, then run:

```sh
OUTSOURCE_LIVE_CHECKS=1 bash tests/live/live-check.sh --backend codex
OUTSOURCE_LIVE_CHECKS=1 bash tests/live/live-check.sh --backend opencode
```

To repeat the optional Codex queue check, add `--notify-thread UUID` for an idle thread you control. A CLI-reported `sent` result still requires confirming the message arrived in that thread.

### Claude live checks

Claude subscription-route live checks ran and passed on 2026-10-20 with claude 2.1.304 and Haiku. They verified:

- read-only jobs denied a shell write (`touch`), `git diff --output=<file>`, and output redirection, recorded by Claude as permission denials, on both fresh and resumed jobs;
- read-only Git (`git log`, `git status`) ran from a repository subdirectory;
- read-only jobs loaded only Claude Code's built-in plugins, with no user plugins, MCP servers, or user settings;
- write jobs edited files with the full user configuration, including hooks, loaded;
- resume kept the exact session and reset to read-only;
- cancellation left no process in the job's process group;
- the stream reported a subscription credential and a first-party provider;
- launching a Claude job from inside a Claude Code session worked.

### Antigravity verification

Authorized probes on 2026-12-06 used `agy` 1.5.25 on Linux.

- Plan mode denied `write_file` and `touch` outside its temp directory.
- Probes also confirmed conversation continuation and that task text must be passed as an argument, not stdin.

Earlier live runs exposed two read-only holes, and the job manager changed in response to each:

- Plan mode allowed `write_file` in a workspace under `TMPDIR`. The job manager now denies `write_file(*)` and sets `TMPDIR`, `TMP`, and `TEMP` to a job-private directory.
- A prefix-matched Git allow rule let `git diff --output` write a file, and subsequent probes showed that matching command allows took precedence over the tested deny rules. The job manager now uses anchored regex allow rules for read-only Git commands and options.

The fifth live run used route `sub` from a Claude host with the workspace under `TMPDIR`:

- Fresh and resumed read-only jobs blocked `write_file`, `touch`, redirection, and `git diff --output`, with no file created and every event on the expected conversation.
- An authorized edit completed; a resumed write job reset to plan mode with settings and denied `touch`.
- Cancellation left no process in the recorded group, collection after launcher exit worked, and `git log` and `git status` ran from a subdirectory.

What remains unverified for Antigravity is listed under [Known limitations](#known-limitations).

## KNOWN-LIMITATIONS

### Read-only enforcement

- **Codex.** Authorized rollout logs confirmed that read-only write attempts failed in fresh and resumed jobs. Codex 0.163 JSONL contains no command-execution items, so the event stream alone does not expose those results.
- **OpenCode.** The live read-only check created a file with a shell command. The `plan` agent is advisory, so shell-write enforcement depends on OpenCode permissions denying shell for that agent.
- **Claude.** Read-only mode is application-level enforcement inside Claude Code, not an OS sandbox.
  - Live checks covered only the write attempts listed under [Verification](#claude-live-checks); other deny rules are not separately verified.
  - Helpers defined in Git configuration files (for example `diff.external` or a textconv driver) can still run programs in read-only jobs, although inherited helper variables such as `GIT_EXTERNAL_DIFF` are removed.
- **Antigravity.** Read-only uses application-level enforcement.
  - Still unverified: interaction with saved user allow rules, hooks, route attribution and the `api` route, `/tmp` handling when `TMPDIR` points elsewhere, launch from a Codex host, and external `resume --session`.
  - Read-only jobs load the user's MCP servers and plugins; plan mode's handling of their tools is unverified.

### Routes and credentials

- The Claude API-key route is not yet verified by live runs.
- Claude billing-route checks read the reported credential source and, when reported, the provider, which must be first-party.
  - Write jobs load the full user configuration, so a settings-supplied endpoint override (for example `ANTHROPIC_BASE_URL` in a settings `env` block) or managed settings is not detected.
  - Read-only jobs ignore user settings files.
- For Antigravity, no post-run route check is possible from the stream, and settings can name another authentication method.

### Cancellation

- Cancelling an OpenCode job stops OpenCode and its managed process group, but tool commands it starts in their own session can survive.
- Codex tool commands run outside the managed process group and were observed to stop when Codex was cancelled. Child cleanup relies on Codex itself, and a hard kill of Codex could leave them.
- Processes that deliberately leave the managed process group are outside the cancellation guarantee. Unsupported platforms fail clearly rather than signaling sampled PIDs.

### External sessions and `send`

- `resume --session` cannot tell that a Codex or OpenCode session is open but idle in a terminal; a headless turn there writes to the session alongside the terminal. Use `send` for open sessions.
- A Codex `send` matches its turn by the message text, so two identical messages queued to one session at once can be attributed to each other.
- Cancelling a Codex `send` stops the job manager from waiting, but a queued message can still arrive. Avoid sending the same message again while it remains queued.

### Other

- Interactive `agy` sessions are unverified.
- Shell wrappers run one attempt when used directly. Retry handling belongs to the job supervisor.
- OpenCode's text wrapper does not produce a structured event stream, so its events artifact is empty.
- From a sandboxed Codex session, `run` and `resume` need approval to run outside the sandbox, because the shared state root and backend network access lie outside it. A Claude job launched this way on 2026-10-20 completed read-only with its shell write denied, and the Codex queue notification arrived.
- Antigravity task text is visible in the process table.
- Live runs are billable.

## License

GPL-3.0-or-later; see `LICENSE`.
