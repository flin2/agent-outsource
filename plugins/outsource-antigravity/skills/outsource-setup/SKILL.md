---
name: outsource-setup
description: Use only when the user asks to check agent-outsource backend readiness.
---

This skill file is `<package-root>/skills/outsource-setup/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.

# Check backend readiness

Use the backend explicitly requested by the user or supplied as `opencode`, `codex`, `claude`, or `antigravity`. If none identifies a backend, ask which one to check; never run more than one check. Resolve the installed plugin root two directories above this skill folder and run only its corresponding readiness script:

```bash
bash "<package-root>/scripts/oc-setup.sh" check
```

For Codex, run `bash "<package-root>/scripts/codex-setup.sh" check` instead; for Claude, run `bash "<package-root>/scripts/claude-setup.sh" check` instead; for Antigravity, run `bash "<package-root>/scripts/antigravity-setup.sh" check`.

- Antigravity readiness checks version and help only, without credential reads or model tasks.
- Present the selected script's actual output and a short readiness interpretation.
- OpenCode readiness checks OpenCode and its provider setup; Codex readiness checks the Codex CLI. Report missing setup without installing anything.
- Claude readiness checks the Claude Code CLI's version and help output only; it does not log in or start a task. Login status is read at launch when no route is given or when route `sub` is requested.
- OpenCode's optional PATH shortcuts are only needed when the user explicitly asks to link or unlink them.

