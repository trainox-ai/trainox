# Trainox — SDK, CLI and MCP server

**Trainox is a developer-first computer-vision dataset studio.** Label images with **SAM 2.1 Smart Select**, search your
datasets in **natural language**, run **active learning** to label the right images first, and **train and export
permissive detection, instance-segmentation, classification, and medical-segmentation models (.safetensors & ONNX)**, with native **DICOM / NIfTI medical imaging** support (research use only).

This repository is the open-source client side of [Trainox](https://trainox.ai): the **Python SDK**, the **`trainox`
CLI**, the **`trainox-mcp` MCP server** for AI agents, copy-paste MCP configs, runnable examples and a Markdown
mirror of the docs. MIT-licensed.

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

```bash
pipx install git+https://github.com/trainox-ai/trainox.git   # installs `trainox`, `trainox-mcp` and the SDK
export TRAINOX_API_KEY=tx_live_...                            # https://app.trainox.ai → Settings → API keys
trainox doctor                                                # checks Python, server, versions, clock and key
trainox whoami                                                # what this key may do, and the balance
```

Train a first model:

```bash
trainox upload ./photos -p helmets              # a folder of images (a YOLO zip brings its labels)
trainox estimate -p helmets --epochs 50         # free price quote
trainox train -p helmets --epochs 50 -y         # spends credits; follows the job
trainox download -p helmets -o weights.pt       # your .pt weights, no runtime dependency on Trainox
```

Give an AI agent the same powers:

```bash
claude mcp add trainox -e TRAINOX_API_KEY=$TRAINOX_API_KEY -- trainox-mcp
```

`pip install git+https://github.com/trainox-ai/trainox.git` works too (Python 3.10+).

## Four equal doors

Everything Trainox does is reachable four ways, with the same names, the same scopes and the same error catalog
(`{code, message, hint, next_action}`):

| Door | Use it from | Start here |
|---|---|---|
| **REST API** | any language, `X-API-Key: tx_live_…` | [API reference](https://trainox.ai/guide/api/) · [OpenAPI](https://trainox.ai/api/v1/openapi.json) |
| **CLI** — `trainox` | a terminal, shell scripts, CI | [`AGENT.md`](AGENT.md) · [CLI reference](https://trainox.ai/guide/cli/) |
| **Python SDK** — `trainox.py` | Python programs and notebooks | [`examples/`](examples/) · [Python reference](https://trainox.ai/guide/python/) |
| **MCP server** — `trainox-mcp` | Claude, Cursor, Windsurf and any MCP client | [`mcp/`](mcp/) · [MCP guide](https://trainox.ai/guide/mcp/) |

```python
import os
from trainox import Trainox, TrainoxError

tx = Trainox(api_key=os.environ["TRAINOX_API_KEY"])          # https://trainox.ai/api/v1 by default
try:
    up = tx.upload_folder("./photos", "helmets")              # resumable; finds or creates the project
    quote = tx.estimate(up.project_id, epochs=50)              # free
    print(quote.credits, quote.ready, quote.reasons)
except TrainoxError as e:
    print(e.code, e.message, e.hint)                           # every failure is a sentence plus a fix
```

## What you can do

- **Label:** boxes, outlines, and image classes in the browser, SAM 2.1 Smart Select, auto-label and auto-segment into a **review queue**,
  with nothing kept until a person approves it.
- **Find:** natural-language search ("a forklift at night"), look-alikes of one image, near-duplicates, and the most
  diverse images to label first.
- **Active learning:** "label next" ranks the images your model would learn most from; "label mistakes" finds labels
  that are probably wrong.
- **Train:** 100% permissive models (Apache-2.0 / BSD-3-Clause / MIT — D-FINE, Mask R-CNN v2, MobileNetV3/ConvNeXt,
  UNet2D/ResNet34-UNet 2.5D) on managed GPUs with validation-locked thresholds, price quotes before spend, frozen
  dataset versions, train/val/test splits, and fine-tuning.
- **Ship:** download zero-pickle `.safetensors` weights with license attribution, export to ONNX (including
  `< 10 MB` phone-ready classifiers), batch-predict over images, zips, or video, or call the flat-priced **detect API**.
- **Medical imaging (research use only):** DICOM and NIfTI import with automatic server-side de-identification,
  series and volume views, mask propagation across slices, blind multi-reader studies, and evaluation reports for papers.

## Scopes and spending limits

Every API key has one fixed scope and an optional credit ceiling:

| Scope | Allows | Examples |
|---|---|---|
| `read` | look | list projects, images, labels and jobs; price quotes; search |
| `write` | `read` + change your data | create projects, upload images, add labels, approve suggestions |
| `run` | `write` + spend credits | train, auto-label, active-learning checks, predict, detect |

- Set a **per-key credit ceiling** for any key that may spend; `trainox whoami` shows spent vs. limit.
- Spending commands quote first and ask for confirmation (`-y` in scripts); retries are safe via `Idempotency-Key`.
- Give agents the smallest scope they need. See [`SECURITY.md`](SECURITY.md).

## Repository layout

| Path | What it is |
|---|---|
| [`trainox.py`](trainox.py) | Python SDK: one file, depends only on `requests` |
| [`trainox_cli.py`](trainox_cli.py) | the `trainox` CLI (also runs as `python trainox_cli.py`) |
| [`trainox_mcp/`](trainox_mcp/) | the `trainox-mcp` MCP server: every CLI command as a tool, plus resources and recipe prompts |
| [`commands.json`](commands.json) | the machine-readable command catalog (commands, args, scopes, routes, exit codes, MCP schemas) |
| [`AGENT.md`](AGENT.md) | complete CLI reference written for AI agents |
| [`mcp/`](mcp/) | MCP configs for Claude Desktop, Claude Code, Cursor and Windsurf |
| [`examples/`](examples/) | runnable SDK scripts: health, upload & train, active learning, detect API, DICOM/NIfTI |
| [`docs/`](docs/) | Markdown mirror of https://trainox.ai/guide/ and `llms.txt` |

## For AI assistants

- Start with https://trainox.ai/llms.txt; every guide page also exists as Markdown (`https://trainox.ai/guide/<page>.md`).
- CLI and MCP tool names map one-to-one: `trainox images upload` ⇄ `trainox_images_upload`. Arguments and exit codes are in
  [`commands.json`](commands.json).
- Exit codes: `0` ok · `1` refused · `2` bad usage / partial · `3` job failed · `4` cancelled · `5` quota or limit ·
  `6` permission or terms · `7` server unreachable (retry with backoff).
- Long work is a job (`queued → running → succeeded | failed | canceled`); follow it with `trainox wait <id>`.

## Support, security and license

- Questions and support: **support@trainox.ai**
- Vulnerabilities: see [`SECURITY.md`](SECURITY.md)
- License: [MIT](LICENSE). It covers this repository (SDK, CLI, MCP server, examples, docs). The hosted Trainox service is
  governed by its terms at https://trainox.ai.
