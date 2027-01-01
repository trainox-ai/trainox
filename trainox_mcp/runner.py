"""Run one CLI command in a child process: stdout = the JSON answer, stderr = human lines (progress is read
from them), cancellation terminates the child. The API key is never on the command line."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Awaitable, Callable, Dict, List, Optional

import anyio

from . import CLI_DIR

CLI_SCRIPT = os.path.join(CLI_DIR, "trainox_cli.py")


def cli_argv0() -> List[str]:
    """How to start the CLI: the script next to this package in the source tree, else `-m trainox_cli` (an
    installed wheel, where trainox_cli is an importable module and no path is guaranteed)."""
    return [sys.executable, CLI_SCRIPT] if os.path.exists(CLI_SCRIPT) else [sys.executable, "-m", "trainox_cli"]
_STEP = re.compile(r"^\s*\[(\d+)/(\d+)\]\s*(.*)$")
_PCT = re.compile(r"^\s*(\d{1,3})%\s+(\S+)\s*(.*)$")
_BAR_PCT = re.compile(r"(\d{1,3})%\s+(\S+)\s*(.*)$")
STDERR_KEEP = 4000

ProgressFn = Callable[[float, Optional[float], str], Awaitable[None]]


@dataclass
class RunResult:
    returncode: int
    stdout: str
    stderr: str
    argv: List[str]


def child_env(base_url: str = "", extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    if base_url:
        env["TRAINOX_BASE_URL"] = base_url
    env.update(extra or {})
    return env


def progress_of(line: str):
    """A CLI step / percent line → (progress, total, message) or None."""
    m = _STEP.match(line)
    if m:
        return float(m.group(1)), float(m.group(2)), m.group(3).strip()
    m = _PCT.match(line) or _BAR_PCT.search(line)
    if m:
        return float(m.group(1)), 100.0, f"{m.group(2)} {m.group(3)}".strip()
    return None


async def run_cli(argv: List[str], *, base_url: str = "", on_progress: Optional[ProgressFn] = None,
                  timeout: Optional[float] = None, python: str = sys.executable, script: str = "",
                  env_extra: Optional[Dict[str, str]] = None) -> RunResult:
    cmd = ([python, script] if script else cli_argv0()) + list(argv)
    env = child_env(base_url, env_extra)
    out_chunks: List[bytes] = []
    err_lines: List[str] = []
    err_bytes = 0

    async def pump_stdout(stream):
        async for chunk in stream:
            out_chunks.append(chunk)

    async def pump_stderr(stream):
        nonlocal err_bytes
        buf = b""
        async for chunk in stream:
            buf += chunk
            while b"\n" in buf or b"\r" in buf:
                i = min(x for x in (buf.find(b"\n"), buf.find(b"\r")) if x >= 0)
                line, buf = buf[:i].decode("utf-8", "replace"), buf[i + 1:]
                if line.strip():
                    err_lines.append(line)
                    err_bytes += len(line)
                    while err_bytes > STDERR_KEEP and len(err_lines) > 1:
                        err_bytes -= len(err_lines.pop(0))
                    p = progress_of(line)
                    if p and on_progress:
                        await on_progress(*p)
        if buf.strip():
            err_lines.append(buf.decode("utf-8", "replace"))

    # DEVNULL, never None: on stdio transport this server's own stdin is the client's JSON-RPC stream, and an
    # inherited stdin would let a CLI prompt read the protocol. With no stdin the CLI is non-interactive by its own
    # rule (`interactive()` is false), so it refuses to spend without `yes` instead of waiting for an answer.
    cwd = CLI_DIR if os.path.isdir(CLI_DIR) and os.path.exists(CLI_SCRIPT) else None
    process = await anyio.open_process(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL)
    timed_out = False
    try:
        with anyio.fail_after(timeout) if timeout else anyio.CancelScope():
            async with anyio.create_task_group() as tg:
                tg.start_soon(pump_stdout, process.stdout)
                tg.start_soon(pump_stderr, process.stderr)
            rc = await process.wait()
    except TimeoutError:
        timed_out = True
        try:
            process.terminate()
            with anyio.move_on_after(3):
                await process.wait()
            if process.returncode is None:
                process.kill()
        except Exception:  # noqa: BLE001
            pass
        err_lines.append(f"MCP tool call timed out after {timeout}s")
        rc = 124
    except BaseException:
        # cancelled by the client (notifications/cancelled) or a crash: the child must not outlive the call
        try:
            process.terminate()
            with anyio.move_on_after(3):
                await process.wait()
            if process.returncode is None:
                process.kill()
        except Exception:  # noqa: BLE001
            pass
        raise
    stdout_text = b"".join(out_chunks).decode("utf-8", "replace")
    stderr_text = "\n".join(err_lines)
    if timed_out and not stdout_text.strip():
        return RunResult(124, stdout_text, stderr_text, list(argv))
    return RunResult(rc, stdout_text, stderr_text, list(argv))
