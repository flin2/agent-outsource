---
description: Retrieve an agent-outsource job result.
---

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.

Use the explicit job ID supplied by the user or recorded in the conversation:

```bash
OUTSOURCE_JOB_HOST=opencode python3 "<package-root>/scripts/outsource-job.py" result "<job-id>" [--stderr|--events]
```

Return the selected artifact verbatim. The default selects the final response when available, otherwise partial stdout with a label on stderr. `--stderr` selects diagnostics and `--events` selects events. OpenCode, Codex, Claude, and Antigravity jobs share collection commands. Use the handoff state root; do not relaunch the task or claim partial output is complete.
