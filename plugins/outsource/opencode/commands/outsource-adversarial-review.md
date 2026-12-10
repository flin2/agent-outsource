---
description: Challenge local changes through a selected agent-outsource backend.
---

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.

# Challenge local changes

Follow the installed `${XDG_CONFIG_HOME:-$HOME/.config}/opencode/commands/outsource-review.md` for scope, backend, launch, and collection. Use `<package-root>/prompts/adversarial-review.md` instead, set missing focus to `(none — challenge the change broadly)`, and preserve the challenge to approach, design, assumptions, and shipping readiness. Never pass `--write` or act on findings.
