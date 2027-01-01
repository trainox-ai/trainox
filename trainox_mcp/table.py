"""The tool catalog: commands.json → MCP tools, argument validation, argv building."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import CLI_DIR, __version__
from .profiles import is_mixed_read_command, prune_schema_for_readonly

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


OFFLINE_REVISION = "2026-12-29"

INSTRUCTIONS = (
    "Trainox: 100% permissive (Apache-2.0 / BSD-3-Clause / MIT) computer-vision dataset studio, active learning, "
    "Research Use Only (RUO) DICOM/NIfTI medical imaging, and .safetensors + ONNX model training. "
    "Every catalog tool maps one-to-one to a CLI command (`trainox_<noun>_<verb>`) and returns JSON. "
    "Start with `--toolset essential` (or `TRAINOX_MCP_TOOLSET=essential`) for a safe read-only onboarding surface; "
    "other profiles are `core`, `readonly`, `medical`, and `full` (default). Use `trainox_tools_search` to discover "
    "any command locally with zero network calls, and `trainox_cli_call` as a controlled escape hatch (the Trainox "
    "server always enforces your API key's real read/write/run scope). "
    "A failed call sets `is_error=true` with `{error: {code, message, hint, next_action, status}, exit, exit_meaning, "
    "retry}`: exit 5 = quota/limit (wait / top up), 6 = permission or terms, 7 = unreachable (retry with backoff), "
    "3 / 4 = job failed / cancelled. Long operations return a job; start with `no_wait` and follow with `trainox_wait`. "
    "Offline zero-key resources: `trainox://quickstart`, `trainox://models-and-licenses`, `trainox://errors`, "
    "`trainox://commands`. Dynamic resources: `trainox://guide/{cli,errors,quickstart}`, `trainox://whoami`, "
    "`trainox://projects/{id}`, `trainox://jobs/{id}`, `trainox://projects/{id}/health`."
)

STATIC_RESOURCES = [
    ("trainox://quickstart", "Offline quickstart", "Zero-network permissive quickstart (uvx/pipx, --toolset essential, .safetensors -o .)", "text/markdown"),
    ("trainox://models-and-licenses", "Models & permissive licenses", "Zero-network 100% permissive model matrix (Apache-2.0 / BSD-3-Clause / MIT, RUO boundary)", "text/markdown"),
    ("trainox://errors", "Offline error & exit-code guide", "Zero-network CLI/MCP exit codes (0..7), retry policy, and key error codes", "text/markdown"),
    ("trainox://commands", "The command table", "Zero-network local command catalog (commands.json) with revision date and live CLI guide URL", "application/json"),
    ("trainox://guide/cli", "CLI reference", "every command, flag, scope and exit code — Markdown from the server", "text/markdown"),
    ("trainox://guide/errors", "Error catalog", "every error code: meaning, cause, fix, next_action, CLI exit", "text/markdown"),
    ("trainox://guide/quickstart", "Quick start", "the first ten minutes — live Markdown from the server", "text/markdown"),
    ("trainox://whoami", "Who am I", "the key's account, scope and credits (runs `whoami`)", "application/json"),
]
TEMPLATE_RESOURCES = [
    ("trainox://projects/{id}", "A project", "the project row (runs `project show`)", "application/json"),
    ("trainox://jobs/{id}", "A job", "status, progress, message, steps (runs `status --job`)", "application/json"),
    ("trainox://projects/{id}/health", "Dataset health", "the health report (runs `health show`)", "application/json"),
]
# the flags every command takes and the server supplies (or forbids) itself — never tool inputs
COMMON_DESTS = {"key", "base_url", "debug", "json"}
DESTRUCTIVE_VERBS = {
    "delete", "purge", "revoke", "cancel", "remove", "discard", "reject",
    "reject-all", "reject-pending", "untrack", "archive", "clear",
    "abort-upload", "cancel-try", "leave", "restore-all-images", "restore-all-projects",
}
_DESTRUCTIVE_TOKENS = frozenset({
    "delete", "purge", "revoke", "cancel", "remove", "discard", "reject",
    "untrack", "clear", "abort",
})
# Draft-only discard actions that never delete committed ground-truth data.
_NON_DESTRUCTIVE_COMMANDS = frozenset({"seg discard"})


def offline_resource_text(uri: str, catalog: Optional["Catalog"] = None) -> Optional[Tuple[str, str]]:
    """Return `(text, mime_type)` for built-in zero-network, zero-key offline resources, else None."""
    if uri == "trainox://commands":
        tbl = dict((catalog.table if catalog is not None else load_table()) or {})
        tbl["revision_date"] = OFFLINE_REVISION
        tbl["live_url"] = "https://trainox.ai/guide/cli/"
        return json.dumps(tbl, ensure_ascii=False), "application/json"

    if uri == "trainox://quickstart":
        md = f"""# Trainox Quickstart (Offline Resource)

- **Revision:** `{OFFLINE_REVISION}` · **Package:** `trainox-mcp {__version__}`
- **Live URL:** https://trainox.ai/guide/quickstart/

## 1. Install & Run MCP (PyPI)

```bash
# Zero-install MCP server (recommended safe onboarding profile)
uvx trainox-mcp --toolset essential

# Isolated global CLI + MCP server
pipx install trainox-mcp
trainox-mcp --toolset essential

# Python SDK + CLI + MCP in a project venv
pip install trainox-mcp

# Git fallback
pipx install git+https://github.com/trainox-ai/trainox.git
```

## 2. Configure an API Key

Create a least-privilege key (`read`, `write`, or `run`, with an optional credit ceiling) at
https://app.trainox.ai/app/settings (Settings -> API keys):

```bash
export TRAINOX_API_KEY=tx_live_...
trainox doctor
trainox whoami
```

## 3. Permissive End-to-End Loop (.safetensors & ONNX)

Trainox imports plain image folders, **YOLO-format annotation ZIPs** (`class cx cy w h .txt` + `data.yaml`),
and **COCO JSON**, while training exclusively on 100% permissive engines (`D-FINE`, `Mask R-CNN v2`,
`MobileNetV3-Large`/`ConvNeXt-Tiny`, `UNet2D`/`ResNet34-UNet` RUO):

```bash
trainox upload ./photos -p helmets          # folder or YOLO-format annotation ZIP
trainox estimate -p helmets --epochs 50     # free price quote
trainox train -p helmets --epochs 50 -y     # trains permissive D-FINE (.safetensors)
trainox download -p helmets -o .            # preserves server's .safetensors filename
```

## 4. Toolset Profiles & Escape Hatch

Set `--toolset <profile>` or `TRAINOX_MCP_TOOLSET=<profile>`:
- `essential`: 16 read-only inspection & quote tools + `trainox_tools_search` & `trainox_cli_call`
- `core`: common vision workflow (upload, review, split, versions, auto-label/seg, train, export, download)
- `readonly`: strictly `scope == "read"` tools (pairs with a `read` API key)
- `medical`: Research Use Only (RUO) volumetric / 2.5D DICOM & NIfTI workflows
- `full`: all exposed catalog tools + 2 meta-tools (default)
"""
        return md, "text/markdown"

    if uri == "trainox://models-and-licenses":
        md = f"""# Trainox Models & Permissive Licenses (Offline Resource)

- **Revision:** `{OFFLINE_REVISION}` · **Package:** `trainox-mcp {__version__}`
- **Live URL:** https://trainox.ai/guide/models-and-licenses/
- **Machine-readable API:** https://trainox.ai/api/v1/models/capabilities/

Every active model, trainer, inference engine, and checkpoint on Trainox uses strictly permissive licenses
(`Apache-2.0`, `BSD-3-Clause`, or `MIT`) — zero `ultralytics` (`AGPL-3.0`), zero `YOLO*` weights, zero `SAM 3`,
zero `Objects365`-pretrained checkpoints, and zero `MedSAM 2`.

| Capability | Model Family & Tiers | License | Output / Scope |
|---|---|---|---|
| Object detection (`detect`) | `D-FINE` (`-coco` checkpoints only; `fast` / `balanced` / `accurate`) | Apache-2.0 | `.safetensors` + NMS-free ONNX (`phone_pwa` < 10 MB on `fast`) |
| Instance segmentation (`segment`) | Torchvision `Mask R-CNN v2` (`balanced` default / `fast`) | BSD-3-Clause | `.safetensors` + desktop/server ONNX |
| Image classification (`classification`) | `MobileNetV3-Large` (`fast`, default), `ConvNeXt-Tiny` (`balanced`), `Scratch CNN` | BSD-3-Clause / MIT | `.safetensors` + ONNX (`phone_pwa` FP16 < 10 MB on `fast`) |
| Medical segmentation (`segmentation-medical`) | `UNet2D` (`fast`, default), `ResNet34-UNet` 2D/2.5D (`balanced`) | MIT / BSD-3-Clause | `.safetensors` + ONNX · **Research Use Only (RUO)** |
| Interactive segmentation (`interactive_segment`) | `SAM 2.1` | Apache-2.0 | Server-side assistant only |
| Open-vocabulary auto-label (`open_vocab_detect`) | `OWLv2` (WebLI, zero Objects365) | Apache-2.0 | Server-side assistant only |
| Semantic search (`semantic_search`) | OpenAI `CLIP` ViT-B/32 | MIT | Server-side assistant only |

## Formats, Attribution & Medical RUO Boundary

- **Zero-pickle `.safetensors` (`trainox-safetensors/1`):** all four trainable tasks persist weights as `.safetensors` with embedded JSON manifests (no Python pickle).
- **Commercial attribution:** exports ship `sidecar.json`, `LICENSE_NOTICE.txt`, and `THIRD_PARTY_LICENSES.txt`; inspect any model via `trainox models rights <id>`.
- **Dataset formats:** YOLO-format `.txt` + `data.yaml` ZIPs and COCO JSON are supported strictly as dataset import/export layouts (file formats carry no model license).
- **Research Use Only (RUO):** medical projects and models are strictly for research, not medical devices, and must never be used for clinical diagnosis or treatment decisions.
"""
        return md, "text/markdown"

    if uri == "trainox://errors":
        exit_lines = "\n".join(
            f"| `{code}` | {EXIT_MEANING_FALLBACK[str(code)]} | {'yes (~' + str(RETRY_POLICY[code].get('after_seconds', '')) + 's)' if RETRY_POLICY[code]['retry'] else 'no'} | {RETRY_POLICY[code]['why']} |"
            for code in sorted(RETRY_POLICY)
        )
        md = f"""# Trainox Errors & Exit Codes (Offline Resource)

- **Revision:** `{OFFLINE_REVISION}` · **Package:** `trainox-mcp {__version__}`
- **Live URL:** https://trainox.ai/guide/errors/

## Structured MCP Error Envelope

Every failed tool call returns `isError: true` with JSON:

```json
{{
  "error": {{"code": "...", "message": "...", "hint": "...", "next_action": "...", "status": 0}},
  "exit": 1,
  "exit_meaning": "...",
  "retry": {{"retry": false, "why": "..."}}
}}
```

## CLI / MCP Exit Codes (0..7) & Retry Policy

| Exit | Meaning | Retry? | Guidance |
|---|---|---|---|
{exit_lines}

## Key Error Codes

- `no_key` (exit 1): No `TRAINOX_API_KEY` or saved `trainox login` found. Create a key at https://app.trainox.ai/app/settings and set `TRAINOX_API_KEY`.
- `invalid_key` / `bad_key` (HTTP 401, exit 1): Key is wrong, revoked, expired, or at its credit ceiling. Create a new key in Settings -> API keys.
- `key_scope` / `needs_bigger_scope` / `not_available_to_keys` (HTTP 403, exit 6): Key scope (`read`/`write`/`run`) is too narrow or endpoint is browser-only.
- `insufficient_credits` / `api_key_limit_reached` (HTTP 402, exit 5): Balance or per-key credit ceiling reached; check `trainox whoami` or shorten the run.
- `rate_limited` (HTTP 429, exit 5): Wait `retry.after_seconds` (`Retry-After`) and repeat with the same `idempotency_key`.
- `legacy_ultralytics_retired` (HTTP 409): Pre-cutover `.pt` checkpoint is permanently read-only; retrain on permissive `.safetensors`.
- `medical_val_series_missing` (HTTP 409): Medical project lacks a usable validation series (silent slice fallback is disabled).
- `profile_readonly` (exit 6): Local MCP `--toolset readonly` UX guard blocked a non-read tool call.
- `confirmation_required` (exit 2): Local MCP `--toolset essential` UX guard requires `confirm_mutation: true` on `trainox_cli_call` for `write`/`run` commands.
"""
        return md, "text/markdown"

    return None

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
    @staticmethod
    def annotations_for(r: Dict[str, Any], *, toolset: str = "full") -> Dict[str, Any]:
        verb = r["name"].split(" ")[-1]
        schema = (r.get("mcp") or {}).get("input_schema") or {}
        props = schema.get("properties") or {}
        is_read_base = r.get("scope") == "read"
        cmd_name = str(r.get("name") or "").strip()
        has_mutating_flags = is_mixed_read_command(cmd_name) and toolset not in ("readonly", "essential")
        is_read = is_read_base and not has_mutating_flags
        is_destructive = (not is_read_base) and (cmd_name not in _NON_DESTRUCTIVE_COMMANDS) and (
            verb in DESTRUCTIVE_VERBS
            or any(tok in _DESTRUCTIVE_TOKENS for tok in verb.split("-"))
        )
        return {
            "title": f"trainox {r['name']}",
            "read_only_hint": is_read,
            "destructive_hint": is_destructive,
            "idempotent_hint": is_read or "idempotency_key" in props,
            "open_world_hint": True,
        }

    def tool_specs(self, tool_names: Optional[Iterable[str]] = None, *, toolset: str = "full") -> List[Dict[str, Any]]:
        selected = list(self.by_tool.keys()) if tool_names is None else [n for n in tool_names if n in self.by_tool]
        out = []
        for name in selected:
            r = self.by_tool[name]
            schema = dict((r.get("mcp") or {}).get("input_schema") or {"type": "object", "properties": {}})
            if toolset in ("readonly", "essential") and is_mixed_read_command(r.get("name") or ""):
                schema = prune_schema_for_readonly(r["name"], schema)
            out.append({
                "name": name,
                "title": f"trainox {r['name']}",
                "description": self._description(r),
                "input_schema": schema,
                "annotations": self.annotations_for(r, toolset=toolset),
                "meta": {"command": r["name"], "scope": r.get("scope"), "exit_codes": r.get("exit_codes"),
                         "docs": (r.get("docs") or {}).get("cli"), "routes": [f"{x['method']} {x['path']}" for x in r.get("routes") or []]},
            })
        return out

    @staticmethod
    def _description(r: Dict[str, Any]) -> str:
        bits = []
        if r.get("scope") == "browser":
            bits.append("[Browser session only — not available to API keys]")
        bits.append(r.get("help") or f"trainox {r['name']}")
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
        errs: List[str] = []
        try:
            import jsonschema
        except ImportError:  # the minimal check: required keys present, no unknown keys
            props = set((schema.get("properties") or {}).keys())
            errs = [f"'{k}' is a required property" for k in schema.get("required") or [] if k not in arguments]
            errs += [f"unknown argument '{k}'" for k in arguments if k not in props]
        else:
            v = jsonschema.Draft202012Validator(schema)
            errs = [f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in sorted(v.iter_errors(arguments), key=lambda e: list(e.path))]
        # Guard against flag injection via positional arguments (e.g., passing "--activate" into a positional slot).
        for a in row.get("args") or []:
            if not a.get("positional"):
                continue
            dest = a["dest"]
            if dest not in arguments or arguments[dest] is None:
                continue
            val = arguments[dest]
            vals = val if isinstance(val, list) else [val]
            for item in vals:
                if isinstance(item, str) and item.strip().startswith("-"):
                    errs.append(f"{dest}: positional argument must not start with '-' ({item!r})")
        return errs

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
                vals = value if isinstance(value, list) else [value]
                for v in vals:
                    s = str(v)
                    if s.strip().startswith("-"):
                        raise ValueError(f"Positional argument {dest!r} must not start with '-': {s!r}")
                    positionals.append(s)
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


def _try_json_from_text(text: str) -> Any:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        pass
    # Fallback: last JSON object line in stderr/stdout
    for line in reversed(raw.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                return json.loads(s)
            except ValueError:
                continue
    return None


def parse_cli_output(
    stdout: str,
    stderr: str,
    rc: int,
    exit_meaning: Dict[str, str],
    *,
    command_name: str = "",
) -> Tuple[Dict[str, Any], bool]:
    """(structured document, is_error) from one CLI run under --json."""
    doc: Any = _try_json_from_text(stdout)
    text = stdout.strip()
    if rc == 0:
        if doc is None:
            return {"ok": True, "output": text, "stderr_tail": stderr[-800:]}, False
        return (doc if isinstance(doc, dict) else {"result": doc}), False

    # Semantic non-zero diagnostic completions: valid structured application reports, NOT transport crashes.
    cmd = str(command_name or "").strip().lower()
    if isinstance(doc, dict):
        if rc == 2 and (cmd in ("health refresh", "health show") or ("findings" in doc and "state" in doc)):
            return {**doc, "exit_code": 2}, False
        if rc == 1 and (cmd == "pack verify" or ("verified" in doc and ("checks" in doc or "recomputed" in doc or "pack_id" in doc))):
            return {**doc, "exit_code": 1}, False
        if rc in (1, 2) and (
            doc.get("check") is True
            or (
                "findings" in doc
                and "parent" in doc
                and "defaults" in doc
                and doc.get("code") not in ("finetune_blocked", "finetune_unacknowledged")
            )
        ):
            return {**doc, "exit_code": rc}, False

    if doc is None and stderr.strip():
        # G2.10 (P2-06): If an outer MCP timeout killed the CLI after an async export job was accepted,
        # recover the accepted job snapshot emitted on stderr so job_id & phase are never lost.
        for line in reversed(stderr.splitlines()):
            s_line = line.strip()
            if s_line.startswith("[accepted_job]"):
                raw_snap = s_line[len("[accepted_job]"):].strip()
                parsed_snap = _try_json_from_text(raw_snap)
                if isinstance(parsed_snap, dict) and parsed_snap.get("job_id"):
                    jid = parsed_snap["job_id"]
                    phase = str(parsed_snap.get("phase") or parsed_snap.get("status") or "queued")
                    status_s = str(parsed_snap.get("status") or phase)
                    doc = {
                        **parsed_snap,
                        "ok": False,
                        "accepted": True,
                        "completed": False,
                        "timed_out": True,
                        "job_id": jid,
                        "phase": phase,
                        "status": status_s,
                        "error": {
                            "code": "export_wait_timed_out",
                            "message": f"Export job #{jid} was accepted ({phase}) and is still running after the wait timeout.",
                            "hint": "Do not submit a duplicate export; follow the accepted job or list exports for this model.",
                            "next_action": str(parsed_snap.get("next_action") or f"trainox wait {jid} --json"),
                            "status": 0,
                        },
                    }
                    break
        if doc is None:
            doc = _try_json_from_text(stderr)

    err = (doc or {}).get("error") if isinstance(doc, dict) else None
    job = None
    extra_fields: Dict[str, Any] = {}
    _STRUCTURED_KEYS = (
        "findings", "blocks", "open_warnings", "unacknowledged_warnings",
        "recommended_ack", "defaults", "inherit", "parent", "reasons",
        "series_diagnostics", "checks", "auth", "series",
        "accepted", "completed", "timed_out", "waited", "job_id", "job",
        "phase", "status", "export", "artifact_id", "idempotency_key",
        "next_action", "next_actions",
    )
    if isinstance(err, dict):
        for k in _STRUCTURED_KEYS:
            if k in err:
                extra_fields[k] = err[k]
        if isinstance(doc, dict):
            for k in _STRUCTURED_KEYS:
                if k in doc and k not in extra_fields:
                    extra_fields[k] = doc[k]
    if not isinstance(err, dict) and isinstance(doc, dict) and rc in (3, 4) and "status" in doc:
        # a followed job that failed / was cancelled: the CLI printed the JOB, the exit code says how it ended
        job = doc
        err = {"code": "job_failed" if rc == 3 else "job_canceled", "message": str(doc.get("error") or doc.get("message") or exit_meaning.get(str(rc), "")),
               "hint": "status --job ID shows the steps and the error; held credits are released." if rc == 3 else "Start it again if the cancel was not intended.",
               "next_action": f"trainox_status {{job: {doc.get('id')}}}", "status": 0}
    if not isinstance(err, dict) and isinstance(doc, dict) and (doc.get("code") or "checks" in doc):
        # Structured diagnostic / error dict without nested {"error": ...} wrapper (e.g. doctor, train finetune refusal)
        tail = " ".join(stderr.strip().splitlines()[-3:]).strip() if stderr.strip() else ""
        http_status = doc.get("status") if isinstance(doc.get("status"), int) else 0
        err = {
            "code": str(doc.get("code") or f"cli_exit_{rc}"),
            "message": str(doc.get("message") or doc.get("detail") or doc.get("advice") or doc.get("hint") or tail or f"the command exited with {rc}"),
            "hint": str(doc.get("hint") or doc.get("advice") or ""),
            "next_action": str(doc.get("next_action") or ""),
            "status": http_status,
        }
        for k, v in doc.items():
            if k not in ("error", "exit", "exit_meaning", "retry"):
                extra_fields[k] = v
    if not isinstance(err, dict):
        tail = " ".join(stderr.strip().splitlines()[-3:]).strip() if stderr.strip() else ""
        err = {"code": "cli_exit_%d" % rc, "message": tail or f"the command exited with {rc}", "hint": "", "next_action": "", "status": 0}
    code_s = str(err.get("code") or "")
    hint_s = str(err.get("hint") or "")
    next_s = str(err.get("next_action") or "")
    status_i = int(err.get("status") or 0)
    if not hint_s:
        if code_s == "no_key":
            hint_s = "Set TRAINOX_API_KEY=tx_live_... or create a key at https://app.trainox.ai/app/settings."
        else:
            hint_s = str((RETRY_POLICY.get(rc) or RETRY_POLICY[1]).get("why") or "")
    if not next_s:
        if code_s in ("no_key", "bad_key", "invalid_key") or status_i == 401:
            next_s = "Set a valid TRAINOX_API_KEY from https://app.trainox.ai/app/settings (Settings -> API keys) or run `trainox login`."
        elif code_s in ("key_scope", "needs_bigger_scope", "not_available_to_keys") or status_i == 403 or rc == 6:
            next_s = "Create an API key with the required scope at https://app.trainox.ai/app/settings (GET /api/v1/api-keys/self/ shows current scope)."
        elif status_i in (402, 429) or rc == 5:
            next_s = "Check balance/limits (`trainox whoami`) or wait retry.after_seconds before retrying."
        else:
            next_s = "Read error.hint and trainox://errors (or https://trainox.ai/guide/errors/)."
    out = error_doc(code_s, str(err.get("message") or ""), hint_s,
                    next_s, status_i, rc, exit_meaning.get(str(rc), ""))
    for k, v in extra_fields.items():
        if k not in out:
            out[k] = v
    if job is not None:
        out["job"] = job
    if isinstance(doc, dict):
        for k in ("retry_after", "retry_after_seconds"):
            if k in doc or k in err:
                out["retry"] = dict(out["retry"], retry=True, after_seconds=doc.get(k, err.get(k)))
    return out, True
