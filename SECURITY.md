# Security

## Execution permissions

Jobs default to backend-specific read-only modes. Codex uses its sandbox (`--sandbox read-only` for new jobs and `sandbox_mode="read-only"` for resumed jobs), which enforces read-only access. OpenCode selects the `plan` agent, which avoids edit tools but still permits shell writes unless OpenCode permissions deny them. Configure OpenCode to deny shell for the plan agent when enforcement is required. `--write` enables edits for that job only, and a continuation returns to the backend's read-only mode unless that follow-up explicitly includes `--write`.

Claude read-only jobs use `--safe-mode --restricted --strict-mcp-config` and limit tools to Read, Grep, and Glob. Anything that would prompt is denied.

- Bash is limited to a prefix-matched allow list of read-only Git commands: `status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `merge-base`, `blame`, and `branch --show-current`.
- Deny rules block options that write files or run external programs (`--output`, `--ext-diff`, `--textconv`, `--open-files-in-pager`), redirection, pipes, and command chaining or substitution.

This is application-level enforcement inside Claude Code, not an OS sandbox. Subscription-route live checks on 2026-10-20 confirmed denials for a shell write (`touch`), `git diff --output`, and output redirection on fresh and resumed read-only jobs; other deny rules are not separately verified. Read-only jobs remove inherited Git helper variables such as `GIT_EXTERNAL_DIFF`, but helpers defined in Git configuration files (for example `diff.external` or a textconv driver) can still run programs when an allowed Git command uses them.

`--write` selects `acceptEdits` and loads the user's full Claude configuration, including hooks, plugins, and MCP servers, so a write job runs whatever those configure.

Antigravity read-only jobs use application-level `--mode plan` and session `--settings` with an explicit `write_file(*)` deny rule. Anchored regex allow rules limit Git to a fixed set of read-only subcommands and options. Git calls outside the allow list end the job with `permission_denied`. Antigravity approves plan-mode writes under its temp directory, so the job manager sets `TMPDIR`, `TMP`, and `TEMP` to a job-private directory under the job artifacts. A soft denial ends the turn and fails the job with `permission_denied`. A hard denial blocks the tool call, is recorded in stderr, and allows the turn to continue. `--write` selects accept-edits with the user's saved permission rules and full configuration.

A subscription-route live check on 2026-12-06 blocked `write_file`, `touch`, redirection, and `git diff --output` in fresh and resumed read-only jobs, with no file created. It also verified the return to plan mode after a write job. Earlier checks found that plan mode allowed `write_file` under `TMPDIR` and that prefix-matched Git allows took precedence over the tested command deny rules; the explicit file deny, private temp directory, and anchored Git allows address those paths.

Interaction with saved user allow rules, hooks, route attribution and the `api` route, `/tmp` handling when `TMPDIR` points elsewhere, launch from a Codex host, and external `resume --session` remain unverified. Read-only jobs load the user's MCP servers and plugins; plan mode's handling of their tools is unverified.

Antigravity task text is passed as an argument, is limited to 100 KiB UTF-8, and is visible to other local users through the process table.

The job manager does not turn a read-only job into a write job based on a parent session's settings. Review the task scope and workspace before enabling writes.

## Claude routes and credentials

- Route `sub` uses the Claude subscription login and removes `ANTHROPIC_API_KEY` from the backend environment; route `api` uses `ANTHROPIC_API_KEY` and removes `CLAUDE_CODE_OAUTH_TOKEN`.
- Both routes remove gateway and third-party provider overrides from the launched process environment.
- A job fails with `route_mismatch` when Claude reports a credential source that differs from its selected route, for example an `apiKeyHelper` in user settings on the `sub` route.
- The job checks the reported credential source and, when reported, the provider, which must be first-party. The 2026-10-20 subscription-route check reported a subscription credential and a first-party provider.
- Write jobs load the full user configuration, so a settings-supplied endpoint override (for example `ANTHROPIC_BASE_URL` in a settings `env` block) or managed settings is not detected. Read-only jobs ignore user settings files.
- The API-key route has not been verified by live runs.

## Antigravity routes and credentials

- Route `sub` is the default and removes `GEMINI_API_KEY`, `GOOGLE_API_KEY`, and `AGY_ADC_AUTH` from the backend environment. Route `api` requires `GEMINI_API_KEY` and removes `AGY_ADC_AUTH`.
- There is no post-run route check; settings can name another authentication method.

## Cancellation

Cancelling an OpenCode job stops OpenCode and its managed process group. Tool commands OpenCode starts in their own session, such as long builds, can survive and must be stopped manually. Codex tool commands run outside the managed process group; they were observed to stop when Codex was cancelled, so child cleanup relies on Codex itself and a hard kill of Codex could leave them.

## Local state

The state root defaults to `$HOME/.local/state/agent-outsource`, or `$XDG_STATE_HOME/agent-outsource` when set. The global `--state-dir PATH` option overrides `OUTSOURCE_JOB_STATE_DIR` and requires an absolute path. Keep state on local storage outside shared or synchronized folders.

The job manager creates the state root and jobs directory with mode 0700, the SQLite database with mode 0600, and job artifacts with user-only permissions. State contains task text, backend output, session identifiers, host routing metadata, and result artifacts. Protect and prune it as local user data.

## Notifications and host data

The OpenCode installer writes commands and a manifest into the user's OpenCode configuration directory; uninstall removes only files recorded in the manifest that still match. The Antigravity package runs the job manager scripts it ships. Claude, Antigravity, and OpenCode waiters are local processes run by the host's shell; there is no server delivery route for these notices.

The Codex queue notification payload contains the job ID, terminal state, resolved state root, and exact result command. It does not include task text or credentials. Delivery status is recorded as sent, failed, uncertain, or pending; sent indicates the Codex CLI returned success. Receipt and automatic re-invocation were confirmed once for an idle thread.

Host background waiters record local registration and completion. Per job, the job manager cannot observe whether the host resumed the originating conversation; delivery remains uncertain. Use the printed manual collection commands if a waiter is missing.

Before starting a backend CLI, the job manager removes inherited `OUTSOURCE_JOB_*` variables and the host routing variables `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PLUGIN_DATA`, `PLUGIN_DATA`, `CODEX_THREAD_ID`, `CODEX_SESSION_ID`, `ANTIGRAVITY_CONVERSATION_ID`, and `OPENCODE_SESSION_ID`. It preserves backend configuration and authentication environment variables required by the installed CLI.

## Reporting

Report vulnerabilities privately to the maintainer. Omit credentials and private task content from public issues.
