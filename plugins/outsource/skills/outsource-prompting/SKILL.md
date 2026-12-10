---
name: outsource-prompting
description: Internal guidance for shaping tasks before forwarding them through agent-outsource backends (OpenCode routes, Codex, Claude, and Antigravity).
user-invocable: false
---

# Forwarding agent-outsource tasks

The receiving backend has no access to the host conversation. Forward the user's task text and stated constraints verbatim; preserve the directory, permission choice, model, effort, and verification request. Do not inspect the repository or add analysis when acting as a launcher.

- Keep reviews and diagnoses read-only; request `--write` only for an authorized implementation or fix.
- Do not rewrite the task into a new objective. Pass repository instructions and verification requirements exactly as the user stated them.
- Antigravity task text is limited to 100 KiB in UTF-8 and is visible in the process table.
- A read-only Claude job does not load repository `CLAUDE.md` or user settings, so include in the task text any instruction the backend must follow.
- Use an absolute working directory when the user names a repository. The backend can read files inside that workspace.
- Continue an existing job through `resume JOB_ID` with the new task text verbatim. Do not select a session by recency.

