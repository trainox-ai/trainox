# Trainox — SDK, CLI and MCP server

**Trainox is a developer-first computer-vision dataset studio.** Label images with **SAM 2.1 Smart Select**, search your
datasets in **natural language (CLIP)**, pre-label with **OWLv2** and **active learning**, and **train and export 100%
permissive detection (`D-FINE`), instance-segmentation (`Mask R-CNN v2`), classification (`MobileNetV3-Large` /
`ConvNeXt-Tiny`), and medical-segmentation (`UNet2D` / `ResNet34-UNet`) models (`.safetensors` & ONNX)**, with native
**DICOM / NIfTI medical imaging** support (research use only).

Trainox supports importing **YOLO-format annotation ZIPs** (`class cx cy w h .txt` + `data.yaml`) and **COCO JSON**
as dataset input formats while training exclusively on permissive (`Apache-2.0`, `BSD-3-Clause`, `MIT`) engines.

This repository is the open-source client side of [Trainox](https://trainox.ai): the **Python SDK**, the **`trainox`
CLI**, the **`trainox-mcp` MCP server** (`248` CLI catalog tools + `trainox_tools_search` & `trainox_cli_call` +
5 `--toolset` profiles + 4 offline `trainox://` resources) for AI agents, copy-paste MCP configs for 7 agent hosts,
runnable examples, and a Markdown mirror of the docs. MIT-licensed.

| | |
|---|---|
| Website | https://trainox.ai |
| Docs | https://trainox.ai/guide/ |
| REST API reference | https://trainox.ai/guide/api/ |
| Models & licenses | https://trainox.ai/guide/models-and-licenses/ |
| Integrity changelog | https://trainox.ai/guide/integrity-changelog/ |
| OpenAPI 3.1 | https://trainox.ai/api/v1/openapi.json |
| LLM index | https://trainox.ai/llms.txt |
| App (API keys) | https://app.trainox.ai |

## 30-second quickstart

Install from PyPI (Python 3.10+):

```bash
# Option 1: zero-install MCP server with uvx (safe read + quote onboarding profile)
uvx trainox-mcp --toolset essential

# Option 2: isolated global CLI + MCP server with pipx
pipx install trainox-mcp

# Option 3: Python SDK + CLI + MCP in a project virtual environment
pip install trainox-mcp

# Git fallback (install directly from GitHub)
pipx install git+https://github.com/trainox-ai/trainox.git
```

Authenticate and check your setup:

```bash
export TRAINOX_API_KEY=tx_live_...          # https://app.trainox.ai/app/settings -> API keys
trainox doctor                              # checks Python, server, versions, clock, and key
trainox whoami                              # what this key may do, and the credit balance
```

Train a first permissive model (importing either plain images or a YOLO-format annotation ZIP):

```bash
trainox upload ./photos -p helmets          # folder of images (or a YOLO-format annotation zip)
trainox estimate -p helmets --epochs 50     # free price quote
trainox train -p helmets --epochs 50 -y     # trains permissive D-FINE (.safetensors); follows the job
trainox download -p helmets -o .            # preserves server's .safetensors filename (zero runtime lock-in)
```

Give an AI agent the same powers (Claude Code 1-liner with the safe `essential` toolset):

```bash
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- uvx trainox-mcp --toolset essential
# or, after `pipx install trainox-mcp`:
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- trainox-mcp --toolset essential
```

## MCP toolset profiles & offline resources

Keep your agent's context window small with `--toolset <profile>` (or `TRAINOX_MCP_TOOLSET`):

| Profile | Tools exposed | Best for |
|---|---|---|
| `essential` | 16 read-only inspection & quote tools + `trainox_tools_search` & `trainox_cli_call` | Safe onboarding (zero write/run catalog tools by default) |
| `core` | ~44 common end-to-end vision workflow tools + 2 meta-tools | Daily labeling, review, split, training & export |
| `readonly` | All `scope == "read"` tools + search & read-only escape hatch | Pairing with a `read`-scoped API key |
| `medical` | RUO volumetric/2.5D DICOM & NIfTI workflows + 2 meta-tools | Research Use Only medical imaging |
| `full` | All 248 catalog tools + 2 meta-tools (default) | Backward-compatible full catalog |

- Every tool carries deterministic MCP `ToolAnnotations` (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`).
- Four offline resources work with **zero network and no API key**: `trainox://quickstart`, `trainox://models-and-licenses`, `trainox://errors`, `trainox://commands`.
- Hiding tools via `--toolset` is a UX guard, never a security boundary: the Trainox server always enforces your API key's real `read`, `write`, or `run` scope.

## Four equal doors

Everything Trainox does is reachable four ways, with the same names, the same scopes, and the same error catalog
(`{code, message, hint, next_action}`):

| Door | Use it from | Start here |
|---|---|---|
| **REST API** | any language, `X-API-Key: tx_live_…` | [API reference](https://trainox.ai/guide/api/) · [OpenAPI](https://trainox.ai/api/v1/openapi.json) |
| **CLI** — `trainox` | a terminal, shell scripts, CI | [`AGENT.md`](https://github.com/trainox-ai/trainox/blob/main/AGENT.md) · [CLI reference](https://trainox.ai/guide/cli/) |
| **Python SDK** — `trainox.py` | Python programs and notebooks | [`examples/`](https://github.com/trainox-ai/trainox/tree/main/examples) · [Python reference](https://trainox.ai/guide/python/) |
| **MCP server** — `trainox-mcp` | Claude Desktop, Claude Code, Cursor, Windsurf, VS Code Copilot, Cline, Gemini CLI | [`mcp/`](https://github.com/trainox-ai/trainox/tree/main/mcp) · [MCP guide](https://trainox.ai/guide/mcp/) |

```python
import os
from trainox import Trainox, TrainoxError

tx = Trainox(api_key=os.environ["TRAINOX_API_KEY"])          # https://trainox.ai/api/v1 by default
try:
    up = tx.upload_folder("./photos", "helmets")              # resumable; finds or creates the project
    quote = tx.estimate(up.project_id, epochs=50)             # free
    print(quote.credits, quote.ready, quote.reasons)
except TrainoxError as e:
    print(e.code, e.message, e.hint)                          # every failure is a sentence plus a fix
```

## What you can do

- **Label:** boxes, outlines, and image classes in the browser, SAM 2.1 Smart Select, OWLv2 open-vocabulary auto-label,
  and auto-segment into a **review queue**, with nothing kept until a person approves it.
- **Find:** natural-language CLIP search ("a forklift at night"), look-alikes of one image, near-duplicates, and the
  most diverse images to label first.
- **Active learning:** "label next" ranks the images your model would learn most from; "label mistakes" finds labels
  that are probably wrong.
- **Train:** 100% permissive models (`Apache-2.0` / `BSD-3-Clause` / `MIT` — `D-FINE`, `Mask R-CNN v2`,
  `MobileNetV3-Large`/`ConvNeXt-Tiny`, `UNet2D`/`ResNet34-UNet` 2.5D) on managed GPUs with validation-locked thresholds,
  price quotes before spend, frozen dataset versions, train/val/test splits, and fine-tuning.
- **Ship:** download zero-pickle `.safetensors` weights (`trainox download -p <project> -o .`) with `LICENSE_NOTICE.txt`
  attribution, export to ONNX (including `< 10 MB` `phone_pwa` FP16 models), batch-predict over images, zips, or video,
  or call the flat-priced **detect API**.
- **Medical imaging (research use only):** DICOM and NIfTI import with automatic server-side de-identification,
  series and volume views, mask propagation across slices, blind multi-reader studies, and evaluation reports for papers.

## Scopes and spending limits

Every API key has one fixed scope and an optional credit ceiling:

| Scope | Allows | Examples |
|---|---|---|
| `read` | look | list projects, images, labels, and jobs; price quotes; search; download weights |
| `write` | `read` + change your data | create projects, upload images, add labels, approve suggestions |
| `run` | `write` + spend credits | train, auto-label, active-learning checks, predict, detect |

- Set a **per-key credit ceiling** for any key that may spend; `trainox whoami` shows spent vs. limit.
- Spending commands quote first and ask for confirmation (`-y` in scripts); retries are safe via `Idempotency-Key`.
- Give agents the smallest scope they need. See [`SECURITY.md`](https://github.com/trainox-ai/trainox/blob/main/SECURITY.md).

## Repository layout

| Path | What it is |
|---|---|
| [`trainox.py`](https://github.com/trainox-ai/trainox/blob/main/trainox.py) | Python SDK: one file, depends only on `requests` |
| [`trainox_cli.py`](https://github.com/trainox-ai/trainox/blob/main/trainox_cli.py) | the `trainox` CLI (also runs as `python trainox_cli.py`) |
| [`trainox_mcp/`](https://github.com/trainox-ai/trainox/tree/main/trainox_mcp) | the `trainox-mcp` MCP server: 5 toolset profiles, meta-tools, offline resources, and recipe prompts |
| [`server.json`](https://github.com/trainox-ai/trainox/blob/main/server.json) | Official MCP Registry manifest (`io.github.trainox-ai/trainox-mcp`, local `stdio` only) |
| [`commands.json`](https://github.com/trainox-ai/trainox/blob/main/commands.json) | the machine-readable command catalog (commands, args, scopes, routes, exit codes, MCP schemas) |
| [`AGENT.md`](https://github.com/trainox-ai/trainox/blob/main/AGENT.md) | complete CLI reference written for AI agents |
| [`mcp/`](https://github.com/trainox-ai/trainox/tree/main/mcp) | copy-paste stdio MCP configs for Claude Desktop, Claude Code, Cursor, Windsurf, VS Code Copilot, Cline, and Gemini CLI |
| [`examples/`](https://github.com/trainox-ai/trainox/tree/main/examples) | runnable SDK scripts: health, upload & train, active learning, detect API, DICOM/NIfTI |
| [`docs/`](https://github.com/trainox-ai/trainox/tree/main/docs) | Markdown mirror of https://trainox.ai/guide/ and `llms.txt` |

## For AI assistants

- Start with https://trainox.ai/llms.txt; every guide page also exists as Markdown (`https://trainox.ai/guide/<page>.md`).
- CLI and MCP tool names map one-to-one: `trainox images upload` ⇄ `trainox_images_upload`. Arguments and exit codes are in
  [`commands.json`](https://github.com/trainox-ai/trainox/blob/main/commands.json).
- Exit codes: `0` ok · `1` refused · `2` bad usage / partial · `3` job failed · `4` cancelled · `5` quota or limit ·
  `6` permission or terms · `7` server unreachable (retry with backoff).
- Long work is a job (`queued → running → succeeded | failed | canceled`); follow it with `trainox wait <id>`.

## Support, security and license

- Questions and support: **support@trainox.ai**
- Vulnerabilities: see [`SECURITY.md`](https://github.com/trainox-ai/trainox/blob/main/SECURITY.md)
- License: [MIT](https://github.com/trainox-ai/trainox/blob/main/LICENSE). It covers this repository (SDK, CLI, MCP server, examples, docs). The hosted Trainox service is
  governed by its terms at https://trainox.ai.

<!-- mcp-name: io.github.trainox-ai/trainox-mcp -->
