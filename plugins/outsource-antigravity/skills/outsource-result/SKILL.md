---
name: outsource-result
description: Use only when the user asks to retrieve an agent-outsource result.
---

This skill file is `<package-root>/skills/outsource-result/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.

Use the explicit job ID supplied by the user or recorded in the conversation:

```bash
OUTSOURCE_JOB_HOST=antigravity python3 "<package-root>/scripts/outsource-job.py" result "<job-id>" [--stderr|--events]
```

Return the selected artifact verbatim. The default selects the final response when available, else partial stdout with a label on stderr. `--stderr` selects diagnostics and `--events` selects the event artifact. OpenCode text output does not produce a separate structured event stream. Codex, Claude, and Antigravity jobs use the same collection commands and artifacts. Use the state root from the handoff for collection. Do not relaunch the task or claim partial output is a completed result.

