# Security policy

## Reporting a vulnerability

Email **support@trainox.ai** with the subject line `SECURITY:` and:

- what you found and where (SDK, CLI, MCP server, REST API endpoint, or web app);
- steps to reproduce, and the impact you expect;
- your name or handle if you would like to be credited.

Please **do not** open a public GitHub issue for a vulnerability, and do not include real API keys, personal data or
patient data in a report. We acknowledge reports within a few working days and keep you updated until the issue is
fixed. Please give us a reasonable time to fix an issue before you disclose it. Test only against accounts you own;
no denial-of-service testing, social engineering or access to other users' data.

## Scope

This repository holds the **client side** of Trainox: the Python SDK (`trainox.py`), the CLI (`trainox_cli.py`), the
MCP server (`trainox_mcp/`), examples and documentation. Server-side issues in the hosted service at `trainox.ai`,
`api.trainox.ai` and `app.trainox.ai` are also welcome at the same address.

## API keys (`tx_live_…`)

- Keys are created at https://app.trainox.ai → Settings → API keys. A key is shown **once**; store it in a secret
  manager or an environment variable (`TRAINOX_API_KEY`), never in source code, a shared config file or a commit.
- **Scopes are cumulative and fixed when the key is issued:** `read` looks · `write` changes your data · `run` spends
  credits (training, auto-label, predict, detect). A key's scope cannot be widened later. Make a new key instead.
- **Per-key credit ceilings:** give every key that may spend a credit limit, so a leaked or misbehaving key cannot
  spend the whole balance. `GET /api/v1/api-keys/self/` (or `trainox whoami`) shows the scope, the ceiling and what
  the key has spent.
- Some actions are never available to any key (sign-in, managing API keys, deleting forever); they need the browser.
- The CLI reads the key from `--key`, then `TRAINOX_API_KEY`, then `~/.trainox/config.json` (written by
  `trainox login` with mode `600`). Secrets for data sources are read from the environment, never from argv.
- If a key leaks, revoke it immediately in Settings → API keys and create a new one.

## `trainox-mcp` is local only

`trainox-mcp` is a **local, single-tenant** client tool. It runs the CLI with **your** key for whoever talks to it.

- Use the default **stdio** transport. The AI client starts the server as a child process and nothing listens on the
  network.
- `--transport http` has **no authentication of its own** and binds to the loopback interface (`localhost`) by default. Never bind
  it to all network interfaces or a public interface, never forward or tunnel its port, and never put it behind a public reverse
  proxy. Doing so hands your key's permissions and credits to anyone who can reach it.
- The key is never a tool argument, never on a child process's command line, and never logged.
- Give an agent the smallest scope it needs and a credit ceiling. Destructive tools are annotated
  (`destructive_hint`), and spending tools refuse to run without an explicit confirmation argument.

## Medical imaging

Medical imaging features are **research use only**. DICOM headers are de-identified on the server by whitelist, but you
remain responsible for uploading only data you are permitted to use. See https://trainox.ai/medical/data-processing/.
