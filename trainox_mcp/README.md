# trainox-mcp — the Trainox MCP server

Install the Python SDK, `trainox` CLI, and `trainox-mcp` MCP server from the public GitHub repository
(https://github.com/trainox-ai/trainox, Python 3.10+; includes copy-paste editor configs and examples):

```bash
pipx install git+https://github.com/trainox-ai/trainox.git
# or: pip install git+https://github.com/trainox-ai/trainox.git
```

Every tool is one CLI command. The server reads `commands.json` (the command table generated from the real
parser), exposes each command as `trainox_<noun>_<verb>` with the command's own
arguments as a JSON Schema, and runs it as `trainox <command> … --json` in a child process. The one JSON
document the CLI prints is the tool's structured result; a non-zero exit is `is_error` with the CLI's
`{"error": {code, message, hint, next_action, status}}` body plus `exit`, `exit_meaning` and a `retry` policy.
Same names, same arguments, same error catalog, same exit codes as the CLI and the API.

```bash
trainox-mcp                                             # stdio (desktop and IDE agents)
python -m trainox_mcp --transport http --port 8765      # local loopback HTTP only (never expose publicly)
trainox-mcp --version
```

Options: `--base-url URL` (the API the CLI child talks to; default `https://trainox.ai/api/v1` or
`TRAINOX_BASE_URL`), `--commands PATH` (another table), `--page-size N` (tools/list pagination, default 50),
`--call-timeout SECONDS`, `--log-level`.

## The key

Never a tool input, never on a command line, never logged. The CLI child reads `TRAINOX_API_KEY` or the saved login
(`trainox login`), exactly as the CLI does. Scopes are the key's: a `read` key cannot start a job, and
the refusal says so (`needs_bigger_scope`, exit 6). Give an agent the smallest scope that does the job, and a per-key
credit ceiling when it may spend.

## Local only

`trainox-mcp` is a **local, single-tenant** tool: it acts with the key in its own environment for whoever talks to it.

- Use **stdio** (the default). The agent starts the server as a child process; nothing listens on the network.
- `--transport http` exists for local tooling only. It binds to the loopback interface (`localhost`) by default and has
  **no authentication of its own**. Never bind it to all network interfaces, never expose the port publicly, and never
  put it behind a public reverse proxy — anyone who reaches it can spend the credits of the key it runs with.

## Configuration

Copy-paste configs for Claude Desktop, Claude Code, Cursor, Windsurf, VS Code Copilot, Cline, and Gemini CLI are in
[`../mcp/`](../mcp/). Claude Code in one line:

```bash
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- trainox-mcp
```

## What a client sees

- **tools/list** — every exposed CLI command, paginated (`next_cursor`); each with `input_schema`, `annotations`
  (`read_only_hint` = the command's scope is read, `destructive_hint` for delete / purge / reject-all / archive / cancel,
  `idempotent_hint` when the command takes `idempotency_key`), and `_meta` {command, scope, exit_codes, docs, routes}.
- **tools/call** — the CLI's JSON document as `structured_content` (and as text). Progress: a command that follows a
  job (`trainox_wait`, anything with `wait: true`) sends one `notifications/progress` per step (`[2/5] Epoch 3 of 5`)
  and per 10 %. Cancellation: `notifications/cancelled` terminates the CLI child; the job on the server keeps running
  (cancel it with `trainox_cancel`).
- **errors** — `is_error: true` with `{error: {code, message, hint, next_action, status}, exit, exit_meaning, retry:
  {retry, after_seconds?, why}}`; a 429 carries `retry.after_seconds` from `Retry-After`; a failed / cancelled job also
  carries `job` (the finished job with its steps). Invalid arguments never reach the CLI: `bad_input` (exit 2) with the
  schema problems. Exit codes: 0 ok · 1 refused · 2 bad usage / partial · 3 job failed · 4 cancelled · 5 quota or limit ·
  6 permission or terms · 7 server unreachable.
- **resources** — `trainox://commands` (the table), `trainox://guide/cli|errors|quickstart` (Markdown from the server),
  `trainox://whoami`; templates `trainox://projects/{id}`, `trainox://jobs/{id}`, `trainox://projects/{id}/health`.
- **prompts** — tested recipes (`first_model`, `auto_label_and_review`, `describe_and_find`, `predict_and_fetch`,
  `diagnose`, …); each a numbered tool sequence with the arguments filled in. The same recipes are published at
  https://trainox.ai/guide/recipes/.

Full guide: https://trainox.ai/guide/mcp/
