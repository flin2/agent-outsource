# Copyright (C) 2026 Feng Lin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Launch the bundled job manager."""

import os
from pathlib import Path
import sys


def main():
    script = Path(__file__).resolve().parent / 'scripts' / 'outsource-job.py'
    os.execv(sys.executable, [sys.executable, str(script), *sys.argv[1:]])
