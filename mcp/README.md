# MCP configs for AI coding hosts

Copy-paste configurations that start the Trainox MCP server (`trainox-mcp`) over **local `stdio` transport** with the
safe `--toolset essential` onboarding profile for 7 AI coding hosts (or generate one with 1 click inside Trainox under
**Settings -> API keys -> Connect AI Agent (MCP)**):

| Host | File | Where it goes | Key placeholder |
|---|---|---|---|
| Claude Desktop | [`claude-desktop.json`](https://github.com/trainox-ai/trainox/blob/main/mcp/claude-desktop.json) | `claude_desktop_config.json` (Settings -> Developer -> Edit Config) | `${TRAINOX_API_KEY}` (see note below) |
| Claude Code | [`claude-code.json`](https://github.com/trainox-ai/trainox/blob/main/mcp/claude-code.json) | `.mcp.json` at the root of your project | `${TRAINOX_API_KEY}` |
| Cursor | [`cursor.json`](https://github.com/trainox-ai/trainox/blob/main/mcp/cursor.json) | `~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project) | `${env:TRAINOX_API_KEY}` |
| Windsurf | [`windsurf.json`](https://github.com/trainox-ai/trainox/blob/main/mcp/windsurf.json) | `~/.codeium/windsurf/mcp_config.json` | `${env:TRAINOX_API_KEY}` |
| VS Code Copilot | [`vscode-copilot.json`](https://github.com/trainox-ai/trainox/blob/main/mcp/vscode-copilot.json) | `.vscode/mcp.json` (workspace) or User MCP settings | `${input:trainox_api_key}` |
| Cline | [`cline.json`](https://github.com/trainox-ai/trainox/blob/main/mcp/cline.json) | `cline_mcp_settings.json` (Cline MCP Servers -> Configure) | `${TRAINOX_API_KEY}` |
| Gemini CLI | [`gemini-cli.json`](https://github.com/trainox-ai/trainox/blob/main/mcp/gemini-cli.json) | `~/.gemini/settings.json` or `.gemini/settings.json` | `${TRAINOX_API_KEY}` |

None of these files contains a real key. Each one reads `TRAINOX_API_KEY` from your environment (or prompts securely in
VS Code) at startup.

## 1. Toolset profiles (`--toolset` / `TRAINOX_MCP_TOOLSET`)

Every config defaults to `--toolset essential` to keep your agent's context window small and avoid accidental mutations:

- **`essential`** — 16 read-only inspection & quote tools + `trainox_tools_search` & `trainox_cli_call` (zero write/run catalog tools by default).
- **`core`** — ~44 common end-to-end vision workflow tools + 2 meta-tools (upload, review, split, versions, auto-label/seg, train, eval, predict, export, download).
- **`readonly`** — strictly `scope == "read"` tools + search & read-only escape hatch; pairs with a `read` API key.
- **`medical`** — Research Use Only (RUO) volumetric and 2.5D DICOM/NIfTI workflows + 2 meta-tools.
- **`full`** — all 247 catalog tools + 2 meta-tools (default when `--toolset` and `TRAINOX_MCP_TOOLSET` are omitted).

Swap `"essential"` in `"args"` for `"core"`, `"readonly"`, `"medical"`, or `"full"` whenever needed, or set
`TRAINOX_MCP_TOOLSET` in `env` (`--toolset` overrides the env var).

## 2. Install options

### Option 1 — Zero-install via `uvx` (default in the JSON configs above)

Requires [`uv`](https://docs.astral.sh/uv/) (Python 3.10+):

```bash
export TRAINOX_API_KEY=tx_live_...    # https://app.trainox.ai/app/settings -> API keys
uvx trainox-mcp --version
```

### Option 2 — Isolated global binary via `pipx`

```bash
pipx install trainox-mcp
export TRAINOX_API_KEY=tx_live_...
trainox doctor                        # checks Python, server, versions, clock, and key
trainox-mcp --version
```

If you install with `pipx`, replace `"command": "uvx", "args": ["trainox-mcp", "--toolset", "essential"]` with:

```json
"command": "trainox-mcp",
"args": ["--toolset", "essential"]
```

### Option 3 — Git fallback (install directly from GitHub)

```bash
pipx install git+https://github.com/trainox-ai/trainox.git
# or zero-install from GitHub with uvx:
uvx --from git+https://github.com/trainox-ai/trainox.git trainox-mcp --version
```

Prefer not to keep the key in your shell profile? Run `trainox login` once instead. The key is saved to
`~/.trainox/config.json` (mode `0600`), and `trainox-mcp` reads it whenever `TRAINOX_API_KEY` is empty.

## 3. Quick host setup

**Claude Code (1-liner, no JSON file needed):**

```bash
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- uvx trainox-mcp --toolset essential
# or, with pipx:
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- trainox-mcp --toolset essential
```

**VS Code Copilot:** copy `vscode-copilot.json` to `.vscode/mcp.json`. VS Code prompts for your key using the masked
`password: true` input (`${input:trainox_api_key}`) and never writes it to the file.

**Claude Desktop:** merge `claude-desktop.json` into `claude_desktop_config.json`. Desktop GUI apps may not inherit
shell environment variables; the safest setup is to run `trainox login` once and remove the `env` block so the server
reads `~/.trainox/config.json`. Never commit a real API key.

## 4. Security rules

- **Local and single-tenant.** `trainox-mcp` acts with **your** key for whoever talks to it. It is a local developer
  tool, not a hosted multi-tenant server.
- **Strictly `stdio` transport for agents.** Every config here starts the server as a local child process; nothing
  listens on a network socket.
- **Never expose `--transport http` publicly.** The optional HTTP transport has no authentication of its own and binds
  to `localhost` by default.
- **Least privilege.** Toolset profiles are UX guards only; the Trainox server always enforces your API key's real
  `read`, `write`, or `run` scope and optional per-key credit ceiling.

More: https://trainox.ai/guide/mcp/ · [`SECURITY.md`](https://github.com/trainox-ai/trainox/blob/main/SECURITY.md)
