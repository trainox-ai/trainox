# MCP configs for AI coding hosts

Copy-paste configurations that start the Trainox MCP server (`trainox-mcp`) over **local `stdio` transport** for 7
AI coding hosts:

| Host | File | Where it goes | Key placeholder |
|---|---|---|---|
| Claude Desktop | [`claude-desktop.json`](claude-desktop.json) | `claude_desktop_config.json` (Settings → Developer → Edit Config) | `${TRAINOX_API_KEY}` (see note below) |
| Claude Code | [`claude-code.json`](claude-code.json) | `.mcp.json` at the root of your project | `${TRAINOX_API_KEY}` |
| Cursor | [`cursor.json`](cursor.json) | `~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project) | `${env:TRAINOX_API_KEY}` |
| Windsurf | [`windsurf.json`](windsurf.json) | `~/.codeium/windsurf/mcp_config.json` | `${env:TRAINOX_API_KEY}` |
| VS Code Copilot | [`vscode-copilot.json`](vscode-copilot.json) | `.vscode/mcp.json` (workspace) or User MCP settings | `${input:trainox_api_key}` |
| Cline | [`cline.json`](cline.json) | `cline_mcp_settings.json` (Cline MCP Servers → Configure) | `${TRAINOX_API_KEY}` |
| Gemini CLI | [`gemini-cli.json`](gemini-cli.json) | `~/.gemini/settings.json` or `.gemini/settings.json` | `${TRAINOX_API_KEY}` |

None of these files contains a real key. Each one reads `TRAINOX_API_KEY` from your environment (or prompts securely in
VS Code) at startup.

## 1. Install options

### Option 1 — Zero-install via `uvx` (default in the JSON configs above)

Requires [`uv`](https://docs.astral.sh/uv/) (Python 3.10+):

```bash
export TRAINOX_API_KEY=tx_live_...    # https://app.trainox.ai → Settings → API keys
uvx trainox-mcp --version
```

### Option 2 — Isolated global binary via `pipx`

```bash
pipx install trainox-mcp
export TRAINOX_API_KEY=tx_live_...
trainox doctor                        # checks Python, server, versions, clock, and key
trainox-mcp --version
```

If you install with `pipx`, replace `"command": "uvx", "args": ["trainox-mcp"]` in any config file with:

```json
"command": "trainox-mcp",
"args": []
```

### Option 3 — Git fallback (install directly from GitHub)

```bash
pipx install git+https://github.com/trainox-ai/trainox.git
# or zero-install from GitHub with uvx:
uvx --from git+https://github.com/trainox-ai/trainox.git trainox-mcp --version
```

Prefer not to keep the key in your shell profile? Run `trainox login` once instead. The key is saved to
`~/.trainox/config.json` (mode `0600`), and `trainox-mcp` reads it whenever `TRAINOX_API_KEY` is empty.

## 2. Quick host setup

**Claude Code (1-liner, no JSON file needed):**

```bash
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- uvx trainox-mcp
# or, with pipx:
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- trainox-mcp
```

**VS Code Copilot:** copy [`vscode-copilot.json`](vscode-copilot.json) to `.vscode/mcp.json`. VS Code prompts for your
key using the masked `password: true` input (`${input:trainox_api_key}`) and never writes it to the file.

**Claude Desktop:** merge [`claude-desktop.json`](claude-desktop.json) into `claude_desktop_config.json`. Desktop GUI
apps may not inherit shell environment variables; the safest setup is to run `trainox login` once and remove the `env`
block so the server reads `~/.trainox/config.json`. Never commit a real API key.

If a desktop client cannot find `uvx` or `trainox-mcp` on its PATH, pass the absolute path (`which uvx` / `which trainox-mcp`
on macOS/Linux, `where uvx` / `where trainox-mcp` on Windows) as `"command"`.

## 3. Security rules

- **Local and single-tenant.** `trainox-mcp` acts with **your** key for whoever talks to it. It is a local developer
  tool, not a hosted multi-tenant server.
- **Strictly `stdio` transport for agents.** Every config here starts the server as a local child process; nothing
  listens on a network socket.
- **Never expose `--transport http` publicly.** The optional HTTP transport has no authentication of its own and binds
  to `localhost` by default. Never bind it to all network interfaces, never tunnel the port, and never put it behind a
  public reverse proxy.
- **Least privilege.** Give agents the smallest scope needed (`read`, `write`, or `run`) plus a per-key credit ceiling.
- The key is never a tool argument, never passed on argv, and never logged.

More: https://trainox.ai/guide/mcp/ · [`../SECURITY.md`](../SECURITY.md)
