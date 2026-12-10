# agent-outsource

agent-outsource lets a Claude Code, Codex, Antigravity CLI, or OpenCode session hand a bounded task, such as a review, a diagnosis, or a small fix, to another coding agent and collect the answer later. The hosts call the same job manager, and each job runs on one of four backends.

The project was formerly agent-relay. See [Upgrading from agent-relay](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/CHANGELOG.md#upgrading-from-agent-relay).

- Jobs run detached, so they outlive the command that launched them.
- Jobs can be listed, collected, and cancelled, and a finished job can be continued in the session it recorded.
- A new job is read-only unless you pass `--write`.

## Backends

Every new job names its backend; nothing is chosen for you.

| Backend | `--backend` | `--route` | How the read-only default is applied |
| --- | --- | --- | --- |
| OpenCode CLI | `opencode` | Required: `sub` (subscription) or `api` (direct provider API) | The `plan` agent, which avoids edit tools. Shell commands can still write unless your OpenCode permissions deny shell for that agent. |
| Codex CLI | `codex` | None | The Codex sandbox in read-only mode. |
| Claude Code CLI | `claude` | Optional: `sub` or `api`; picked from the subscription login or `ANTHROPIC_API_KEY` when omitted | A restricted mode limited to Read, Grep, Glob, and an allow list of read-only Git commands. |
| Antigravity CLI | `antigravity` | `sub` by default; `api` requires `GEMINI_API_KEY` | Plan mode with a file-write deny rule, an allow list of read-only Git commands, and a job-private temp directory. |

- `--write` allows edits for that job only. A resumed job returns to read-only unless `--write` is given again.
- Only Codex enforces read-only with a sandbox. The other three rely on the backend's own permission rules, and [SECURITY.md](https://github.com/flin2/agent-outsource/blob/main/SECURITY.md) lists what those rules do not cover.

## Install the command-line tool

Run `uv tool install agent-outsource` or `pipx install agent-outsource` to install the `outsource` command. Run `outsource --help` to see its options. For the host plugins, use the marketplace or installation steps for your host below.

Like the host plugins, the `outsource` command needs `python3` 3.8 or later on `PATH` because the OpenCode wrappers and printed collection commands call it. When help shows the bundled script name `outsource-job.py`, type `outsource` in its place.

## Quick start

Install the plugin for your host. For completion notices and manual collection, see the [host table](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/README.md#hosts).

```sh
# Claude Code
claude plugin marketplace add flin2/agent-outsource
claude plugin install outsource@agent-outsource

# Codex
codex plugin marketplace add flin2/agent-outsource
codex plugin add outsource@agent-outsource

# Antigravity CLI
agy plugin install https://github.com/flin2/agent-outsource/tree/main/plugins/outsource-antigravity

# OpenCode (from the root of a clone)
python3 plugins/outsource/scripts/opencode-install.py install
```

Then, from a Claude Code session:

```text
/outsource:setup codex
/outsource:run --backend codex Review the uncommitted changes for bugs
/outsource:status
/outsource:result <job-id>
```

- `setup` checks that one backend's CLI is installed and supports the options the job manager needs, without running a task.
- `run` starts the job and prints its job ID, with the exact commands to wait for it, read its result, or cancel it.
- In Codex, the same commands are skills named `$outsource:outsource-setup`, `$outsource:outsource-run`, and so on.

The job manager also runs without a host. From a checkout of this repository:

```sh
echo "Review the latest commit for bugs" | python3 plugins/outsource/scripts/outsource-job.py run --backend codex --dir /path/to/repo --stdin
python3 plugins/outsource/scripts/outsource-job.py wait <job-id>
python3 plugins/outsource/scripts/outsource-job.py result <job-id>
```

## Commands

| Command | What it does |
| --- | --- |
| `setup` | Check that one backend's CLI is ready. |
| `run` | Start a new job on the backend you name. |
| `review`, `adversarial-review` | Start a read-only review of your changes, or a challenge of the approach behind them. |
| `resume` | Continue a finished job in its recorded session. With `--session <id> --backend <backend>`, run a turn in a closed session that agent-outsource did not start. |
| `send` | Deliver a message to a Codex or OpenCode session that is open in a terminal, and collect the reply. A Codex message runs with that session's own model and permissions. |
| `status` | List this conversation's jobs, or every job with `--all`. |
| `result` | Print a job's response, or its partial output with a label. |
| `cancel` | Request cancellation and wait for confirmation. |

- Claude Code names these `/outsource:<command>`; Codex uses `$outsource:outsource-<command>`, Antigravity uses `outsource-<command>` skills, and OpenCode uses `/outsource-<command>` in the TUI.
- `setup`, `review`, and `adversarial-review` exist only as host commands. The job manager script has the rest, plus `wait`, which blocks until a job ends and reports the outcome in its exit code, and `prune`, which removes the artifacts of old finished jobs.

## State and notifications

- Job state is kept in `$XDG_STATE_HOME/agent-outsource`, or `$HOME/.local/state/agent-outsource` when that variable is unset. Set `OUTSOURCE_JOB_STATE_DIR` or pass the global `--state-dir PATH` to use another absolute path.
- Keep the state directory on local disk, outside cloud-synced folders and shared network storage.
- Notifying the launching session when a job ends is best effort and works differently on each host; see [Notifications](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/README.md#notifications). The commands printed at launch are the fallback.

## Documentation

- [Plugin guide](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/README.md): options and examples for each backend, exit codes, state and collection, notifications, what live runs have verified, and the full list of limitations.
- [SECURITY.md](https://github.com/flin2/agent-outsource/blob/main/SECURITY.md): how each backend applies read-only mode, which credentials the Claude and Antigravity routes use, cancellation, and local state.
- [Changelog](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/CHANGELOG.md).

## Validation

Run the deterministic suites and the package check from the repository root:

```sh
bash tests/smoke.sh
python3 -m unittest discover -s tests -p 'test_lifecycle.py'
python3 -m unittest discover -s tests -p 'test_codex.py'
python3 -m unittest discover -s tests -p 'test_claude.py'
python3 -m unittest discover -s tests -p 'test_antigravity.py'
python3 -m unittest discover -s tests -p 'test_hosts.py'
python3 -m unittest discover -s tests -p 'test_generate_hosts.py'
python3 -m unittest discover -s tests -p 'test_opencode_install.py'
python3 -m unittest discover -s tests -p 'test_notify.py'
python3 -m unittest discover -s tests -p 'test_external.py'
python3 tests/validate-package.py
```

- CI runs these on Linux and macOS, each with Python 3.8 and 3.12 installed through uv. It also checks Bash syntax and runs ShellCheck on Linux.
- Live checks call the real backends and are billable. Preview their commands with `bash tests/live/live-check.sh --dry-run --backend codex`; to run them, set `OUTSOURCE_LIVE_CHECKS=1` and select a backend. The cases they have verified are in the guide's [Verification](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/README.md#verification) section.

## Known limitations

The main ones are below; the plugin guide has the [full list](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/README.md#known-limitations).

- Read-only mode for OpenCode, Claude, and Antigravity is applied by the backend application, not by an OS sandbox.
- The Claude `api` route, the Antigravity `api` route, and several other Antigravity paths have not been verified by live runs.
- Cancellation covers the job's own process group. OpenCode tool commands started in their own sessions can survive it, and Codex tool commands depend on Codex's own cleanup.
- From a sandboxed Codex session, a launch needs approval to run outside the sandbox, so that it can reach the state directory and the network.
- The OpenCode wrapper scripts make one attempt when run directly; the retry policy applies only to OpenCode jobs started through the job manager.

## License

GPL-3.0-or-later; see [LICENSE](https://github.com/flin2/agent-outsource/blob/main/plugins/outsource/LICENSE). The public package is maintained independently from the source package it was adapted from.
