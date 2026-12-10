---
@@ opencode
description: Cancel an agent-outsource job.
@@ end
@@ claude
description: Cancel a running agent-outsource job.
argument-hint: '[job-id]'
disable-model-invocation: true
allowed-tools: Bash(python3:*)
@@ end
@@ codex,antigravity
name: outsource-cancel
@@ end
@@ codex
description: Cancel a specific running agent-outsource job when requested.
@@ end
@@ antigravity
description: Use only when the user asks to cancel an agent-outsource job.
@@ end
---
@@ opencode

Arguments: $ARGUMENTS

Use `<package-root>` as the absolute package path. Run manager calls directly in this user's session, never in a subagent, and prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=opencode`. If `<package-root>` does not exist, stop and tell the user to rerun `python3 <new package>/scripts/opencode-install.py install` from the updated package.
@@ end
@@ antigravity

This skill file is `<package-root>/skills/outsource-cancel/SKILL.md`; the package root is two directories above it. Build absolute command paths from that root and take arguments from the user's request. Run manager calls directly from the user's conversation, with no launcher agent. Prefix every manager call, including printed collection commands, with `OUTSOURCE_JOB_HOST=antigravity`.
@@ end

@@ claude
!`OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" cancel $ARGUMENTS`
@@ end
@@ codex,antigravity,opencode
Identify the requested job by its explicit ID or the conversation's recorded handoff. Run:
@@ end

@@ claude
Present the command's actual result. If no job ID was supplied, ask for one or suggest `/outsource:status`.
@@ end
@@ codex,antigravity,opencode
```bash
OUTSOURCE_JOB_HOST=<host> python3 "<plugin-root>/scripts/outsource-job.py" cancel "<job-id>"
```
@@ end

@@ codex,antigravity,opencode
Present the actual result. If cancelling from a handoff, use its exact `cancel` command and state root. Leave any backend edits in place.

@@ end
