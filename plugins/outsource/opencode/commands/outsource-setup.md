---
description: Check readiness for a selected agent-outsource backend.
---

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.

Select the backend explicitly requested: `opencode`, `codex`, `claude`, or `antigravity`; ask if missing. Run only its corresponding script: `bash "<package-root>/scripts/oc-setup.sh" check`, `bash "<package-root>/scripts/codex-setup.sh" check`, `bash "<package-root>/scripts/claude-setup.sh" check`, or `bash "<package-root>/scripts/antigravity-setup.sh" check`. Report its output and what it checked. Manage OpenCode shortcuts only on explicit request.
