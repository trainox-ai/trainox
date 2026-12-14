"""The MCP server (mcp 2.x low-level Server): tools from the catalog, resources, prompts, progress, cancellation,
pagination, structured errors. Nothing here knows an API key."""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import mcp.types as T
from mcp.server.lowlevel import Server

from . import __version__
from .recipes import RECIPES, prompt_messages
from .runner import run_cli
from .table import INSTRUCTIONS, STATIC_RESOURCES, TEMPLATE_RESOURCES, Catalog, error_doc, load_table, parse_cli_output

log = logging.getLogger("trainox_mcp")

@dataclass
class Settings:
    base_url: str = ""                 # "" = the CLI's own default / saved login
    table_path: Optional[str] = None
    page_size: int = 50
    call_timeout: Optional[float] = None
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


def build_server(settings: Optional[Settings] = None) -> Server:
    settings = settings or Settings()
    catalog = Catalog(load_table(settings.table_path))
    specs = catalog.tool_specs()
    by_name = {s["name"]: s for s in specs}

    def _tool(spec: Dict[str, Any]) -> T.Tool:
        return T.Tool(name=spec["name"], title=spec["title"], description=spec["description"], input_schema=spec["input_schema"],
                      annotations=T.ToolAnnotations(**spec["annotations"]), meta=spec["meta"])

    def _result(doc: Dict[str, Any], is_error: bool) -> T.CallToolResult:
        return T.CallToolResult(content=[T.TextContent(type="text", text=json.dumps(doc, ensure_ascii=False, default=str))],
                                structured_content=doc, is_error=is_error)

    async def run_command(ctx, argv: List[str]) -> T.CallToolResult:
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

        res = await run_cli(argv, base_url=settings.base_url, on_progress=on_progress, timeout=settings.call_timeout,
                            env_extra=settings.env_extra)
        doc, is_error = parse_cli_output(res.stdout, res.stderr, res.returncode, catalog.exit_meaning)
        return _result(doc, is_error)

    # ------------------------------------------------------------------ tools
    async def on_list_tools(ctx, params):
        page, nxt = _cursor_slice(specs, getattr(params, "cursor", None) if params else None, settings.page_size)
        return T.ListToolsResult(tools=[_tool(s) for s in page], next_cursor=nxt)

    async def on_call_tool(ctx, params):
        name = params.name
        arguments = dict(params.arguments or {})
        spec = by_name.get(name)
        if spec is None:
            return _result(error_doc("unknown_tool", f"No tool named {name!r}.", "List the tools; names are trainox_<noun>_<verb>.",
                                     "tools/list", 0, 2, catalog.exit_meaning.get("2", "")), True)
        row = catalog.by_tool[name]
        arguments = catalog.coerce(row, arguments)   # a number where the CLI takes a string, and back
        problems = catalog.validate(row, arguments)
        if problems:
            return _result(error_doc("bad_input", "The arguments do not match the tool's schema: " + "; ".join(problems),
                                     "Fix the arguments; the schema is in tools/list.", f"call {name} again with valid arguments",
                                     0, 2, catalog.exit_meaning.get("2", ""), problems=problems), True)
        argv = catalog.argv(row, arguments)
        log.info("call %s → %s", name, " ".join(argv))   # the key is never in argv
        return await run_command(ctx, argv)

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

        if uri == "trainox://commands":
            return text(json.dumps(catalog.table, ensure_ascii=False), "application/json")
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
    return server


async def serve_stdio(settings: Optional[Settings] = None) -> None:
    from mcp.server.stdio import stdio_server

    server = build_server(settings)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def http_app(settings: Optional[Settings] = None, *, path: str = "/mcp", host: str = "127.0.0.1", json_response: bool = False):
    server = build_server(settings)
    return server.streamable_http_app(streamable_http_path=path, host=host, json_response=json_response, stateless_http=False)
