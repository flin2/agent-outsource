#!/usr/bin/env bash
# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
# Antigravity backend help-level capability check.
set -u

usage() {
    cat <<'EOF'
antigravity-setup — check whether the Antigravity CLI supports agent-outsource execution.

Usage:
    antigravity-setup [check]
    antigravity-setup -h, --help

This check runs version and help only. It does not log in, read credentials, or start a model task.
EOF
}

if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != "check" ] && [ "$1" != "-h" ] && [ "$1" != "--help" ]; }; then
    echo "error: unknown command: ${1:-}" >&2
    usage >&2
    exit 2
fi
if [ "$#" -eq 1 ] && { [ "$1" = "-h" ] || [ "$1" = "--help" ]; }; then
    usage
    exit 0
fi

ready=1
if agy_path="$(command -v agy 2>/dev/null)"; then
    echo "agy: found ($agy_path)"
else
    echo "agy: NOT FOUND on PATH"
    echo "advice: install the Antigravity CLI and add it to PATH"
    echo "NOT READY"
    exit 1
fi

scratch="$(mktemp -d "${TMPDIR:-/tmp}/antigravity-setup.XXXXXX")" || {
    echo "error: cannot create a temporary directory" >&2
    exit 1
}
trap 'rm -rf "$scratch"' EXIT

# Capture output in files to avoid truncated piped CLI help.
version_file="$scratch/version.txt"
if agy --version >"$version_file" 2>&1; then
    echo "agy --version: $(head -n 1 "$version_file")"
else
    echo "agy --version: FAILED"
    ready=0
fi
help_file="$scratch/help.txt"
if agy --help >"$help_file" 2>&1; then
    for capability in --print --output-format --conversation --mode --settings --model --effort; do
        if grep -E -q -- "(^|[^[:alnum:]_-])${capability}([^[:alnum:]_-]|$)" "$help_file"; then
            echo "agy --help: supports $capability"
        else
            echo "agy --help: MISSING required option $capability"
            ready=0
        fi
    done
else
    echo "agy --help: FAILED"
    ready=0
fi

if [ "$ready" -eq 1 ]; then
    echo "READY"
    exit 0
fi
echo "NOT READY"
exit 1
