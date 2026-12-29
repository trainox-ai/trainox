# trainox-mcp — the Trainox MCP server

Install the Python SDK, `trainox` CLI, and `trainox-mcp` MCP server from PyPI (Python 3.10+, MIT):

```bash
# Option 1: zero-install MCP server via uvx (recommended safe onboarding profile)
uvx trainox-mcp --toolset essential

# Option 2: isolated global CLI + MCP server via pipx
pipx install trainox-mcp

# Option 3: Python SDK + CLI + MCP in a project virtual environment
pip install trainox-mcp

# Git fallback (direct from https://github.com/trainox-ai/trainox)
pipx install git+https://github.com/trainox-ai/trainox.git
```

Every catalog tool is one CLI command. The server reads `commands.json` (generated from the real CLI parser), exposes
each command as `trainox_<noun>_<verb>` with a JSON Schema and MCP `ToolAnnotations`, and runs it as
`trainox <command> ... --json` in a child process. The one JSON document the CLI prints is the tool's structured
result; a non-zero exit is `is_error` with `{"error": {code, message, hint, next_action, status}}` plus `exit`,
`exit_meaning`, and a `retry` policy.

```bash
trainox-mcp --toolset essential                         # safe read + quote onboarding profile (stdio)
trainox-mcp --toolset core                              # common end-to-end vision workflow (stdio)
trainox-mcp --toolset readonly                          # strictly scope='read' tools (stdio)
trainox-mcp --toolset medical                           # RUO DICOM/NIfTI volumetric & 2.5D workflows (stdio)
trainox-mcp --toolset full                              # all 247 catalog tools + 2 meta-tools (default)
python -m trainox_mcp --transport http --port 8765      # local loopback HTTP only (never expose publicly)
trainox-mcp --version
```

Options: `--toolset PROFILE` (overrides `TRAINOX_MCP_TOOLSET`; invalid profile exits `2`), `--base-url URL` (default
`https://trainox.ai/api/v1` or `TRAINOX_BASE_URL`), `--commands PATH`, `--page-size N` (default `50`),
`--call-timeout SECONDS`, `--log-level`.

## Toolset profiles & escape hatch

- **`essential`:** 16 read-only inspection & quote tools + `trainox_tools_search` + `trainox_cli_call` (zero write/run catalog tools by default).
- **`core`:** ~44 common end-to-end vision tools + 2 meta-tools.
- **`readonly`:** strictly `scope == "read"` catalog tools + `trainox_tools_search` + read-only `trainox_cli_call` (blocks non-read locally with `profile_readonly`).
- **`medical`:** Research Use Only (RUO) volumetric / 2.5D workflows + 2 meta-tools.
- **`full`:** all 247 catalog tools + 2 meta-tools (default for backward compatibility).

`trainox_tools_search` searches the local catalog with zero network access (`query`, `domain`, `scope`, `limit`).
`trainox_cli_call` invokes any authorized catalog command by `tool` (or `command`) + validated JSON `arguments`
without loading all schemas into context (requiring `confirm_mutation: true` for `write`/`run` on `essential`).

Hiding tools via `--toolset` is a context-window and UX guard, **never a security boundary**: the Trainox server always
enforces your API key's real `read`, `write`, or `run` scope.

## The key

Never a tool input, never on a command line, never logged. The CLI child reads `TRAINOX_API_KEY` or the saved login
(`trainox login`), exactly as the CLI does. Give an agent the smallest scope that does the job, and a per-key credit
ceiling when it may spend.

## Local only

`trainox-mcp` is a **local, single-tenant** tool: it acts with the key in its own environment for whoever talks to it.

- Use **stdio** (the default). The agent starts the server as a child process; nothing listens on the network.
- `--transport http` exists for local tooling only. It binds to `localhost` by default and has **no authentication of its
  own**. Never bind it to all network interfaces, never expose the port publicly, and never put it behind a public
  reverse proxy.

## Configuration

Copy-paste configs for Claude Desktop, Claude Code, Cursor, Windsurf, VS Code Copilot, Cline, and Gemini CLI are in
https://github.com/trainox-ai/trainox/tree/main/mcp. Claude Code in one line:

```bash
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- uvx trainox-mcp --toolset essential
```

## What a client sees

- **tools/list** — active profile's tools, paginated (`next_cursor`); each with `inputSchema`, `annotations`
  (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`), and `_meta` (`command`, `scope`, `exit_codes`,
  `docs`, `routes`).
- **tools/call** — structured JSON results, live job progress (`notifications/progress`), cancellation
  (`notifications/cancelled` terminates the CLI child; cancel server-side jobs with `trainox_cancel`).
- **errors** — `isError: true` with `{error: {code, message, hint, next_action, status}, exit, exit_meaning, retry}`.
  Exit codes: `0` ok · `1` refused · `2` bad usage / partial · `3` job failed · `4` cancelled · `5` quota or limit ·
  `6` permission or terms · `7` unreachable.
- **offline resources (zero network, zero key)** — `trainox://quickstart`, `trainox://models-and-licenses`,
  `trainox://errors`, `trainox://commands`.
- **live resources & templates** — `trainox://guide/cli|errors|quickstart`, `trainox://whoami`,
  `trainox://projects/{id}`, `trainox://jobs/{id}`, `trainox://projects/{id}/health`.
- **prompts** — tested recipes published at https://trainox.ai/guide/recipes/.

Full guide: https://trainox.ai/guide/mcp/
