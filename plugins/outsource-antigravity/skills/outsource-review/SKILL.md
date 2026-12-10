---
name: outsource-review
description: Use only when the user asks to review local changes through agent-outsource.
---

This skill file is `<package-root>/skills/outsource-review/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.

# Review local changes

Read the Antigravity runtime guidance in `../outsource-runtime/SKILL.md`. Require the user's explicit backend choice; ask if missing. Never pass `--write` or apply findings.

1. Select the scope: for `--base <ref>`, inspect `git diff <ref>...HEAD --stat` and `git diff <ref>...HEAD`; otherwise inspect status, working and staged diffs, and new files. Stop if the scope is empty.
2. Read `../../prompts/review.md` and fill `{{TARGET_LABEL}}`, `{{SCOPE_INSTRUCTION}}`, and `{{USER_FOCUS}}`, preserving the user's focus and any stated verification requirement verbatim.
3. Launch through `OUTSOURCE_JOB_HOST=antigravity python3 "<package-root>/scripts/outsource-job.py" run --backend <codex|opencode|claude|antigravity> --wait --dir <workspace> --stdin` and a single-quoted heredoc. Require `--route sub|api` for OpenCode; for Claude and Antigravity the route is optional and `--zen` or `--go` are rejected. Forward model and effort unchanged when supplied; for Codex, also forward a requested `--service-tier VALUE` (`default` for Standard, `fast` for Fast).
4. Return the captured output verbatim. Do not act on findings.

