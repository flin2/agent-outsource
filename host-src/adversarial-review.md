---
@@ opencode
description: Challenge local changes through a selected agent-outsource backend.
@@ end
@@ claude
description: Challenge an approach and its assumptions through the selected agent-outsource backend.
argument-hint: '[--backend opencode|codex|claude|antigravity] [--route sub|api] [--model <id>] [--effort <value>] [--service-tier <value>] [--base <ref>] [focus ...]'
allowed-tools: Bash(python3:*), Bash(git:*), Read
@@ end
@@ codex,antigravity
name: outsource-adversarial-review
@@ end
@@ codex
description: Challenge the assumptions and shipping readiness of local changes through the selected backend.
@@ end
@@ antigravity
description: Use only when the user asks to challenge local changes through agent-outsource.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-adversarial-review/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

@@ claude
Require an explicit backend from the user's request or `--backend opencode|codex|claude|antigravity`; ask if missing. This host-level adversarial-review template gathers the requested local change scope and runs `OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" run --backend <backend> --wait --dir <repo> --stdin` as a read-only job. For OpenCode, also require `--route sub|api`; forward `--zen` or `--go` only with `sub`. For Claude, `--route sub|api` is optional, `--zen` and `--go` are rejected, and the read-only job is limited to Read, Grep, Glob, and the read-only Git allow list. Antigravity accepts an optional `--route sub|api` (default `sub`), rejects `--zen` and `--go`, and uses plan mode with a read-only Git allow list. Never pass `--write` or act on reported issues.
@@ end
@@ codex,antigravity,opencode
# Challenge local changes
@@ end

@@ claude
1. Inspect the target repository status and gather the scope: with `--base <ref>`, use `git diff <ref>...HEAD --stat` and `git diff <ref>...HEAD`; otherwise use `git status --short --untracked-files=all`, `git diff`, `git diff --cached`, and read new files. Stop if there are no changes.
2. Read `${CLAUDE_PLUGIN_ROOT}/prompts/adversarial-review.md`; fill `{{TARGET_LABEL}}`, `{{SCOPE_INSTRUCTION}}`, and `{{USER_FOCUS}}`. With no focus, use `(none — challenge the change broadly)`. Preserve the user's focus and any stated verification requirement verbatim.
3. Launch through `${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py` with explicit `--backend`, `--dir`, and `--stdin`; include `--route` only for OpenCode (required) or for Claude or Antigravity when the user supplied one. Pass supplied model and effort unchanged; for Codex, also forward a requested `--service-tier VALUE` (`default` for Standard, `fast` for Fast). Use a single-quoted heredoc for the review task.
4. Return the captured output verbatim. If readiness fails, point to `/outsource:setup <backend>`.
@@ end
@@ codex,antigravity
Follow `../outsource-review/SKILL.md` for scope selection, backend choice, routing, execution, and collection, with these differences:
@@ end

@@ codex,antigravity
- Use `../../prompts/adversarial-review.md`.
- With no user focus, set `{{USER_FOCUS}}` to `(none — challenge the change broadly)`.
- Preserve the challenge to the approach, design, assumptions, and shipping readiness.

This workflow is read-only. Never pass `--write` or act on reported issues.

@@ end
@@ opencode
Follow the installed `${XDG_CONFIG_HOME:-$HOME/.config}/opencode/commands/outsource-review.md` for scope, backend, launch, and collection. Use `<package-root>/prompts/adversarial-review.md` instead, set missing focus to `(none — challenge the change broadly)`, and preserve the challenge to approach, design, assumptions, and shipping readiness. Never pass `--write` or act on findings.
@@ end
