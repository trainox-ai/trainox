# MCP configs for AI coding tools

Copy-paste configurations that start the Trainox MCP server (`trainox-mcp`) over **stdio** for:

| Tool | File | Where it goes | Key placeholder |
|---|---|---|---|
| Claude Desktop | [`claude-desktop.json`](claude-desktop.json) | `claude_desktop_config.json` (Settings → Developer → Edit Config) | see note below |
| Claude Code | [`claude-code.json`](claude-code.json) | `.mcp.json` at the root of your project | `${TRAINOX_API_KEY}` |
| Cursor | [`cursor.json`](cursor.json) | `~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project) | `${env:TRAINOX_API_KEY}` |
| Windsurf | [`windsurf.json`](windsurf.json) | `~/.codeium/windsurf/mcp_config.json` | `${env:TRAINOX_API_KEY}` |

None of these files contains a key. Each one reads `TRAINOX_API_KEY` from your environment at start-up, using the
placeholder syntax that client understands.

## 1. Install and sign in

```bash
pipx install git+https://github.com/trainox-ai/trainox.git   # installs trainox, trainox-mcp and the SDK
export TRAINOX_API_KEY=tx_live_...                            # Settings → API keys on https://app.trainox.ai
trainox doctor                                                # checks the key, the server and the versions
```

Prefer not to keep the key in your shell profile? Run `trainox login` once instead. The key is saved to
`~/.trainox/config.json` (mode `600`), and `trainox-mcp` uses it whenever `TRAINOX_API_KEY` is empty.

## 2. Add the server

**Claude Code** — one command, no file needed:

```bash
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- trainox-mcp
```

or commit [`claude-code.json`](claude-code.json) as `.mcp.json`. Claude Code expands `${TRAINOX_API_KEY}` from your
environment, so the file stays secret-free.

**Cursor / Windsurf** — merge the `trainox` entry into the file named in the table. Both expand
`${env:TRAINOX_API_KEY}` from the environment the editor was started in.

**Claude Desktop** — merge the `trainox` entry into `claude_desktop_config.json`. Claude Desktop may not expand
`${...}` placeholders and may not inherit your shell environment. The safest setup is to run `trainox login` once and
**delete the whole `env` block**, so the server uses the saved login. Never paste a real key into a file you share or
commit.

If the client cannot find `trainox-mcp`, use its absolute path (`which trainox-mcp` on macOS/Linux,
`where trainox-mcp` on Windows) as `command`.

## 3. Security rules

- **Local and single-tenant.** `trainox-mcp` acts with **your** key for whoever talks to it. It is a client tool
  for your own machine, not a hosted service.
- **stdio only for agents.** Every config here uses stdio: the client starts the server as a child process and
  nothing listens on the network.
- **Never expose `--transport http` publicly.** The HTTP transport has no authentication of its own. It binds to
  the loopback interface by default. Never pass `--host 0.0.0.0`, never forward or tunnel the port, and never put
  it behind a public reverse proxy.
- **Least privilege.** Give the agent a key with the smallest scope that does the job (`read` to look, `write` to
  change data, `run` to spend credits), plus a per-key **credit ceiling** when it may spend.
- The key is never a tool argument, never on the command line and never logged.

More: https://trainox.ai/guide/mcp/ · [`../SECURITY.md`](../SECURITY.md)
