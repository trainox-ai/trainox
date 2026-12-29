# Trainox documentation (Markdown mirror)

A static Markdown copy of the public documentation served at https://trainox.ai/guide/. It is here so that it can be
read offline, diffed in pull requests, and indexed together with the code. **The live site is the source of truth.**

| File | Live page | What it covers |
|---|---|---|
| [`llms.txt`](llms.txt) | https://trainox.ai/llms.txt | the index for LLMs and AI assistants |
| [`guide.md`](guide.md) | https://trainox.ai/guide/ | the full walkthrough: upload, label, auto-label, split, train, read accuracy, glossary |
| [`quickstart.md`](quickstart.md) | https://trainox.ai/guide/quickstart/ | the first ten minutes, for a person and for an agent |
| [`cli.md`](cli.md) | https://trainox.ai/guide/cli/ | every CLI command, flag, scope, and exit code |
| [`python.md`](python.md) | https://trainox.ai/guide/python/ | every method of the Python SDK with its signature |
| [`mcp.md`](mcp.md) | https://trainox.ai/guide/mcp/ | the MCP server: install, transports, tools, resources, prompts |
| [`recipes.md`](recipes.md) | https://trainox.ai/guide/recipes/ | tested step-by-step recipes for agents |
| [`errors.md`](errors.md) | https://trainox.ai/guide/errors/ | every error code: status, meaning, fix, `next_action`, CLI exit |
| [`api.md`](api.md) | https://trainox.ai/guide/api/ | every REST endpoint with its API-key scope ([OpenAPI](https://trainox.ai/api/v1/openapi.json)) |
| [`models-and-licenses.md`](models-and-licenses.md) | https://trainox.ai/guide/models-and-licenses/ | permissive model catalog, SPDX licenses, and ONNX export profiles |
| [`integrity-changelog.md`](integrity-changelog.md) | https://trainox.ai/guide/integrity-changelog/ | scientific and medical integrity guarantees (V131C) |

Mirrored from the `.md` variants served by `https://trainox.ai` (`https://trainox.ai/guide/<page>.md`, `/guide.md`,
`/llms.txt`).

## Notes for readers of this repository

- The live site lists `pipx install git+https://github.com/trainox-ai/trainox.git` while the PyPI release is verified;
  once `trainox-mcp` is published on PyPI, `uvx trainox-mcp`, `pipx install trainox-mcp`, and `pip install trainox-mcp`
  also work directly.
- Examples show `python trainox_cli.py …`. After installing the package, the same program is on your PATH as `trainox …`.
- Some live pages list internal verification test names under "proved by"; those test names are stripped from this
  public repository mirror.

To refresh the mirror from the live site:

```bash
curl -sS -o docs/llms.txt https://trainox.ai/llms.txt
curl -sS -o docs/guide.md https://trainox.ai/guide.md
for p in quickstart cli python mcp recipes errors api models-and-licenses integrity-changelog; do
  curl -sSf -o docs/$p.md https://trainox.ai/guide/$p.md
done
```
