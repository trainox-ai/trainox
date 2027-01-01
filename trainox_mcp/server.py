"""The MCP server (mcp 2.x low-level Server): tools from the catalog, resources, prompts, progress, cancellation,
pagination, structured errors. Nothing here knows an API key."""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import anyio
import mcp.types as T
from mcp.server.lowlevel import Server

from . import __version__
from .profiles import META_TOOLS, effective_scope, meta_tool_specs, resolve_toolset, search_catalog, select_catalog_tools
from .recipes import RECIPES, prompt_messages
from .runner import run_cli
from .table import (
    INSTRUCTIONS,
    STATIC_RESOURCES,
    TEMPLATE_RESOURCES,
    Catalog,
    error_doc,
    load_table,
    offline_resource_text,
    parse_cli_output,
    tool_name,
)

log = logging.getLogger("trainox_mcp")

@dataclass
class Settings:
    base_url: str = ""                 # "" = the CLI's own default / saved login
    table_path: Optional[str] = None
    page_size: int = 50
    call_timeout: Optional[float] = None
    toolset: Optional[str] = None      # None = resolve TRAINOX_MCP_TOOLSET or "full"
    env_extra: Dict[str, str] = field(default_factory=dict)


def _guide_base(base_url: str) -> str:
    b = base_url or os.environ.get("TRAINOX_BASE_URL", "").strip() or "https://trainox.ai/api/v1"
    return b.replace("/api/v1", "").rstrip("/")


def _cursor_slice(items: List[Any], cursor: Optional[str], size: int):
    try:
        start = int(cursor) if cursor else 0
    except ValueError:
        start = 0
    start = max(0, start)
    page = items[start:start + size]
    nxt = str(start + size) if start + size < len(items) else None
    return page, nxt


def _validate_schema(schema: Dict[str, Any], arguments: Dict[str, Any]) -> List[str]:
    try:
        import jsonschema
    except ImportError:
        props = set((schema.get("properties") or {}).keys())
        errs = [f"'{k}' is a required property" for k in schema.get("required") or [] if k not in arguments]
        errs += [f"unknown argument '{k}'" for k in arguments if k not in props]
        return errs
    v = jsonschema.Draft202012Validator(schema)
    return [
        f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}"
        for e in sorted(v.iter_errors(arguments), key=lambda e: list(e.path))
    ]


def build_server(settings: Optional[Settings] = None) -> Server:
    settings = settings or Settings()
    env_for_toolset = dict(os.environ)
    env_for_toolset.update(settings.env_extra or {})
    active_toolset = resolve_toolset(settings.toolset, env_for_toolset)
    catalog = Catalog(load_table(settings.table_path))
    selected_names = select_catalog_tools(catalog, active_toolset)
    selected_set = set(selected_names)
    meta_specs = meta_tool_specs(active_toolset)
    meta_by_name = {s["name"]: s for s in meta_specs}
    specs = catalog.tool_specs(selected_names, toolset=active_toolset) + meta_specs
    by_name = {s["name"]: s for s in specs}

    def _tool(spec: Dict[str, Any]) -> T.Tool:
        return T.Tool(name=spec["name"], title=spec["title"], description=spec["description"], input_schema=spec["input_schema"],
                      annotations=T.ToolAnnotations(**spec["annotations"]), meta=spec["meta"])

    def _result(doc: Dict[str, Any], is_error: bool) -> T.CallToolResult:
        return T.CallToolResult(content=[T.TextContent(type="text", text=json.dumps(doc, ensure_ascii=False, default=str))],
                                structured_content=doc, is_error=is_error)

    async def run_command(ctx, argv: List[str], *, command_name: str = "") -> T.CallToolResult:
        token = None
        meta = getattr(ctx, "meta", None)
        if isinstance(meta, dict):
            token = meta.get("progress_token", meta.get("progressToken"))
        elif meta is not None:
            token = getattr(meta, "progress_token", None) or getattr(meta, "progressToken", None)
        session = getattr(ctx, "session", None)

        async def on_progress(progress: float, total: Optional[float], message: str) -> None:
            if token is None or session is None:
                return
            try:
                await session.send_progress_notification(token, progress, total, message, related_request_id=str(ctx.request_id))
            except Exception as exc:  # noqa: BLE001 — progress is best effort
                log.debug("progress not sent: %s", exc)

        try:
            res = await run_cli(argv, base_url=settings.base_url, on_progress=on_progress, timeout=settings.call_timeout,
                                env_extra=settings.env_extra)
        except anyio.get_cancelled_exc_class():
            raise
        except Exception as exc:  # noqa: BLE001 — never escape as JSON-RPC -32603
            log.exception("run_cli failed for %s: %s", command_name or argv[:2], exc)
            return _result(
                error_doc(
                    "mcp_internal_error",
                    f"Command execution failed: {type(exc).__name__}: {exc}",
                    "Check job status (if an async job was started) or retry the call.",
                    "trainox_status",
                    0,
                    1,
                    catalog.exit_meaning.get("1", ""),
                ),
                True,
            )
        doc, is_error = parse_cli_output(
            res.stdout,
            res.stderr,
            res.returncode,
            catalog.exit_meaning,
            command_name=command_name,
        )
        return _result(doc, is_error)

    # ------------------------------------------------------------------ tools
    async def on_list_tools(ctx, params):
        page, nxt = _cursor_slice(specs, getattr(params, "cursor", None) if params else None, settings.page_size)
        return T.ListToolsResult(tools=[_tool(s) for s in page], next_cursor=nxt)

    async def on_call_tool(ctx, params):
        try:
            return await _dispatch_call_tool(ctx, params)
        except anyio.get_cancelled_exc_class():
            raise
        except Exception as exc:  # noqa: BLE001 — G2.10 P2-06: never leak JSON-RPC -32603
            tool_label = getattr(params, "name", "unknown")
            log.exception("Unhandled MCP tool error in %s: %s", tool_label, exc)
            return _result(
                error_doc(
                    "mcp_internal_error",
                    f"Tool {tool_label!r} encountered an internal error: {type(exc).__name__}: {exc}",
                    "If this was an export or training call, inspect existing jobs before retrying.",
                    "trainox_status",
                    0,
                    1,
                    catalog.exit_meaning.get("1", ""),
                ),
                True,
            )

    async def _dispatch_call_tool(ctx, params):
        name = params.name
        arguments = dict(params.arguments or {})

        if name == "trainox_tools_search":
            schema = meta_by_name[name]["input_schema"]
            if isinstance(arguments.get("limit"), str):
                try:
                    arguments["limit"] = int(arguments["limit"])
                except ValueError:
                    pass
            problems = _validate_schema(schema, arguments)
            if problems:
                return _result(
                    error_doc(
                        "bad_input",
                        "Invalid arguments for trainox_tools_search: " + "; ".join(problems),
                        "Pass optional query (string), domain (string), scope (read|write|run|browser), and limit (1..50).",
                        "call trainox_tools_search again with valid arguments",
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                        problems=problems,
                    ),
                    True,
                )
            doc = search_catalog(
                catalog,
                selected_set,
                active_toolset,
                query=str(arguments.get("query") or ""),
                domain=str(arguments.get("domain") or ""),
                scope=str(arguments.get("scope") or ""),
                limit=int(arguments.get("limit", 20)),
            )
            return _result(doc, False)

        if name == "trainox_cli_call":
            schema = meta_by_name[name]["input_schema"]
            problems = _validate_schema(schema, arguments)
            if problems:
                return _result(
                    error_doc(
                        "bad_input",
                        "Invalid arguments for trainox_cli_call: " + "; ".join(problems),
                        "Pass `tool` (or `command`) and optional `arguments` object.",
                        "call trainox_cli_call again with valid arguments",
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                        problems=problems,
                    ),
                    True,
                )
            raw_tool = str(arguments.get("tool") or "").strip()
            raw_cmd = str(arguments.get("command") or "").strip()
            if raw_tool and raw_cmd:
                t1 = raw_tool if raw_tool in catalog.by_tool else tool_name(raw_tool)
                t2 = raw_cmd if raw_cmd in catalog.by_tool else tool_name(raw_cmd)
                if t1 != t2:
                    return _result(
                        error_doc(
                            "bad_input",
                            f"Conflicting `tool` ({raw_tool!r}) and `command` ({raw_cmd!r}); pass only one.",
                            "Pass either `tool` or `command`, not two different targets.",
                            "call trainox_tools_search",
                            0,
                            2,
                            catalog.exit_meaning.get("2", ""),
                        ),
                        True,
                    )
            raw_target = raw_tool or raw_cmd
            if not raw_target:
                return _result(
                    error_doc(
                        "bad_input",
                        "trainox_cli_call requires `tool` or `command`.",
                        "Use trainox_tools_search to find the exact tool name or CLI command.",
                        "call trainox_tools_search",
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                    ),
                    True,
                )
            if any(part.startswith("-") for part in raw_target.split()):
                return _result(
                    error_doc(
                        "bad_input",
                        f"Inline flags are not allowed inside `tool`/`command` ({raw_target!r}).",
                        "Pass the plain tool name or command in `tool`/`command` and put options inside `arguments`.",
                        "call trainox_tools_search",
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                    ),
                    True,
                )
            if raw_target in META_TOOLS or tool_name(raw_target) in META_TOOLS:
                return _result(
                    error_doc(
                        "bad_input",
                        f"{raw_target!r} is a meta-tool and cannot be invoked recursively via trainox_cli_call.",
                        "Call trainox_tools_search directly, or name a CLI catalog tool.",
                        "call trainox_tools_search",
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                    ),
                    True,
                )
            target_tool = raw_target if raw_target in catalog.by_tool else tool_name(raw_target)
            row = catalog.by_tool.get(target_tool)
            if row is None:
                return _result(
                    error_doc(
                        "unknown_tool",
                        f"No catalog tool named {raw_target!r}.",
                        "Use trainox_tools_search to discover valid tool names and CLI commands.",
                        "trainox_tools_search",
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                    ),
                    True,
                )
            target_args = dict(arguments.get("arguments") or {})
            eff_scope = effective_scope(row, target_args)
            if active_toolset == "readonly" and eff_scope != "read":
                return _result(
                    error_doc(
                        "profile_readonly",
                        f"Toolset 'readonly' blocks {target_tool} (effective scope={eff_scope!r}).",
                        "Switch to --toolset core (or full) and use an API key whose server-side scope allows this action.",
                        'trainox_tools_search {"scope": "read"}',
                        0,
                        6,
                        catalog.exit_meaning.get("6", ""),
                    ),
                    True,
                )
            if active_toolset == "essential" and eff_scope != "read" and not bool(arguments.get("confirm_mutation")):
                return _result(
                    error_doc(
                        "confirmation_required",
                        f"Toolset 'essential' requires confirm_mutation=true before running {target_tool} (effective scope={eff_scope!r}).",
                        f"Confirm this {eff_scope} action with the user, then re-call trainox_cli_call with confirm_mutation=true. "
                        "Note: the Trainox server always enforces your API key's real permissions.",
                        f'trainox_cli_call {{"tool": "{target_tool}", "arguments": {{...}}, "confirm_mutation": true}}',
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                        required_scope=eff_scope,
                    ),
                    True,
                )
            target_args = catalog.coerce(row, target_args)
            t_problems = catalog.validate(row, target_args)
            if t_problems:
                return _result(
                    error_doc(
                        "bad_input",
                        f"The arguments for {target_tool} do not match its schema: " + "; ".join(t_problems),
                        "Inspect the tool schema via trainox_tools_search or trainox://commands.",
                        f"call trainox_cli_call for {target_tool} with valid arguments",
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                        problems=t_problems,
                    ),
                    True,
                )
            argv = catalog.argv(row, target_args)
            argv_scope = effective_scope(row, argv)
            if active_toolset == "readonly" and argv_scope != "read":
                return _result(
                    error_doc(
                        "profile_readonly",
                        f"Toolset 'readonly' blocks {target_tool} (effective scope={argv_scope!r}).",
                        "Switch to --toolset core (or full) and use an API key whose server-side scope allows this action.",
                        'trainox_tools_search {"scope": "read"}',
                        0,
                        6,
                        catalog.exit_meaning.get("6", ""),
                    ),
                    True,
                )
            if active_toolset == "essential" and argv_scope != "read" and not bool(arguments.get("confirm_mutation")):
                return _result(
                    error_doc(
                        "confirmation_required",
                        f"Toolset 'essential' requires confirm_mutation=true before running {target_tool} (effective scope={argv_scope!r}).",
                        f"Confirm this {argv_scope} action with the user, then re-call trainox_cli_call with confirm_mutation=true.",
                        f'trainox_cli_call {{"tool": "{target_tool}", "arguments": {{...}}, "confirm_mutation": true}}',
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                        required_scope=argv_scope,
                    ),
                    True,
                )
            log.info("cli_call %s -> %s", target_tool, " ".join(argv))   # the key is never in argv
            return await run_command(ctx, argv, command_name=row["name"])

        spec = by_name.get(name)
        if spec is None:
            known_row = catalog.by_tool.get(name)
            if known_row is not None:
                eff_scope = effective_scope(known_row, arguments)
                if active_toolset == "readonly" and eff_scope != "read":
                    return _result(
                        error_doc(
                            "profile_readonly",
                            f"Toolset 'readonly' blocks {name} (effective scope={eff_scope!r}).",
                            "Switch to --toolset core (or full) and use an API key whose scope permits this action.",
                            'trainox_tools_search {"scope": "read"}',
                            0,
                            6,
                            catalog.exit_meaning.get("6", ""),
                        ),
                        True,
                    )
                return _result(
                    error_doc(
                        "tool_not_in_toolset",
                        f"Tool {name!r} is not loaded in toolset {active_toolset!r}.",
                        "Invoke it via trainox_cli_call (passing confirm_mutation=true for write/run on essential) "
                        "or start trainox-mcp with --toolset full.",
                        f'trainox_cli_call {{"tool": "{name}", "arguments": {{...}}}}',
                        0,
                        2,
                        catalog.exit_meaning.get("2", ""),
                    ),
                    True,
                )
            return _result(error_doc("unknown_tool", f"No tool named {name!r}.", "List the tools or call trainox_tools_search; names are trainox_<noun>_<verb>.",
                                     "tools/list", 0, 2, catalog.exit_meaning.get("2", "")), True)
        row = catalog.by_tool[name]
        eff_scope = effective_scope(row, arguments)
        if active_toolset == "readonly" and eff_scope != "read":
            return _result(
                error_doc(
                    "profile_readonly",
                    f"Toolset 'readonly' blocks mutating parameters on {name} (effective scope={eff_scope!r}).",
                    "Use read-only parameters only, or switch to --toolset core / full.",
                    'trainox_tools_search {"scope": "read"}',
                    0,
                    6,
                    catalog.exit_meaning.get("6", ""),
                ),
                True,
            )
        if active_toolset == "essential" and eff_scope != "read":
            return _result(
                error_doc(
                    "confirmation_required",
                    f"Toolset 'essential' blocks mutating parameters on {name} (effective scope={eff_scope!r}).",
                    f"Confirm this {eff_scope} action and call trainox_cli_call with confirm_mutation=true.",
                    f'trainox_cli_call {{"tool": "{name}", "arguments": {{...}}, "confirm_mutation": true}}',
                    0,
                    2,
                    catalog.exit_meaning.get("2", ""),
                    required_scope=eff_scope,
                ),
                True,
            )
        arguments = catalog.coerce(row, arguments)   # a number where the CLI takes a string, and back
        problems = _validate_schema(spec["input_schema"], arguments)
        if problems:
            return _result(error_doc("bad_input", "The arguments do not match the tool's schema: " + "; ".join(problems),
                                     "Fix the arguments; the schema is in tools/list.", f"call {name} again with valid arguments",
                                     0, 2, catalog.exit_meaning.get("2", ""), problems=problems), True)
        argv = catalog.argv(row, arguments)
        argv_scope = effective_scope(row, argv)
        if active_toolset == "readonly" and argv_scope != "read":
            return _result(
                error_doc(
                    "profile_readonly",
                    f"Toolset 'readonly' blocks {name} (effective scope={argv_scope!r}).",
                    "Use read-only parameters only, or switch to --toolset core / full.",
                    'trainox_tools_search {"scope": "read"}',
                    0,
                    6,
                    catalog.exit_meaning.get("6", ""),
                ),
                True,
            )
        if active_toolset == "essential" and argv_scope != "read":
            return _result(
                error_doc(
                    "confirmation_required",
                    f"Toolset 'essential' blocks mutating call on {name} (effective scope={argv_scope!r}).",
                    f"Confirm this {eff_scope} action and call trainox_cli_call with confirm_mutation=true.",
                    f'trainox_cli_call {{"tool": "{name}", "arguments": {{...}}, "confirm_mutation": true}}',
                    0,
                    2,
                    catalog.exit_meaning.get("2", ""),
                    required_scope=argv_scope,
                ),
                True,
            )
        log.info("call %s → %s", name, " ".join(argv))   # the key is never in argv
        return await run_command(ctx, argv, command_name=row["name"])

    # ------------------------------------------------------------------ resources
    async def on_list_resources(ctx, params):
        items = [T.Resource(uri=u, name=n, description=d, mime_type=m) for u, n, d, m in STATIC_RESOURCES]
        page, nxt = _cursor_slice(items, getattr(params, "cursor", None) if params else None, settings.page_size)
        return T.ListResourcesResult(resources=page, next_cursor=nxt)

    async def on_list_resource_templates(ctx, params):
        items = [T.ResourceTemplate(uri_template=u, name=n, description=d, mime_type=m) for u, n, d, m in TEMPLATE_RESOURCES]
        return T.ListResourceTemplatesResult(resource_templates=items)

    async def on_read_resource(ctx, params):
        uri = str(params.uri)

        def text(t: str, mime: str) -> T.ReadResourceResult:
            return T.ReadResourceResult(contents=[T.TextResourceContents(uri=uri, mime_type=mime, text=t)])

        offline = offline_resource_text(uri, catalog)
        if offline is not None:
            body_text, mime = offline
            return text(body_text, mime)
        if uri.startswith("trainox://guide/"):
            slug = uri[len("trainox://guide/"):].strip("/")
            url = f"{_guide_base(settings.base_url)}/guide/{slug}.md"
            try:
                with urllib.request.urlopen(url, timeout=8) as r:   # noqa: S310 — the server's own docs
                    return text(r.read().decode("utf-8", "replace"), "text/markdown")
            except Exception as exc:  # noqa: BLE001
                return text(json.dumps(error_doc("unreachable", f"Could not read {url}: {exc}", "Retry later; the page is also in AGENT.md.", "", 0, 7)), "application/json")
        argv: Optional[List[str]] = None
        if uri == "trainox://whoami":
            argv = ["whoami", "--json"]
        else:
            import re
            m = re.fullmatch(r"trainox://projects/(\d+)/health", uri)
            if m:
                argv = ["health", "show", "-p", m.group(1), "--json"]
            m = m or re.fullmatch(r"trainox://projects/(\d+)", uri)
            if argv is None and m:
                argv = ["project", "show", "-p", m.group(1), "--json"]
            m = re.fullmatch(r"trainox://jobs/(\d+)", uri)
            if argv is None and m:
                argv = ["status", "--job", m.group(1), "--json"]
        if argv is None:
            return text(json.dumps(error_doc("unknown_resource", f"No resource at {uri}.", "resources/list and resources/templates/list name them.", "", 0, 2)), "application/json")
        res = await run_cli(argv, base_url=settings.base_url, timeout=settings.call_timeout, env_extra=settings.env_extra)
        doc, _ = parse_cli_output(res.stdout, res.stderr, res.returncode, catalog.exit_meaning)
        return text(json.dumps(doc, ensure_ascii=False, default=str), "application/json")

    # ------------------------------------------------------------------ prompts
    async def on_list_prompts(ctx, params):
        items = [T.Prompt(name=r["name"], title=r["title"], description=r["description"],
                          arguments=[T.PromptArgument(name=a["name"], description=a.get("description", ""), required=bool(a.get("required")))
                                     for a in r["arguments"]]) for r in RECIPES]
        return T.ListPromptsResult(prompts=items)

    async def on_get_prompt(ctx, params):
        recipe = next((r for r in RECIPES if r["name"] == params.name), None)
        if recipe is None:
            raise ValueError(f"No prompt named {params.name!r}; prompts/list names them.")
        msgs = prompt_messages(recipe, dict(params.arguments or {}))
        return T.GetPromptResult(description=recipe["description"],
                                 messages=[T.PromptMessage(role=m["role"], content=T.TextContent(type="text", text=m["text"])) for m in msgs])

    server = Server("trainox", version=__version__, title="Trainox", instructions=INSTRUCTIONS,
                    website_url="https://trainox.ai/guide/cli/",
                    on_list_tools=on_list_tools, on_call_tool=on_call_tool,
                    on_list_resources=on_list_resources, on_list_resource_templates=on_list_resource_templates,
                    on_read_resource=on_read_resource, on_list_prompts=on_list_prompts, on_get_prompt=on_get_prompt)
    server.trainox_catalog = catalog   # for tests and the conformance suite
    server.trainox_toolset = active_toolset
    return server


async def serve_stdio(settings: Optional[Settings] = None) -> None:
    from mcp.server.stdio import stdio_server

    server = build_server(settings)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def http_app(settings: Optional[Settings] = None, *, path: str = "/mcp", host: str = "localhost", json_response: bool = False):
    server = build_server(settings)
    return server.streamable_http_app(streamable_http_path=path, host=host, json_response=json_response, stateless_http=False)
