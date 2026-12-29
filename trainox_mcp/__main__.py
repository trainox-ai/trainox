"""`python -m trainox_mcp [--toolset essential|core|readonly|medical|full] [--transport stdio|http] [--host H] [--port N] [--path /mcp] [--base-url URL]`.

The API key is read by the CLI child from TRAINOX_API_KEY or the saved login (`python trainox_cli.py login`); it is
never an option here, never printed, never logged."""
from __future__ import annotations

import argparse
import logging
import os
import sys

from . import __version__
from .profiles import VALID_TOOLSETS, resolve_toolset
from .server import Settings, http_app, serve_stdio


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="trainox-mcp", description="Trainox MCP server — every tool is one CLI command.")
    p.add_argument(
        "--toolset",
        default=None,
        metavar="PROFILE",
        help=f"toolset profile to expose ({', '.join(VALID_TOOLSETS)}; overrides TRAINOX_MCP_TOOLSET; default: full)",
    )
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--path", default="/mcp", help="the streamable-HTTP endpoint path")
    p.add_argument("--base-url", default="", metavar="URL", help="the API address for the CLI child (default: its own / TRAINOX_BASE_URL)")
    p.add_argument("--commands", default=None, metavar="PATH", help="another commands.json (default: the one next to the CLI)")
    p.add_argument("--page-size", type=int, default=50)
    p.add_argument("--call-timeout", type=float, default=None, metavar="SECONDS", help="kill a call that runs longer (default: none)")
    p.add_argument("--log-level", default="INFO")
    p.add_argument("--version", action="store_true")
    a = p.parse_args(argv)
    if a.version:
        print(f"trainox-mcp {__version__}")
        return 0
    try:
        toolset = resolve_toolset(a.toolset, os.environ)
    except ValueError as exc:
        print(f"trainox-mcp: error: {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(level=a.log_level.upper(), stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings(
        base_url=a.base_url,
        table_path=a.commands,
        page_size=a.page_size,
        call_timeout=a.call_timeout,
        toolset=toolset,
    )
    if a.transport == "stdio":
        import anyio

        anyio.run(serve_stdio, settings)
        return 0
    import uvicorn

    uvicorn.run(http_app(settings, path=a.path, host=a.host), host=a.host, port=a.port, log_level=a.log_level.lower())
    return 0


if __name__ == "__main__":
    sys.exit(main())
