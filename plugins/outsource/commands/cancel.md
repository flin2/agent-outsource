---
description: Cancel a running agent-outsource job.
argument-hint: '[job-id]'
disable-model-invocation: true
allowed-tools: Bash(python3:*)
---

!`OUTSOURCE_JOB_HOST=claude python3 "${CLAUDE_PLUGIN_ROOT}/scripts/outsource-job.py" cancel $ARGUMENTS`

Present the command's actual result. If no job ID was supplied, ask for one or suggest `/outsource:status`.

