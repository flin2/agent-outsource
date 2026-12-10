---
description: Delegate a task through a selected agent-outsource backend.
---

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.

# Delegate through an explicit backend

Use the installed package path and the shared job interface. Require the user's explicit choice of `--backend codex`, `--backend opencode`, `--backend claude`, or `--backend antigravity`; ask if it is missing.

- With OpenCode, require `--route sub|api`; add `--go` or `--zen` only for `sub` when requested. Do not pass route or gateway options with Codex.
- With Claude, `--route sub|api` is optional and is selected automatically when omitted (the handoff marks it `(default)`); `--go` and `--zen` are rejected.
- With Antigravity, `--route sub|api` is optional and defaults to `sub`; `--zen` and `--go` are rejected.
- With Codex, forward a requested `--service-tier VALUE` unchanged: `default` selects Standard and `fast` selects Fast, independently of the calling session. Omit it unless requested. Other backends do not accept it.
- Add `--network` only when the user asks for network access and `--write` is also given: it lets the Codex worker's sandboxed commands open network connections, for example SSH to a server. It is never inherited, so restate it on each resume that needs it. Other backends and read-only jobs reject it.
- Preserve the user's task text, directory, permission choice, model, effort, and any stated verification requirement verbatim. Do not inspect the repository or add analysis.
- Codex read-only is enforced by its sandbox (`--sandbox read-only`). OpenCode read-only selects the `plan` agent, which avoids edit tools but permits shell writes unless OpenCode permissions deny them. Configure OpenCode to deny shell for the plan agent when enforcement is required. Add `--write` only when the user authorizes edits. Pass task text on stdin through a single-quoted heredoc; do not interpolate it into shell text.
- Claude read-only runs with `--safe-mode --restricted --strict-mcp-config`, limits tools to Read, Grep, and Glob, and limits Bash to a prefix-matched allow list of read-only Git commands with deny rules for file-writing and external-program options; anything that would prompt is denied.
  - User plugins, hooks, skills, MCP servers, user settings, and repository `CLAUDE.md` are not loaded; only built-in plugins load. This is application-level enforcement, not an OS sandbox; live checks covered only the write attempts listed in the plugin guide.
  - For Claude, `--write` selects `acceptEdits` and loads the user's full configuration.
- Antigravity uses application-level plan mode with a read-only Git allow list by default; `--write` selects accept-edits with saved user permission rules. A soft denial (an action with no matching rule) ends the turn and fails the job with `permission_denied`. A hard denial by a deny rule, such as `write_file(*)`, blocks the call, is recorded in stderr, and allows the turn to continue. The task text is limited to 100 KiB and visible in the process table; the `sub` route is the default and `api` requires `GEMINI_API_KEY`.
- Run `OUTSOURCE_JOB_HOST=opencode python3 "<package-root>/scripts/outsource-job.py" run --backend <codex|opencode|claude|antigravity> [route options for OpenCode, Claude, or Antigravity] --dir "<workspace>" --label "<short title>" --stdin`.
- Return the job ID, backend, state root, and exact wait, result, and cancel commands from the launch handoff. For a requested inline result, use `--wait`; keep its stderr handoff for recovery if collection is interrupted, while stdout remains the response.

For a detached launch, start the printed `wait` command with the shell tool using `background: true`. OpenCode resumes this session when it exits; then run the printed `result` command and present the result. If the waiter is lost, use the printed manual `wait`, `result`, and `cancel` commands with the state root.
