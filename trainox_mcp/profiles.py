"""Deterministic MCP toolset profiles and meta-tools (`trainox_tools_search`, `trainox_cli_call`).

Hiding tools via `--toolset` (or `TRAINOX_MCP_TOOLSET`) is an ergonomics and context-window guard, NEVER a
security boundary: the Trainox backend always enforces the API key's real `read` / `write` / `run` scope.
"""
from __future__ import annotations

import os
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

VALID_TOOLSETS: Tuple[str, ...] = ("essential", "core", "readonly", "medical", "full")

META_TOOLS: Tuple[str, ...] = ("trainox_tools_search", "trainox_cli_call")

PROFILE_DESCRIPTIONS: Dict[str, str] = {
    "essential": "Safe onboarding profile: 16 read-only inspection & quote tools + 2 meta-tools (zero billable/mutating catalog tools by default).",
    "core": "Common end-to-end computer-vision workflow: upload/import, classes, labels, review, split, versions, auto-label/seg, active learning, train, eval, predict, export, download.",
    "readonly": "Strictly read-only catalog tools (scope == 'read') plus search and a read-only escape hatch; designed to pair with a read-scoped API key.",
    "medical": "Research Use Only (RUO) volumetric and 2.5D medical imaging workflows (DICOM/NIfTI, series, masks, readers, packs, datasheets, splits, versions, train, eval, export).",
    "full": "All exposed CLI catalog tools plus trainox_tools_search and trainox_cli_call (default for backward compatibility).",
}

# 16 read-only inspection & cost-estimation tools (verified in commands.json with scope == "read").
ESSENTIAL_TOOLS: Tuple[str, ...] = (
    "trainox_whoami",
    "trainox_status",
    "trainox_doctor",
    "trainox_usage",
    "trainox_projects",
    "trainox_project_show",
    "trainox_onboarding_show",
    "trainox_datasets",
    "trainox_images",
    "trainox_images_counts",
    "trainox_health_show",
    "trainox_version_list",
    "trainox_models",
    "trainox_models_capabilities",
    "trainox_models_rights",
    "trainox_estimate",
)

# Common end-to-end vision workflow additions on top of ESSENTIAL_TOOLS (16 + 34 = 50 catalog tools + 2 meta = 52).
CORE_EXTRA_TOOLS: Tuple[str, ...] = (
    "trainox_project_create",
    "trainox_classes",
    "trainox_classes_add",
    "trainox_upload",
    "trainox_images_upload",
    "trainox_import_status",
    "trainox_labels_list",
    "trainox_labels_add_box",
    "trainox_seg_preview",
    "trainox_seg_status",
    "trainox_seg_refine",
    "trainox_seg_assign",
    "trainox_seg_discard",
    "trainox_review_summary",
    "trainox_review_list",
    "trainox_approve",
    "trainox_review_reject",
    "trainox_split_preview",
    "trainox_split_apply",
    "trainox_version_create",
    "trainox_version_show",
    "trainox_autolabel",
    "trainox_autoseg",
    "trainox_active_next",
    "trainox_active_mistakes",
    "trainox_train",
    "trainox_wait",
    "trainox_cancel",
    "trainox_eval",
    "trainox_predict",
    "trainox_results",
    "trainox_models_export",
    "trainox_export",
    "trainox_download",
)

MEDICAL_NOUNS: Set[str] = {
    "medical",
    "series",
    "masks",
    "readers",
    "pack",
    "datasheet",
    "split",
    "version",
}

MEDICAL_EXTRA_TOOLS: Tuple[str, ...] = (
    "trainox_project_create",
    "trainox_project_modality",
    "trainox_status_medical",
    "trainox_labels_list",
    "trainox_seg_preview",
    "trainox_seg_status",
    "trainox_seg_refine",
    "trainox_seg_assign",
    "trainox_seg_discard",
    "trainox_train",
    "trainox_wait",
    "trainox_cancel",
    "trainox_eval",
    "trainox_models_eval",
    "trainox_models_export",
    "trainox_export",
    "trainox_download",
)

# Read-listed CLI commands that also accept mutating arguments/flags or mutating sub-verbs.
# Used for: (1) schema pruning in `readonly` / `essential`, (2) honest `readOnlyHint` annotations in
# `full` / `core` / `medical`, and (3) authoritative pre-subprocess blocking in `server.py`.
MIXED_COMMAND_MUTATIONS: Dict[str, Dict[str, Any]] = {
    "models": {
        "args": frozenset({"activate", "upload"}),
        "flags": frozenset({"--activate", "--upload"}),
        "scope": "write",
    },
    "onboarding show": {
        "args": frozenset({"hide", "show"}),
        "flags": frozenset({"--hide", "--show"}),
        "scope": "write",
    },
    "project runs-on": {
        "args": frozenset({"set"}),
        "flags": frozenset({"--set"}),
        "scope": "write",
    },
    "members sharing": {
        "args": frozenset({"viewer_can_export"}),
        "flags": frozenset({"--viewer-can-export"}),
        "scope": "write",
    },
    "notifications prefs": {
        "args": frozenset({"on", "off"}),
        "flags": frozenset({"--on", "--off"}),
        "scope": "write",
    },
    "project terms": {
        "args": frozenset({"accept"}),
        "flags": frozenset({"--accept"}),
        "scope": "write",
    },
    "runs": {
        "args": frozenset({"delete_input"}),
        "flags": frozenset({"--delete-input"}),
        "scope": "write",
    },
    "medical imports": {
        "args": frozenset({"include_flagged"}),
        "flags": frozenset({"--include-flagged"}),
        "verb_values": frozenset({"release", "cancel"}),
        "read_verbs": ("list", "show", "report"),
        "scope": "write",
    },
}


def is_mixed_read_command(command_name: str) -> bool:
    return str(command_name or "").strip() in MIXED_COMMAND_MUTATIONS


def prune_schema_for_readonly(command_name: str, schema: Mapping[str, Any]) -> Dict[str, Any]:
    """Return a copy of `schema` with mutating flags/verbs removed for `readonly` / `essential` profiles."""
    out = dict(schema or {"type": "object", "properties": {}})
    spec = MIXED_COMMAND_MUTATIONS.get(str(command_name or "").strip())
    if not spec:
        return out
    props = dict(out.get("properties") or {})
    for arg_name in spec.get("args") or ():
        props.pop(arg_name, None)
    if spec.get("read_verbs") and "verb" in props and isinstance(props["verb"], dict):
        verb_prop = dict(props["verb"])
        verb_prop["enum"] = list(spec["read_verbs"])
        props["verb"] = verb_prop
    out["properties"] = props
    if "required" in out and isinstance(out["required"], list):
        out["required"] = [k for k in out["required"] if k in props]
    return out


def effective_scope(command_row: Mapping[str, Any], args_or_argv: Any = None) -> str:
    """Compute the authoritative effective scope for a command + its concrete MCP arguments or CLI argv.

    Never weakens a command's static scope (`write`/`run`/`browser` remain unchanged); elevates a
    mixed-scope `read` command to `write` (or `run`) whenever any mutating argument, flag, or sub-verb
    is present.
    """
    base = str(command_row.get("scope") or "").strip().lower()
    if base != "read":
        return base
    cmd_name = str(command_row.get("name") or "").strip()
    spec = MIXED_COMMAND_MUTATIONS.get(cmd_name)
    if not spec:
        return base

    mut_scope = str(spec.get("scope") or "write")
    mut_args = spec.get("args") or frozenset()
    mut_flags = spec.get("flags") or frozenset()
    mut_verbs = spec.get("verb_values") or frozenset()

    if isinstance(args_or_argv, Mapping):
        for k in mut_args:
            if k in args_or_argv:
                val = args_or_argv[k]
                if val is not None and val is not False and val != "" and val != []:
                    return mut_scope
        if mut_verbs:
            v = str(args_or_argv.get("verb") or "").strip().lower()
            if v in mut_verbs:
                return mut_scope
        return base

    if isinstance(args_or_argv, (list, tuple)):
        tokens = [str(t).strip() for t in args_or_argv if str(t).strip()]
        for tok in tokens:
            if tok in mut_flags or any(tok.startswith(f + "=") for f in mut_flags):
                return mut_scope
        if mut_verbs:
            prefix = cmd_name.split(" ")
            rest = tokens[len(prefix):] if tokens[:len(prefix)] == prefix else tokens
            # Collect flag strings that take a value so `--project release` is never mistaken for positional `release`.
            value_flags: Set[str] = {"-p", "--project", "--key", "--base-url"}
            for a in command_row.get("args") or ():
                if a.get("positional") or a.get("type") == "boolean":
                    continue
                for fl in a.get("flags") or ():
                    value_flags.add(str(fl))
            skip_next = False
            for tok in rest:
                if skip_next:
                    skip_next = False
                    continue
                if tok.startswith("-"):
                    if "=" not in tok and tok in value_flags:
                        skip_next = True
                    continue
                if tok.lower() in mut_verbs:
                    return mut_scope
        return base

    return base


def resolve_toolset(cli_flag: Optional[str] = None, env: Optional[Mapping[str, str]] = None) -> str:
    """Resolve active toolset profile with strict precedence: `--toolset` > `TRAINOX_MCP_TOOLSET` > `full`."""
    source_env = os.environ if env is None else env
    raw = (cli_flag or "").strip() if cli_flag is not None else ""
    if not raw:
        raw = str(source_env.get("TRAINOX_MCP_TOOLSET") or "").strip()
    if not raw:
        return "full"
    val = raw.lower()
    if val not in VALID_TOOLSETS:
        raise ValueError(
            f"Unknown toolset profile {raw!r}. Valid profiles: {', '.join(VALID_TOOLSETS)}."
        )
    return val


def select_catalog_tools(catalog: Any, toolset: str) -> List[str]:
    """Return ordered list of catalog tool names included in `toolset`."""
    profile = resolve_toolset(toolset, {})
    by_tool: Mapping[str, Dict[str, Any]] = catalog.by_tool

    if profile == "full":
        return list(by_tool.keys())

    if profile == "essential":
        # Enforce read-only invariant so essential never exposes mutating or billable catalog tools.
        return [
            name for name in ESSENTIAL_TOOLS
            if name in by_tool and by_tool[name].get("scope") == "read"
        ]

    if profile == "readonly":
        return [name for name, row in by_tool.items() if row.get("scope") == "read"]

    if profile == "core":
        wanted = set(ESSENTIAL_TOOLS) | set(CORE_EXTRA_TOOLS)
        return [name for name in by_tool if name in wanted and by_tool[name].get("scope") != "browser"]

    if profile == "medical":
        wanted = set(ESSENTIAL_TOOLS) | set(MEDICAL_EXTRA_TOOLS)
        return [
            name for name, row in by_tool.items()
            if row.get("scope") != "browser" and (name in wanted or row.get("noun") in MEDICAL_NOUNS)
        ]

    raise ValueError(f"Unknown toolset profile {toolset!r}. Valid profiles: {', '.join(VALID_TOOLSETS)}.")


def meta_tool_specs(toolset: str) -> List[Dict[str, Any]]:
    """Build MCP tool specs for `trainox_tools_search` and `trainox_cli_call`."""
    profile = resolve_toolset(toolset, {})
    readonly_mode = profile == "readonly"
    cli_call_desc = (
        "Controlled escape hatch to run any catalog CLI command by MCP tool name (`tool`) or CLI command "
        "(`command`) with validated JSON `arguments`, without loading all catalog schemas into context. "
        "Use `trainox_tools_search` first to discover exact names and arguments. "
        + (
            "In the 'readonly' profile, only scope='read' commands are permitted locally (non-read commands return "
            "`profile_readonly`). "
            if readonly_mode
            else (
                "In the 'essential' profile, read commands run immediately while write/run commands require "
                "`confirm_mutation: true` (UX guard; the Trainox server always enforces your API key's real scope). "
                if profile == "essential"
                else "The Trainox server always enforces your API key's real read/write/run scope."
            )
        )
    )
    return [
        {
            "name": "trainox_tools_search",
            "title": "Search Trainox tool catalog",
            "description": (
                "Local, zero-network search across all Trainox CLI/MCP tools by query, command domain/noun, "
                "or API-key scope ('read', 'write', 'run'). Returns matching tools, summaries, annotation hints, "
                "argument summaries, and whether each tool is loaded in the current toolset profile."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Optional free-text query matched against tool name, CLI command, summary, and routes.",
                    },
                    "domain": {
                        "type": "string",
                        "description": "Optional command noun/domain filter (e.g. 'models', 'medical', 'series', 'review', 'split').",
                    },
                    "scope": {
                        "type": "string",
                        "enum": ["read", "write", "run", "browser"],
                        "description": "Optional API-key scope filter.",
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 50,
                        "default": 20,
                        "description": "Maximum number of matches to return (1..50, default 20).",
                    },
                },
                "required": [],
                "additionalProperties": False,
            },
            "annotations": {
                "title": "Search Trainox tool catalog",
                "read_only_hint": True,
                "destructive_hint": False,
                "idempotent_hint": True,
                "open_world_hint": False,
            },
            "meta": {
                "command": "tools search",
                "scope": "read",
                "exit_codes": [0, 2],
                "docs": "/guide/mcp/#mcp-profiles",
                "routes": [],
                "meta_tool": True,
            },
        },
        {
            "name": "trainox_cli_call",
            "title": "Invoke any authorized Trainox CLI tool",
            "description": cli_call_desc,
            "input_schema": {
                "type": "object",
                "properties": {
                    "tool": {
                        "type": "string",
                        "description": "Target MCP tool name (e.g. 'trainox_version_show') or CLI command ('version show').",
                    },
                    "command": {
                        "type": "string",
                        "description": "Alias for `tool`: CLI command name (e.g. 'version show') or MCP tool name.",
                    },
                    "arguments": {
                        "type": "object",
                        "description": "Arguments matching the target tool's JSON Schema.",
                        "default": {},
                    },
                    "confirm_mutation": {
                        "type": "boolean",
                        "description": "Required (true) on the 'essential' profile before running any 'write' or 'run' command.",
                        "default": False,
                    },
                },
                "required": [],
                "additionalProperties": False,
            },
            "annotations": {
                "title": "Invoke any authorized Trainox CLI tool",
                "read_only_hint": readonly_mode,
                "destructive_hint": False,
                "idempotent_hint": readonly_mode,
                "open_world_hint": True,
            },
            "meta": {
                "command": "cli call",
                "scope": "read" if readonly_mode else "run",
                "exit_codes": [0, 1, 2, 3, 4, 5, 6, 7],
                "docs": "/guide/mcp/#mcp-profiles",
                "routes": [],
                "meta_tool": True,
            },
        },
    ]


def _args_summary(row: Dict[str, Any], max_items: int = 10) -> List[str]:
    schema = (row.get("mcp") or {}).get("input_schema") or {}
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    items: List[str] = []
    # Required arguments first, then optional in schema order.
    ordered = [k for k in props if k in required] + [k for k in props if k not in required]
    for name in ordered[:max_items]:
        t = (props[name] or {}).get("type") or "string"
        req = " (required)" if name in required else ""
        items.append(f"{name}: {t}{req}")
    if len(ordered) > max_items:
        items.append(f"... (+{len(ordered) - max_items} more)")
    return items


def search_catalog(
    catalog: Any,
    active_tools: Iterable[str],
    toolset: str,
    *,
    query: str = "",
    domain: str = "",
    scope: str = "",
    limit: int = 20,
) -> Dict[str, Any]:
    """Search the local catalog deterministically with zero network calls."""
    active_set = set(active_tools)
    q = (query or "").strip().lower()
    q_tokens = [tok for tok in q.replace("-", " ").replace("_", " ").split() if tok]
    dom = (domain or "").strip().lower()
    scp = (scope or "").strip().lower()
    cap = max(1, min(50, int(limit if limit is not None else 20)))

    scored: List[Tuple[int, str, Dict[str, Any]]] = []
    for tname, row in catalog.by_tool.items():
        noun = str(row.get("noun") or row["name"].split(" ")[0]).lower()
        row_scope = str(row.get("scope") or "").lower()
        if dom and noun != dom and not noun.startswith(dom):
            continue
        if scp and row_scope != scp:
            continue

        cmd = str(row.get("name") or "")
        short_name = tname[len("trainox_"):] if tname.startswith("trainox_") else tname
        summary = " ".join(str(row.get("help") or "").split())
        routes_txt = " ".join(f"{x.get('method', '')} {x.get('path', '')}" for x in (row.get("routes") or []))
        match_name = tname.lower() if q.startswith("trainox_") else short_name.lower()
        hay = f"{match_name} {cmd} {noun} {summary} {routes_txt}".lower()

        rank = 50
        if q:
            if tname.lower() == q or short_name.lower() == q or cmd.lower() == q:
                rank = 0
            elif match_name.startswith(q) or cmd.lower().startswith(q) or noun == q:
                rank = 10
            elif q in match_name or q in cmd.lower():
                rank = 20
            elif q in hay:
                rank = 30
            elif q_tokens and all(tok in hay for tok in q_tokens):
                rank = 40
            else:
                continue

        ann = catalog.annotations_for(row, toolset=toolset)
        scored.append((
            rank,
            tname,
            {
                "tool": tname,
                "command": cmd,
                "domain": noun,
                "scope": row.get("scope") or "",
                "summary": summary,
                "read_only": bool(ann["read_only_hint"]),
                "destructive": bool(ann["destructive_hint"]),
                "idempotent": bool(ann["idempotent_hint"]),
                "args_summary": _args_summary(row),
                "in_current_toolset": tname in active_set,
            },
        ))

    scored.sort(key=lambda item: (item[0], item[1]))
    matches = [item[2] for item in scored[:cap]]
    return {
        "toolset": toolset,
        "total_matches": len(scored),
        "returned": len(matches),
        "matches": matches,
    }
