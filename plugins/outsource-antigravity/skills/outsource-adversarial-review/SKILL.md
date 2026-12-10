---
name: outsource-adversarial-review
description: Use only when the user asks to challenge local changes through agent-outsource.
---

This skill file is `<package-root>/skills/outsource-adversarial-review/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.

# Challenge local changes

Follow `../outsource-review/SKILL.md` for scope selection, backend choice, routing, execution, and collection, with these differences:

- Use `../../prompts/adversarial-review.md`.
- With no user focus, set `{{USER_FOCUS}}` to `(none — challenge the change broadly)`.
- Preserve the challenge to the approach, design, assumptions, and shipping readiness.

This workflow is read-only. Never pass `--write` or act on reported issues.

