---
description: Review local changes through a selected agent-outsource backend.
---

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.

# Review local changes

Require an explicit backend and never pass `--write` or apply findings. Inspect the selected changes, as with `--base <ref>` using `git diff <ref>...HEAD`, or otherwise status, staged and working diffs, and new files; stop if empty. Read `<package-root>/prompts/review.md` and fill its placeholders, preserving the user focus and verification requirements. Run `OUTSOURCE_JOB_HOST=opencode python3 "<package-root>/scripts/outsource-job.py" run --backend <codex|opencode|claude|antigravity> --wait --dir <workspace> --stdin` with a single-quoted heredoc. Require `--route sub|api` for OpenCode; Claude and Antigravity routes are optional. Forward supplied model, effort, and Codex service tier. Return captured output verbatim.
