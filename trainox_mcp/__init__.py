"""
trainox-mcp — V102 P3.4 (2026-10-24): the Trainox MCP server, generated from the command table.

Every tool is ONE CLI command (`commands.json`, the single source of truth generated from the real CLI
parser): the tool's input schema is the command's arguments, a call runs
`python trainox_cli.py <command> … --json` in a child process, and the one JSON document on stdout is the
tool's structured result. A non-zero exit becomes `is_error` with the CLI's `{"error": {code, message, hint,
next_action, status}}` body plus the exit code, its meaning and a retry policy — the same error catalog as the
API and the CLI. The API key is never a tool input, never in argv and never logged: the child reads
TRAINOX_API_KEY or the saved login, exactly as the CLI does.

    python -m trainox_mcp                       # stdio (for desktop agents)
    python -m trainox_mcp --transport http      # streamable HTTP on loopback port 8765 (/mcp) — never expose it publicly
"""
from __future__ import annotations

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CLI_DIR = os.path.dirname(HERE)


def _library_version() -> str:
    try:
        with open(os.path.join(CLI_DIR, "trainox.py"), encoding="utf-8") as fh:
            m = re.search(r'^__version__\s*=\s*"([^"]+)"', fh.read(4000), re.M)
        return m.group(1) if m else "0"
    except OSError:
        return "0"


__version__ = _library_version()
