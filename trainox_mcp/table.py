"""The tool catalog: commands.json → MCP tools, argument validation, argv building."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from . import CLI_DIR

def default_table() -> str:
    """Where the command table is: TRAINOX_COMMANDS, then the installed copy inside this package (the wheel carries
    it as package data), then `commands.json` next to the CLI in a source checkout."""
    for path in (os.environ.get("TRAINOX_COMMANDS", "").strip(),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)), "commands.json"),
                 os.path.join(CLI_DIR, "commands.json")):
        if path and os.path.exists(path):
            return path
    return os.path.join(CLI_DIR, "commands.json")


DEFAULT_TABLE = default_table()


INSTRUCTIONS = (
    "Trainox: train, label and run computer-vision models. Every tool is one CLI command (`trainox_<noun>_<verb>`) with the "
    "command's own arguments; the result is the command's JSON document. A failed call is is_error with "
    "{error: {code, message, hint, next_action, status}, exit, exit_meaning, retry}: exit 5 = a quota or a limit (wait / top up), "
    "6 = permission or terms, 7 = the server could not be reached (retry with backoff), 3 / 4 = the job failed / was cancelled. "
    "Long operations are jobs: start them with no_wait and follow them with trainox_wait (progress notifications, one per step). "
    "A creating or spending tool takes idempotency_key: repeat the same call with the same key to get the first answer back. "
    "Resources: trainox://commands (the table), trainox://guide/{cli,errors,quickstart}, trainox://whoami, "
    "trainox://projects/{id}, trainox://jobs/{id}, trainox://projects/{id}/health. Prompts are tested recipes."
)

STATIC_RESOURCES = [
    ("trainox://commands", "The command table", "every tool / command with routes, scopes, args, exit and error codes (commands.json)", "application/json"),
    ("trainox://guide/cli", "CLI reference", "every command, flag, scope and exit code — Markdown from the server", "text/markdown"),
    ("trainox://guide/errors", "Error catalog", "every error code: meaning, cause, fix, next_action, CLI exit", "text/markdown"),
    ("trainox://guide/quickstart", "Quick start", "the first ten minutes", "text/markdown"),
    ("trainox://whoami", "Who am I", "the key's account, scope and credits (runs `whoami`)", "application/json"),
]
TEMPLATE_RESOURCES = [
    ("trainox://projects/{id}", "A project", "the project row (runs `project show`)", "application/json"),
    ("trainox://jobs/{id}", "A job", "status, progress, message, steps (runs `status --job`)", "application/json"),
    ("trainox://projects/{id}/health", "Dataset health", "the health report (runs `health show`)", "application/json"),
]
# the flags every command takes and the server supplies (or forbids) itself — never tool inputs
COMMON_DESTS = {"key", "base_url", "debug", "json"}
DESTRUCTIVE_VERBS = {"delete", "purge", "reject-all", "reject-pending", "restore-all-images", "restore-all-projects",
                     "discard", "archive", "cancel"}

EXIT_MEANING_FALLBACK = {
    "0": "success", "1": "the request was refused or failed", "2": "bad usage, or partial / findings",
    "3": "the job ran and failed", "4": "the job was cancelled", "5": "a quota or a limit (credits, caps, 429)",
    "6": "permission or terms", "7": "the server could not be reached",
}
#: what an agent should do with each exit — the same advice as /guide/cli/#cli-exit-codes
RETRY_POLICY = {
    0: {"retry": False, "why": "it worked"},
    1: {"retry": False, "why": "read error.hint and error.next_action; the error catalog has the code"},
    2: {"retry": False, "why": "fix the arguments (the schema is in tools/list) — or read the findings; nothing is blocked"},
    3: {"retry": False, "why": "the job failed on the worker: read error / status; held credits are released"},
    4: {"retry": False, "why": "the job was cancelled; start it again if that was not intended"},
    5: {"retry": True, "after_seconds": 60, "why": "a quota or a rate limit: wait (Retry-After when present), top up or raise the cap; nothing was started"},
    6: {"retry": False, "why": "permission or terms: ask the owner for the role / a bigger key scope, or accept the terms"},
    7: {"retry": True, "after_seconds": 30, "why": "the server could not be reached: retry with backoff; idempotent calls are safe to repeat"},
}


def tool_name(command_name: str) -> str:
    """`images filter-show` → `trainox_images_filter_show` (MCP tool names: [A-Za-z0-9_-], at most 64)."""
    return ("trainox_" + re.sub(r"[^A-Za-z0-9_]+", "_", command_name.strip()))[:64]


def load_table(path: Optional[str] = None) -> Dict[str, Any]:
    with open(path or default_table(), encoding="utf-8") as fh:
        return json.load(fh)


class Catalog:
    """The exposed commands, by tool name."""

    def __init__(self, table: Dict[str, Any]):
        self.table = table
        self.rows: List[Dict[str, Any]] = [r for r in table.get("commands", []) if (r.get("mcp") or {}).get("expose")]
        self.by_tool: Dict[str, Dict[str, Any]] = {tool_name(r["name"]): r for r in self.rows}
        self.exit_meaning: Dict[str, str] = dict(table.get("exit_codes") or EXIT_MEANING_FALLBACK)

    # ------------------------------------------------------------------ tools/list
    def tool_specs(self) -> List[Dict[str, Any]]:
        out = []
        for name, r in self.by_tool.items():
            verb = r["name"].split(" ")[-1]
            schema = dict((r.get("mcp") or {}).get("input_schema") or {"type": "object", "properties": {}})
            props = schema.get("properties") or {}
            out.append({
                "name": name,
                "title": f"trainox {r['name']}",
                "description": self._description(r),
                "input_schema": schema,
                "annotations": {
                    "title": f"trainox {r['name']}",
                    "read_only_hint": r.get("scope") == "read",
                    "destructive_hint": verb in DESTRUCTIVE_VERBS,
                    "idempotent_hint": r.get("scope") == "read" or "idempotency_key" in props,
                    "open_world_hint": True,
                },
                "meta": {"command": r["name"], "scope": r.get("scope"), "exit_codes": r.get("exit_codes"),
                         "docs": (r.get("docs") or {}).get("cli"), "routes": [f"{x['method']} {x['path']}" for x in r.get("routes") or []]},
            })
        return out

    @staticmethod
    def _description(r: Dict[str, Any]) -> str:
        bits = [r.get("help") or f"trainox {r['name']}"]
        bits.append(f"API-key scope: {r.get('scope')}.")
        if r.get("example"):
            bits.append(f"CLI example: {r['example']}")
        if r.get("error_codes"):
            bits.append("Error codes it can return: " + ", ".join(r["error_codes"][:12]) + ("…" if len(r["error_codes"]) > 12 else "") + ".")
        bits.append("Exit codes: " + "/".join(str(c) for c in r.get("exit_codes") or []) + " (see trainox://guide/cli).")
        return " ".join(bits)

    # ------------------------------------------------------------------ coercion + validation
    def coerce(self, row: Dict[str, Any], arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Scalars the schema can take losslessly, before validation. The schemas mirror the CLI's parser, where a
        flag without `type=int` is a string (`--class 216`), so an agent that sends the number 216 — or the string
        "20" for `--epochs` — must not be refused for a difference the CLI itself does not see. Nothing else is
        converted: a wrong TYPE of value (a list for a string, "ten" for an integer) is still `bad_input`."""
        schema = (row.get("mcp") or {}).get("input_schema") or {}
        props = schema.get("properties") or {}
        out = dict(arguments)
        for name, value in list(out.items()):
            want = (props.get(name) or {}).get("type")
            items = ((props.get(name) or {}).get("items") or {}).get("type")
            if want == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
                out[name] = repr(value) if isinstance(value, float) else str(value)
            elif want in ("integer", "number") and isinstance(value, str):
                try:
                    out[name] = int(value) if want == "integer" else float(value)
                except ValueError:
                    pass
            elif want == "array" and isinstance(value, list):
                if items == "string":
                    out[name] = [str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in value]
            elif want == "array" and isinstance(value, (str, int, float)) and not isinstance(value, bool):
                out[name] = [str(value)]   # one value where a list is allowed
        return out

    def validate(self, row: Dict[str, Any], arguments: Dict[str, Any]) -> List[str]:
        schema = (row.get("mcp") or {}).get("input_schema") or {}
        try:
            import jsonschema
        except ImportError:  # the minimal check: required keys present, no unknown keys
            props = set((schema.get("properties") or {}).keys())
            errs = [f"'{k}' is a required property" for k in schema.get("required") or [] if k not in arguments]
            errs += [f"unknown argument '{k}'" for k in arguments if k not in props]
            return errs
        v = jsonschema.Draft202012Validator(schema)
        return [f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in sorted(v.iter_errors(arguments), key=lambda e: list(e.path))]

    # ------------------------------------------------------------------ argv
    @staticmethod
    def _flag(a: Dict[str, Any]) -> str:
        longs = [f for f in a.get("flags") or [] if f.startswith("--")]
        return longs[0] if longs else (a.get("flags") or [""])[0]

    def argv(self, row: Dict[str, Any], arguments: Dict[str, Any]) -> List[str]:
        """The CLI tokens for one call: `<noun> <verb> <positionals…> --flag value … --json` (never --key)."""
        tokens: List[str] = row["name"].split(" ")
        positionals: List[str] = []
        options: List[str] = []
        for a in row.get("args") or []:
            dest = a["dest"]
            if dest in COMMON_DESTS:
                continue
            if dest not in arguments or arguments[dest] is None:
                continue
            value = arguments[dest]
            if a.get("positional"):
                if isinstance(value, list):
                    positionals += [str(v) for v in value]
                else:
                    positionals.append(str(value))
                continue
            flag = self._flag(a)
            if a.get("type") == "boolean":
                const = a.get("const")
                if const is None:
                    if value:
                        options.append(flag)
                elif bool(value) == const and flag not in options:   # a --on / --off pair on one dest: the flag whose const matches
                    options.append(flag)
                continue
            if isinstance(value, list):
                if a.get("nargs") in ("+", "*") or isinstance(a.get("nargs"), int):
                    options += [flag] + [str(v) for v in value]
                else:   # action=append: one flag per value
                    for v in value:
                        options += [flag, str(v)]
                continue
            options += [flag, str(value)]
        return tokens + positionals + options + ["--json"]


def error_doc(code: str, message: str, hint: str = "", next_action: str = "", status: int = 0, exit_code: int = 1,
              exit_meaning: str = "", **extra) -> Dict[str, Any]:
    """The structured error of a failed call: the CLI's shape + exit + retry policy."""
    d = {"error": {"code": code, "message": message, "hint": hint, "next_action": next_action, "status": status},
         "exit": exit_code, "exit_meaning": exit_meaning or EXIT_MEANING_FALLBACK.get(str(exit_code), ""),
         "retry": RETRY_POLICY.get(exit_code, RETRY_POLICY[1])}
    d.update(extra)
    return d


def parse_cli_output(stdout: str, stderr: str, rc: int, exit_meaning: Dict[str, str]) -> Tuple[Dict[str, Any], bool]:
    """(structured document, is_error) from one CLI run under --json."""
    doc: Any = None
    text = stdout.strip()
    if text:
        try:
            doc = json.loads(text)
        except ValueError:
            doc = None
    if rc == 0:
        if doc is None:
            return {"ok": True, "output": text, "stderr_tail": stderr[-800:]}, False
        return (doc if isinstance(doc, dict) else {"result": doc}), False
    err = (doc or {}).get("error") if isinstance(doc, dict) else None
    job = None
    if not isinstance(err, dict) and isinstance(doc, dict) and rc in (3, 4) and "status" in doc:
        # a followed job that failed / was cancelled: the CLI printed the JOB, the exit code says how it ended
        job = doc
        err = {"code": "job_failed" if rc == 3 else "job_canceled", "message": str(doc.get("error") or doc.get("message") or exit_meaning.get(str(rc), "")),
               "hint": "status --job ID shows the steps and the error; held credits are released." if rc == 3 else "Start it again if the cancel was not intended.",
               "next_action": f"trainox_status {{job: {doc.get('id')}}}", "status": 0}
    if not isinstance(err, dict):
        tail = " ".join(stderr.strip().splitlines()[-3:]).strip() if stderr.strip() else ""
        err = {"code": "cli_exit_%d" % rc, "message": tail or f"the command exited with {rc}", "hint": "", "next_action": "", "status": 0}
    out = error_doc(str(err.get("code") or ""), str(err.get("message") or ""), str(err.get("hint") or ""),
                    str(err.get("next_action") or ""), int(err.get("status") or 0), rc, exit_meaning.get(str(rc), ""))
    if job is not None:
        out["job"] = job
    if isinstance(doc, dict):
        for k in ("retry_after", "retry_after_seconds"):
            if k in doc or k in err:
                out["retry"] = dict(out["retry"], retry=True, after_seconds=doc.get(k, err.get(k)))
    return out, True
