#!/usr/bin/env bash
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

usage() {
    echo "usage: installed-copy.sh [WHEEL | --command PATH]" >&2
    exit 2
}

launcher=""
if [[ "${1:-}" == --command ]]; then
    [[ "$#" -eq 2 && -n "$2" ]] || usage
    launcher="$2"
    [[ "$launcher" = /* ]] || launcher="$PWD/$launcher"
    if [[ ! -f "$launcher" || ! -x "$launcher" ]]; then
        echo "Command is not an executable file: $launcher" >&2
        exit 1
    fi
    if ! IFS= read -r shebang < "$launcher" || [[ "$shebang" != '#!'/* || ! -x "${shebang:2}" ]]; then
        echo "Expected a direct interpreter path in the command's shebang: $launcher" >&2
        exit 1
    fi
    interpreter="${shebang:2}"
elif [ "$#" -gt 1 ]; then
    usage
fi

HERE="$(cd "$(dirname "$0")" && pwd -P)"
ROOT="$(cd "$HERE/.." && pwd -P)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/outsource-installed.XXXXXX")"
job_id=""
cleanup() {
    if [ -n "$job_id" ]; then
        "${outsource[@]}" cancel "$job_id" --timeout 8 >/dev/null 2>&1 || true
        "${outsource[@]}" wait "$job_id" --timeout 8 >/dev/null 2>&1 || true
    fi
    rm -rf -- "$WORK"
}
trap cleanup EXIT

if [ -z "$launcher" ]; then
    if [ "$#" -eq 1 ]; then
        wheel="$1"
        [[ "$wheel" = /* ]] || wheel="$PWD/$wheel"
    else
        uv build "$ROOT" --python "$(command -v python3)" --no-create-gitignore --out-dir "$WORK/dist"
        wheels=("$WORK"/dist/*.whl)
        if [ "${#wheels[@]}" -ne 1 ] || [ ! -f "${wheels[0]}" ]; then
            echo "Expected one built wheel in $WORK/dist" >&2
            exit 1
        fi
        wheel="${wheels[0]}"
    fi

    launcher="$WORK/venv/bin/outsource"
    interpreter="$WORK/venv/bin/python"
    python3 -m venv "$WORK/venv"
    "$interpreter" -m pip --isolated install --no-index --no-deps --no-cache-dir "$wheel"
fi

export HOME="$WORK/home"
export XDG_CONFIG_HOME="$HOME/.config" XDG_STATE_HOME="$HOME/.local/state"
export XDG_DATA_HOME="$HOME/.local/share" XDG_CACHE_HOME="$HOME/.cache"
export OUTSOURCE_MODEL_CONFIG="$XDG_CONFIG_HOME/agent-outsource/config.json"
unset PYTHONPATH OUTSOURCE_JOB_HOST OUTSOURCE_JOB_CONVERSATION_ID
unset CLAUDE_CODE_SESSION_ID CODEX_THREAD_ID CODEX_SESSION_ID ANTIGRAVITY_CONVERSATION_ID OPENCODE_SESSION_ID
mkdir -p "$HOME" "$WORK/bin" "$WORK/repo"
cp -p "$HERE/fixtures/opencode" "$WORK/bin/opencode"
export PATH="$WORK/bin:$PATH"
export OC_STUB_SESSIONS=1
export OC_STUB_ARGS_FILE="$WORK/stub.args" OC_STUB_CWD_FILE="$WORK/stub.cwd"
export OC_STUB_MODE_FILE="$WORK/stub.mode" OC_STUB_TITLE_FILE="$WORK/stub.title"

cd "$WORK"
outsource=( "$launcher" --state-dir "$WORK/state" )
"${outsource[@]}" --help

model=opencode/glm-5.10
job_id="$("${outsource[@]}" run --backend opencode --route sub --model "$model" --dir "$WORK/repo" 'Installed-copy fixture')"
if ! "${outsource[@]}" wait "$job_id" --timeout 60 --interval 0.1; then
    "${outsource[@]}" status "$job_id" --json >&2 || true
    "${outsource[@]}" result "$job_id" --stderr >&2 || true
    exit 1
fi
result="$("${outsource[@]}" result "$job_id")"
if [[ "$result" != *"STUB_OK colored line"* || "$result" != *"STUB_MODEL=$model;"* ]]; then
    printf 'Unexpected installed job result\n%s\n' "$result" >&2
    exit 1
fi
"${outsource[@]}" status "$job_id" --json | "$interpreter" -I -c '
import json
import sys

session_id = json.load(sys.stdin)["backend_session_id"]
if session_id != "ses_mine":
    sys.exit("Unexpected recorded session ID: {!r}".format(session_id))
'
job_id=""

"$interpreter" -I - <<'PY'
from importlib.metadata import version
import os
from pathlib import Path
import sys

import agent_outsource
from agent_outsource.scripts.outsource import __version__

if version("agent-outsource") != __version__:
    sys.exit("Distribution version differs from __version__")
scripts = Path(agent_outsource.__file__).resolve().parent / "scripts"
for name in ("oc-sub.sh", "oc-api.sh", "oc-run.sh", "oc-model.py", "oc-session.py", "outsource-job.py"):
    path = scripts / name
    if not path.is_file() or not os.access(path, os.X_OK):
        sys.exit("Installed {} is missing or is not executable".format(name))
print("OK: installed agent-outsource {} ran the OpenCode fixture and retained executable scripts".format(__version__))
PY
