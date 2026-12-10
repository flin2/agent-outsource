---
@@ opencode
description: Delegate a task through a selected agent-outsource backend.
@@ end
@@ claude
description: Launch the user's task through an explicitly selected agent-outsource backend.
argument-hint: '[--backend opencode|codex|claude|antigravity] [--route sub|api] [--model <id>] [--effort <value>] [--service-tier <value>] [--write] [--network] [--dir <repo>] [task]'
allowed-tools: Agent, Bash(python3:*)
@@ end
@@ codex,antigravity
name: outsource-run
@@ end
@@ codex
description: Delegate a diagnosis, review, or bounded task through an explicitly selected agent-outsource backend.
@@ end
@@ antigravity
description: Use only when the user asks to run a task through agent-outsource.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-run/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

@@ claude
Require an explicit backend from the user's request or `--backend opencode|codex|claude|antigravity`; ask if it is missing. Use the matching thin launcher agent: `outsource-opencode-sub` or `outsource-opencode-api` for OpenCode, `outsource-codex` for Codex, `outsource-claude` for Claude, and `outsource-antigravity` for Antigravity. OpenCode requires `--route sub|api`; `--zen` and `--go` apply only to the `sub` route. Claude takes an optional `--route sub|api`: without it the launcher picks `sub` when a Claude subscription login is detected, otherwise `api` when `ANTHROPIC_API_KEY` is set, and fails before launch otherwise; the handoff marks an automatic choice `(default)`. `--zen` and `--go` are rejected for Claude. Antigravity accepts an optional `--route sub|api` (default `sub`) and rejects `--zen` and `--go`. Do not pass route or gateway options to Codex.
@@ end
@@ codex,antigravity,opencode
# Delegate through an explicit backend
@@ end

@@ claude
For Codex, forward a requested `--service-tier VALUE` unchanged: `default` selects Standard and `fast` selects Fast, independently of the calling session. Omit it unless requested. Other backends do not accept it.
@@ end
@@ codex,antigravity,opencode
Use the installed package path and the shared job interface. Require the user's explicit choice of `--backend codex`, `--backend opencode`, `--backend claude`, or `--backend antigravity`; ask if it is missing.
@@ end

@@ claude
Add `--network` only when the user asks for network access and `--write` is also given: it lets the Codex worker's sandboxed commands open network connections, for example SSH to a server. It is never inherited, so restate it on each resume that needs it. Other backends and read-only jobs reject it.
@@ end
@@ codex,antigravity,opencode
- With OpenCode, require `--route sub|api`; add `--go` or `--zen` only for `sub` when requested. Do not pass route or gateway options with Codex.
- With Claude, `--route sub|api` is optional and is selected automatically when omitted (the handoff marks it `(default)`); `--go` and `--zen` are rejected.
- With Antigravity, `--route sub|api` is optional and defaults to `sub`; `--zen` and `--go` are rejected.
- With Codex, forward a requested `--service-tier VALUE` unchanged: `default` selects Standard and `fast` selects Fast, independently of the calling session. Omit it unless requested. Other backends do not accept it.
- Add `--network` only when the user asks for network access and `--write` is also given: it lets the Codex worker's sandboxed commands open network connections, for example SSH to a server. It is never inherited, so restate it on each resume that needs it. Other backends and read-only jobs reject it.
@@ end
@@ codex
- Preserve the user's task text, directory, permission choice, model, effort, and any stated verification requirement verbatim. The launcher does not inspect the repository or add analysis.
@@ end
@@ antigravity,opencode
- Preserve the user's task text, directory, permission choice, model, effort, and any stated verification requirement verbatim. Do not inspect the repository or add analysis.
@@ end
@@ codex,antigravity,opencode
- Codex read-only is enforced by its sandbox (`--sandbox read-only`). OpenCode read-only selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them. Configure OpenCode to deny shell for the plan agent when enforcement is required. Add `--write` only when the user authorizes edits. Pass task text on stdin through a single-quoted heredoc; do not interpolate it into shell text.
- Claude read-only runs with `--safe-mode --restricted --strict-mcp-config`, limits tools to Read, Grep, and Glob, and limits Bash to a prefix-matched allow list of read-only Git commands with deny rules for file-writing and external-program options; anything that would prompt is denied.
  - User plugins, hooks, skills, MCP servers, user settings, and repository `CLAUDE.md` are not loaded; only built-in plugins load. This is application-level enforcement, not an OS sandbox; live checks covered only the write attempts listed in the plugin guide.
  - For Claude, `--write` selects `acceptEdits` and loads the user's full configuration.
@@ end
@@ codex,antigravity
- Antigravity uses application-level plan mode with a read-only Git allow list by default; `--write` selects accept-edits with saved user permission rules. A soft denial (an action with no matching rule) ends the turn and fails the job with `permission_denied`. A hard denial by a deny rule, such as `write_file(*)`, blocks the call, is recorded in stderr, and allows the turn to continue. See the runtime contract for route limitations and task visibility.
@@ end
@@ opencode
- Antigravity uses application-level plan mode with a read-only Git allow list by default; `--write` selects accept-edits with saved user permission rules. A soft denial (an action with no matching rule) ends the turn and fails the job with `permission_denied`. A hard denial by a deny rule, such as `write_file(*)`, blocks the call, is recorded in stderr, and allows the turn to continue. The task text is limited to 100 KiB and visible in the process table; the `sub` route is the default and `api` requires `GEMINI_API_KEY`.
@@ end
@@ codex,antigravity,opencode
- Run `OUTSOURCE_JOB_HOST=<host> python3 "<plugin-root>/scripts/outsource-job.py" run --backend <codex|opencode|claude|antigravity> [route options for OpenCode, Claude, or Antigravity] --dir "<workspace>" --label "<short title>" --stdin`.
- Return the job ID, backend, state root, and exact wait, result, and cancel commands from the launch handoff. For a requested inline result, use `--wait`; keep its stderr handoff for recovery if collection is interrupted, while stdout remains the response.
@@ end
@@ codex
- Codex queue notification is best effort. Use the printed manual `wait` and `result` commands if it is absent or fails. Do not relaunch a yielded job or continue through a latest-session lookup.
@@ end
@@ antigravity
- For a detached launch, start the printed `wait` command using `run_command` with `WaitMsBeforeAsync` 500 so it runs in the background. Antigravity resumes this conversation when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root. Do not relaunch a yielded job or continue through a latest-session lookup.
@@ end

@@ claude
Forward the user's task text, directory, permission choice, model, effort, and any stated verification requirement verbatim. Add no analysis and do not inspect the target repository. The launcher makes one detached `run --backend ...` call with task text on stdin, using a single-quoted heredoc. Codex read-only is enforced by its sandbox (`--sandbox read-only`); OpenCode read-only selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them. Configure OpenCode to deny shell for the plan agent when enforcement is required. Claude read-only runs with `--safe-mode --restricted --strict-mcp-config`: tools are limited to Read, Grep, and Glob, plus Bash restricted to a prefix-matched allow list of read-only Git commands with deny rules for file-writing and external-program options, and anything that would prompt is denied. User plugins, hooks, skills, MCP servers, user settings, and repository `CLAUDE.md` are not loaded in read-only jobs, which load only Claude Code's built-in plugins; this is application-level enforcement inside Claude Code, not an OS sandbox, and live checks covered only the write attempts listed in the plugin guide. Add `--write` only when the user authorizes edits. For Claude, `--write` selects `acceptEdits`, loads the user's full Claude configuration, and denies shell commands not already allowed by the user's settings rather than prompting. Claude `--model` is passed verbatim, and `--effort` must be `low`, `medium`, `high`, `xhigh`, or `max`.

Antigravity uses application-level plan mode with a read-only Git allow list by default; `--write` selects accept-edits with saved user permission rules. A soft denial (an action with no matching rule) ends the turn and fails the job with `permission_denied`. A hard denial by a deny rule, such as `write_file(*)`, blocks the call, is recorded in stderr, and allows the turn to continue. See the runtime contract for route limitations and task visibility.

For a detached launch, read the handoff and start its exact `wait` command through Bash with `run_in_background: true` and no timeout from this originating conversation. Keep the returned Bash session associated with this conversation; when it exits, read the exact `result` command and present the captured result. If the waiter is absent after a session restart, use the printed manual `wait`, `result`, and `cancel` commands with the printed state root. For an explicit inline request, pass `--wait`, keep the stderr handoff for recovery if collection is interrupted, and return the captured stdout response.

@@ end
@@ opencode
For a detached launch, start the printed `wait` command with the shell tool using `background: true`. OpenCode resumes this session when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root.
@@ end
