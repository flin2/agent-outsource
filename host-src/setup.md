---
@@ opencode
description: Check readiness for a selected agent-outsource backend.
@@ end
@@ claude
description: Check readiness for one selected agent-outsource backend.
argument-hint: '[opencode|codex|claude|antigravity]'
allowed-tools: Bash
@@ end
@@ codex,antigravity
name: outsource-setup
@@ end
@@ codex
description: Check readiness for one selected agent-outsource backend in Codex.
@@ end
@@ antigravity
description: Use only when the user asks to check agent-outsource backend readiness.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-setup/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

@@ claude
Use the backend explicitly requested by the user or supplied as the argument. If neither identifies a backend, ask whether to check `opencode`, `codex`, `claude`, or `antigravity`; never run more than one check. Run only the selected bundled readiness script: `bash "${CLAUDE_PLUGIN_ROOT}/scripts/oc-setup.sh" check` for OpenCode, `bash "${CLAUDE_PLUGIN_ROOT}/scripts/codex-setup.sh" check` for Codex, or `bash "${CLAUDE_PLUGIN_ROOT}/scripts/claude-setup.sh" check` for Claude, or `bash "${CLAUDE_PLUGIN_ROOT}/scripts/antigravity-setup.sh" check` for Antigravity. The Antigravity check runs version and help only, without credential reads or model tasks. Report the script output and what it checked without claiming broader readiness. The Claude check runs version and help output only; it does not log in, read credentials, or start a task, and login status is read at launch when no `--route` is given or when `--route sub` is requested. The OpenCode-only `link` and `unlink` options are available only when the user explicitly asks to manage those shortcuts.
@@ end
@@ codex,antigravity
# Check backend readiness

Use the backend explicitly requested by the user or supplied as `opencode`, `codex`, `claude`, or `antigravity`. If none identifies a backend, ask which one to check; never run more than one check. Resolve the installed plugin root two directories above this skill folder and run only its corresponding readiness script:

```bash
bash "<plugin-root>/scripts/oc-setup.sh" check
```

For Codex, run `bash "<plugin-root>/scripts/codex-setup.sh" check` instead; for Claude, run `bash "<plugin-root>/scripts/claude-setup.sh" check` instead; for Antigravity, run `bash "<plugin-root>/scripts/antigravity-setup.sh" check`.

- Antigravity readiness checks version and help only, without credential reads or model tasks.
- Present the selected script's actual output and a short readiness interpretation.
- OpenCode readiness checks OpenCode and its provider setup; Codex readiness checks the Codex CLI. Report missing setup without installing anything.
- Claude readiness checks the Claude Code CLI's version and help output only; it does not log in or start a task. Login status is read at launch when no route is given or when route `sub` is requested.
- OpenCode's optional PATH shortcuts are only needed when the user explicitly asks to link or unlink them.

@@ end
@@ opencode
Select the backend explicitly requested: `opencode`, `codex`, `claude`, or `antigravity`; ask if missing. Run only its corresponding script: `bash "<package-root>/scripts/oc-setup.sh" check`, `bash "<package-root>/scripts/codex-setup.sh" check`, `bash "<package-root>/scripts/claude-setup.sh" check`, or `bash "<package-root>/scripts/antigravity-setup.sh" check`. Report its output and what it checked. Manage OpenCode shortcuts only on explicit request.
@@ end
