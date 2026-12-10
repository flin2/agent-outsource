---
@@ opencode
description: Retrieve an agent-outsource job result.
@@ end
@@ claude
description: Print a captured agent-outsource job result.
argument-hint: '[job-id] [--stderr|--events]'
disable-model-invocation: true
allowed-tools: Bash(python3:*)
@@ end
@@ codex,antigravity
name: outsource-result
@@ end
@@ codex
description: Retrieve the captured output from an agent-outsource job.
@@ end
@@ antigravity
description: Use only when the user asks to retrieve an agent-outsource result.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-result/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

@@ claude
!`OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" result $ARGUMENTS`
@@ end
@@ codex,antigravity,opencode
Use the explicit job ID supplied by the user or recorded in the conversation:
@@ end

@@ claude
Present the selected artifact. If no job ID was supplied, ask for one or suggest `/outsource:status`. The default selects the final response when available, else partial stdout with a label on stderr. `--stderr` selects diagnostics and `--events` selects the event artifact. OpenCode text output does not produce a separate structured event stream.
@@ end
@@ codex,antigravity,opencode
```bash
OUTSOURCE_JOB_HOST=<host> python3 "<plugin-root>/scripts/outsource-job.py" result "<job-id>" [--stderr|--events]
```
@@ end

@@ codex
Return the selected artifact verbatim. The default selects the final response when available, else partial stdout with a label on stderr. `--stderr` selects diagnostics and `--events` selects the event artifact. OpenCode text output does not produce a separate structured event stream. Claude and Antigravity jobs use the same collection commands and artifacts. Use the state root from the handoff for collection. Do not relaunch the task or claim partial output is a completed result.
@@ end
@@ antigravity
Return the selected artifact verbatim. The default selects the final response when available, else partial stdout with a label on stderr. `--stderr` selects diagnostics and `--events` selects the event artifact. OpenCode text output does not produce a separate structured event stream. Codex, Claude, and Antigravity jobs use the same collection commands and artifacts. Use the state root from the handoff for collection. Do not relaunch the task or claim partial output is a completed result.
@@ end
@@ codex,antigravity,opencode

@@ end
@@ opencode
Return the selected artifact verbatim. The default selects the final response when available, otherwise partial stdout with a label on stderr. `--stderr` selects diagnostics and `--events` selects events. OpenCode, Codex, Claude, and Antigravity jobs share collection commands. Use the handoff state root; do not relaunch the task or claim partial output is complete.
@@ end
