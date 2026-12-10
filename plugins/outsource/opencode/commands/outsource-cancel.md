---
description: Cancel an agent-outsource job.
---

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.

Identify the requested job by its explicit ID or the conversation's recorded handoff. Run:

```bash
OUTSOURCE_JOB_HOST=opencode python3 "<package-root>/scripts/outsource-job.py" cancel "<job-id>"
```

Present the actual result. If cancelling from a handoff, use its exact `cancel` command and state root. Leave any backend edits in place.

