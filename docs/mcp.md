# MCP server

Every command on the command line is a tool, generated from the same table.

The MCP server gives an agent the same 253 commands as the command line, as tools — plus two ergonomics meta-tools (`trainox_tools_search` and `trainox_cli_call`) and five `--toolset` profiles so agents do not bloat their context window. It is generated from the one command table, so a tool's name, its arguments, its errors and its exit codes are the command's: nothing is written twice and nothing can drift. A tool call runs the command in a child process and gives the agent back the one JSON document that command prints.

## Install it

One PyPI package (`trainox-mcp`, Python 3.10+, MIT) carries all three doors — the Python SDK (`trainox`), the `trainox` CLI, and the `trainox-mcp` MCP server. Run zero-install with `uvx`, install globally with `pipx`, or install into a project venv with `pip` (the GitHub repository at https://github.com/trainox-ai/trainox also works as a Git fallback and carries copy-paste editor configs and examples):

```
# Option 1: zero-install MCP server via uvx (recommended safe onboarding profile)
uvx trainox-mcp --toolset essential

# Option 2: isolated global CLI + MCP server via pipx
pipx install trainox-mcp
trainox login              # or: export TRAINOX_API_KEY=tx_live_…
trainox doctor             # python, config, server, version, clock, key
trainox-mcp --version

# Option 3: Python SDK + CLI + MCP in a virtual environment
pip install trainox-mcp

# Git fallback (direct from GitHub)
pipx install git+https://github.com/trainox-ai/trainox.git
```

From the source files instead (or standalone via `curl -O https://trainox.ai/cli/trainox.py` and `curl -O https://trainox.ai/cli/trainox_cli.py` with the `trainox_mcp` folder beside them): `python -m trainox_mcp` works from that folder with nothing installed. `trainox <command>` and `python trainox_cli.py <command>` are the same program, so every example on https://trainox.ai/guide/cli/ works either way.

## Toolset profiles, meta-tools and annotations

Choose how many tools to load into the agent's context with `--toolset <profile>` or the `TRAINOX_MCP_TOOLSET` environment variable (`--toolset` overrides the env var; unknown profiles exit 2). Hiding tools via `--toolset` is a context-window and UX guard, never a security boundary: the Trainox server always enforces your API key's real `read`, `write`, or `run` scope.

| profile | what it exposes | when to use |
|---|---|---|
| essential | 16 read-only inspection & quote tools + `trainox_tools_search` & `trainox_cli_call` (zero write/run catalog tools by default) | Safe onboarding and low-context daily inspection (recommended default for new agents) |
| core | ~44 end-to-end vision workflow tools (upload, labels, review, split, versions, auto-label/seg, active learning, train, eval, predict, export, download) + 2 meta-tools | Standard detection, segmentation, and classification projects |
| readonly | All read-only catalog tools (`scope == read`) + `trainox_tools_search` & read-only `trainox_cli_call` | Pairs with a `read`-scoped API key for auditing and reporting |
| medical | Essential tools + RUO volumetric/2.5D tools (`medical`, `series`, `masks`, `readers`, `pack`, `datasheet`, `split`, `version`, `train`, `eval`, `export`) | Research Use Only (RUO) DICOM / NIfTI medical imaging workflows |
| full | All 253 catalog tools + `trainox_tools_search` & `trainox_cli_call` (default when omitted) | Backward-compatible full catalog |

- `trainox_tools_search`: local, zero-network search over the entire catalog by `query`, `domain`, or `scope` (`limit` 1..50). Annotated `readOnlyHint: true`, `openWorldHint: false`.
- `trainox_cli_call`: controlled escape hatch to invoke any catalog command by `tool` (or `command`) + validated JSON `arguments` without loading all schemas. Under `readonly`, non-read calls fail locally with `profile_readonly`; under `essential`, `write`/`run` calls require `confirm_mutation: true` (`confirmation_required`).
- `ToolAnnotations`: every tool emits deterministic MCP annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) derived from the command table so hosts like Claude Code and Cursor can auto-approve safe read calls.

## Point your agent at it

Two transports: stdio (the default, for an agent on the same machine) and streamable HTTP (`--transport http --host localhost --port 8765`, served at /mcp). The HTTP server has no authentication of its own — it acts with the key in its environment for whoever reaches the port, so put your own front door in front of it.

```
# Claude Code (zero-install via uvx, safe essential profile)
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- uvx trainox-mcp --toolset essential

# any client that takes a JSON configuration (or copy from Settings -> API keys -> Connect AI Agent)
{
  "mcpServers": {
    "trainox": {
      "command": "uvx",
      "args": ["trainox-mcp", "--toolset", "essential"],
      "env": { "TRAINOX_API_KEY": "${TRAINOX_API_KEY}" }
    }
  }
}
```

The key is never a tool input, never a command-line argument and never logged. The server reads TRAINOX_API_KEY from its environment, or the login saved by `trainox login`, exactly as the command line does — so a configuration file you share can name the variable instead of holding the key. What the key may do is its scope (read, write, run): a read key cannot start a job, and the refusal says so. Keys are made in the app under Settings, API keys.

## The tools

One tool per command, named trainox_<noun>_<verb>: `images filter-show` is `trainox_images_filter_show`. Signing in and out are not tools — the key is the agent's own business. Each tool carries the command's arguments as a JSON Schema, the API-key scope it needs, its documentation anchor, and hints: read-only, destructive (abort-upload, archive, cancel, cancel-try, clear, delete, discard, leave, purge, reject, reject-all, reject-pending, remove, restore-all-images, restore-all-projects, revoke, untrack), and idempotent when the command takes an idempotency_key. The list is paginated — ask for every page.

| tool | command | scope | what it does |
|---|---|---|---|
| trainox_whoami | whoami | read | who the key belongs to |
| trainox_doctor | doctor | read | check python, config, server, version, clock and key; exit 0 when all is well |
| trainox_projects | projects | read | list your projects |
| trainox_project_create | project create | write | make a new project |
| trainox_images_upload | images upload | write | upload single pictures into a dataset (a whole folder: `upload`) |
| trainox_classes_add | classes add | write | add a class |
| trainox_labels_add_box | labels add-box | write | a bounding box by coordinates |
| trainox_health_show | health show | read | the latest report (never computes) |
| trainox_estimate | estimate | read | what a training run would cost (free, spends nothing) |
| trainox_train | train | run | train a model (SPENDS CREDITS) |
| trainox_wait | wait | read | follow a job to the end, one line per step (exit 0 / 3 failed / 4 cancelled) |
| trainox_status | status | read | what is running |
| trainox_review_summary | review summary | read | pending suggestions per dataset and class |
| trainox_approve | approve | write | turn confident suggestions into real labels |
| trainox_predict | predict | run | run one of your models over an image, a dataset, a video or a folder (SPENDS CREDITS) — pass one of --image, --folder, --zip, --video… |
| trainox_results | results | read | summary + the three files of a finished predict job |
| trainox_export | export | run | build a dataset archive and download it |
| trainox_images_filter_show | images filter-show | read | what a saved-list token stands for (pictures, splits, expiry, out of date?) |

## Long work, progress, cancelling

Anything that can take more than about a second is a job. Start it with no_wait and follow it with `trainox_wait`: the server sends one progress notification per step of the job ("[2/5] Epoch 3 of 5") and returns the finished job. Cancelling the tool call stops the local command, not the job — the job keeps running on the server, and `trainox_cancel` stops that. A creating or spending tool takes an idempotency_key: repeat the same call with the same key after a timeout and you get the first answer back, never a second job or a second charge.

## Errors an agent can act on

A failed call comes back as an error result carrying the same body as the API and the command line — {"error": {code, message, hint, next_action, status}} — plus the exit code, what that code means, and whether to retry. Every code is listed at https://trainox.ai/guide/errors/. Arguments that do not match a tool's schema are refused before anything runs (bad_input, exit 2), and a number where the command takes text (or the other way round) is converted rather than refused.

| exit | meaning | retry? |
|---|---|---|
| 0 | success | no — it worked |
| 1 | the request was refused or failed (the error catalog has the code) | no — read error.hint and error.next_action; the error catalog has the code |
| 2 | bad usage, or partial / not finished (health: a HIGH finding; medical import --wait: partial; search text --wait: the timeout ran out while the job was still queued) | no — fix the arguments (the schema is in tools/list) — or read the findings; nothing is blocked |
| 3 | the job ran and failed | no — the job failed on the worker: read error / status; held credits are released |
| 4 | the job was cancelled | no — the job was cancelled; start it again if that was not intended |
| 5 | a quota or a limit (credits, caps, 429) | yes, after about 60 s — a quota or a rate limit: wait (Retry-After when present), top up or raise the cap; nothing was started |
| 6 | permission or terms (role, scope, research-use terms) | no — permission or terms: ask the owner for the role / a bigger key scope, or accept the terms |
| 7 | the server could not be reached (network, timeout, 502–504) | yes, after about 30 s — the server could not be reached: retry with backoff; idempotent calls are safe to repeat |

## Resources and recipes

Four first-class offline resources (`trainox://quickstart`, `trainox://models-and-licenses`, `trainox://errors`, `trainox://commands`) work with zero network access and no API key configured. Live resources and templates read current state; prompts are tested walkthrough recipes.

| resource | what it is |
|---|---|
| trainox://quickstart | Zero-network permissive quickstart (uvx/pipx, --toolset essential, .safetensors -o .) |
| trainox://models-and-licenses | Zero-network 100% permissive model matrix (Apache-2.0 / BSD-3-Clause / MIT, RUO boundary) |
| trainox://errors | Zero-network CLI/MCP exit codes (0..7), retry policy, and key error codes |
| trainox://commands | Zero-network local command catalog (commands.json) with revision date and live CLI guide URL |
| trainox://guide/cli | every command, flag, scope and exit code — Markdown from the server |
| trainox://guide/errors | every error code: meaning, cause, fix, next_action, CLI exit |
| trainox://guide/quickstart | the first ten minutes — live Markdown from the server |
| trainox://whoami | the key's account, scope and credits (runs `whoami`) |
| trainox://projects/{id} | the project row (runs `project show`) |
| trainox://jobs/{id} | status, progress, message, steps (runs `status --job`) |
| trainox://projects/{id}/health | the health report (runs `health show`) |

| recipe | steps | arguments | what it does |
|---|---|---|---|
| first_model | 9 | project, epochs (optional) | project → pictures → classes → labels → estimate → train (D-FINE Apache-2.0 fast\|balanced\|accurate) → wait → download (.safetensors). Nothing is spent before `trainox_estimate` says what it costs. |
| check_the_data | 7 | project | the health report, then the pictures behind one finding, then the fix, then the re-check. A finding counts its own unit (boxes, masks, pictures) and carries a saved list you can open. |
| auto_label_and_review | 7 | project, threshold (optional) | auto-labelling writes SUGGESTIONS, never labels: nothing is a label until `trainox_approve` accepts it. |
| describe_and_find | 5 | project, prompt | the plan is a free dry run (OWLv2 Apache-2.0 open-vocabulary + SAM 2.1): the objects, the attributes, the relations it can check by position, and the words it cannot check at all. Read it before spending. |
| split_and_version | 5 | project, ratio (optional) | scores measured on different test pictures cannot be compared, so the split is frozen and the version is a byte-reproducible snapshot with a fingerprint. |
| predict_and_fetch | 4 | project, source | a folder, a zip or a video is a job; the results stay on the server for a while and `trainox_results` says until when. |
| export_the_dataset | 4 | project, format (optional) | free, and a job: the archive is built on the server and kept for a while. |
| share_a_project | 6 | project, email, role (optional) | a role decides what a member may do; spending is per person, with a monthly cap; every change to the project is in the activity log. |
| medical_import | 6 | project, archive | a medical project de-identifies DICOM headers by whitelist on the server, reports what it dropped, and keeps the original out of storage. Research use only, no clinical claim. |
| label_a_ct_volume | 9 | project, series | A volume is a stack of stored slices. Look at it in three planes, draw one mask, carry it along the stack, confirm what is right, and read the volume in mm³ — or export the masks as NIfTI / DICOM-SEG. |
| write_the_methods_section | 5 | project, model | One document per trained model with the dataset version and its hashes, the split fingerprint, the training configuration, the metrics, a Methods paragraph and a BibTeX entry — plus a datasheet for the data itself. Byte-stable, and verifiable later. |
| reader_agreement_gold | 8 | project, set (optional) | The same pictures, read blind by 2-5 members; the disagreement measured (kappa, IoU, Dice), the resolution written as ordinary gold labels, the gold set promoted as the test-split candidate. Blindness is the server's: nobody can read another seat's labels while the set is open. |
| troubleshoot | 5 | — | the order of checks when a call fails: reachability, the key, the job, the code. |
| connect_your_pacs | 9 | project, pacs_url | A DICOMweb server (Orthanc, dcm4chee) connected read-only; one series fetched and pushed through the SAME medical import an upload gets — whitelist de-identification, the report, your release. The secret lives in your environment, is sealed at rest, and is never answered back. |
| check_model_rights | 3 | project, model | Inspect the approved 100% permissive catalog (Apache-2.0 / BSD-3-Clause / MIT, zero Objects365) and verify an individual trained model's commercial, RUO, phone-demo, and attribution rights before embedding or publishing. |
| smart_select_mask | 5 | project, image_id, cls | Drive the same warm Apache-2.0 SAM 2.1 Smart Select lane as Seg Studio: preview and refine stay strictly draft-only (zero Label writes), and explicit commit writes ground-truth polygon labels without ever auto-approving. |

The same 16 recipes, written out step by step, are at https://trainox.ai/guide/recipes/.

## Check it yourself

Verify your local installation, server reachability, and active API-key scope in four commands — `--version` confirms the installed package and `--toolset` flag without touching the network, `trainox doctor` checks Python, local config, server health, clock skew, and key validity, and `trainox whoami` prints the account, active scope (`read`, `write`, or `run`), and credit balance:

```
uvx trainox-mcp --version
uvx trainox-mcp --toolset essential --version
trainox doctor
trainox whoami
```
