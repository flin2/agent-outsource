---
@@ opencode
description: Review local changes through a selected agent-outsource backend.
@@ end
@@ claude
description: Run a read-only review through the selected agent-outsource backend.
argument-hint: '[--backend opencode|codex|claude|antigravity] [--route sub|api] [--model <id>] [--effort <value>] [--service-tier <value>] [--base <ref>] [focus ...]'
allowed-tools: Bash(python3:*), Bash(git:*), Read
@@ end
@@ codex,antigravity
name: outsource-review
@@ end
@@ codex
description: Run an evidence-based, read-only review of local changes through the selected backend.
@@ end
@@ antigravity
description: Use only when the user asks to review local changes through agent-outsource.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-review/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

@@ claude
Require an explicit backend from the user's request or `--backend opencode|codex|claude|antigravity`; ask if missing. This host-level review template gathers the requested local change scope and runs `OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" run --backend <backend> --wait --dir <repo> --stdin` as a read-only job. For OpenCode, also require `--route sub|api`; forward `--zen` or `--go` only with `sub`. For Claude, `--route sub|api` is optional, `--zen` and `--go` are rejected, and the read-only job is limited to Read, Grep, Glob, and the read-only Git allow list. Antigravity accepts an optional `--route sub|api` (default `sub`), rejects `--zen` and `--go`, and uses plan mode with a read-only Git allow list. Never pass `--write` or apply findings.
@@ end
@@ codex,antigravity,opencode
# Review local changes
@@ end

@@ claude
1. Inspect the target repository status and gather the scope: with `--base <ref>`, use `git diff <ref>...HEAD --stat` and `git diff <ref>...HEAD`; otherwise use `git status --short --untracked-files=all`, `git diff`, `git diff --cached`, and read new files. Stop if there are no changes.
2. Read `${CLAUDE_PLUGIN_ROOT}/prompts/review.md`; fill `{{TARGET_LABEL}}`, `{{SCOPE_INSTRUCTION}}`, and `{{USER_FOCUS}}`, preserving the user's focus and any stated verification requirement verbatim.
3. Launch through `${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py` with explicit `--backend`, `--dir`, and `--stdin`; include `--route` only for OpenCode (required) or for Claude or Antigravity when the user supplied one. Pass supplied model and effort unchanged; for Codex, also forward a requested `--service-tier VALUE` (`default` for Standard, `fast` for Fast). Use a single-quoted heredoc for the review task.
4. Return the captured output verbatim. If readiness fails, point to `/outsource:setup <backend>`.
@@ end
@@ codex
Read the Codex runtime guidance in `../../prompts/codex-runtime.md`. Require the user's explicit backend choice; ask if missing. Never pass `--write` or apply findings.
@@ end
@@ antigravity
Read the Antigravity runtime guidance in `../outsource-runtime/SKILL.md`. Require the user's explicit backend choice; ask if missing. Never pass `--write` or apply findings.
@@ end

@@ codex,antigravity
1. Select the scope: for `--base <ref>`, inspect `git diff <ref>...HEAD --stat` and `git diff <ref>...HEAD`; otherwise inspect status, working and staged diffs, and new files. Stop if the scope is empty.
2. Read `../../prompts/review.md` and fill `{{TARGET_LABEL}}`, `{{SCOPE_INSTRUCTION}}`, and `{{USER_FOCUS}}`, preserving the user's focus and any stated verification requirement verbatim.
@@ end
@@ codex
3. Launch through `<plugin-root>/scripts/outsource-job.py run --backend <codex|opencode|claude|antigravity> --wait --dir <workspace> --stdin`, with `OUTSOURCE_JOB_HOST=codex` and a single-quoted heredoc. Require `--route sub|api` for OpenCode; for Claude and Antigravity the route is optional and `--zen` or `--go` are rejected. Forward model and effort unchanged when supplied; for Codex, also forward a requested `--service-tier VALUE` (`default` for Standard, `fast` for Fast).
@@ end
@@ antigravity
3. Launch through `OUTSOURCE_JOB_HOST=antigravity python3 "<plugin-root>/scripts/outsource-job.py" run --backend <codex|opencode|claude|antigravity> --wait --dir <workspace> --stdin` and a single-quoted heredoc. Require `--route sub|api` for OpenCode; for Claude and Antigravity the route is optional and `--zen` or `--go` are rejected. Forward model and effort unchanged when supplied; for Codex, also forward a requested `--service-tier VALUE` (`default` for Standard, `fast` for Fast).
@@ end
@@ codex,antigravity
4. Return the captured output verbatim. Do not act on findings.

@@ end
@@ opencode
Require an explicit backend and never pass `--write` or apply findings. Inspect the selected changes, as with `--base <ref>` using `git diff <ref>...HEAD`, or otherwise status, staged and working diffs, and new files; stop if empty. Read `<package-root>/prompts/review.md` and fill its placeholders, preserving the user focus and verification requirements. Run `OUTSOURCE_JOB_HOST=opencode python3 "<package-root>/scripts/outsource-job.py" run --backend <codex|opencode|claude|antigravity> --wait --dir <workspace> --stdin` with a single-quoted heredoc. Require `--route sub|api` for OpenCode; Claude and Antigravity routes are optional. Forward supplied model, effort, and Codex service tier. Return captured output verbatim.
@@ end
