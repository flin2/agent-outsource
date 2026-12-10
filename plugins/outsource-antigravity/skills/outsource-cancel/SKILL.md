---
name: outsource-cancel
description: Use only when the user asks to cancel an agent-outsource job.
---

This skill file is `<package-root>/skills/outsource-cancel/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.

Identify the requested job by its explicit ID or the conversation's recorded handoff. Run:

```bash
OUTSOURCE_JOB_HOST=antigravity python3 "<package-root>/scripts/outsource-job.py" cancel "<job-id>"
```

Present the actual result. If cancelling from a handoff, use its exact `cancel` command and state root. Leave any backend edits in place.

