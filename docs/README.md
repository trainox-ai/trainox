# Trainox documentation (Markdown mirror)

A static Markdown copy of the public documentation served at https://trainox.ai/guide/. It is here so that it can be
read offline, diffed in pull requests and indexed together with the code. **The live site is the source of truth.**

| File | Live page | What it covers |
|---|---|---|
| [`llms.txt`](llms.txt) | https://trainox.ai/llms.txt | the index for LLMs and AI assistants |
| [`guide.md`](guide.md) | https://trainox.ai/guide/ | the full walkthrough: upload, label, auto-label, split, train, read accuracy, glossary |
| [`quickstart.md`](quickstart.md) | https://trainox.ai/guide/quickstart/ | the first ten minutes, for a person and for an agent |
| [`cli.md`](cli.md) | https://trainox.ai/guide/cli/ | every CLI command, flag, scope and exit code |
| [`python.md`](python.md) | https://trainox.ai/guide/python/ | every method of the Python SDK with its signature |
| [`mcp.md`](mcp.md) | https://trainox.ai/guide/mcp/ | the MCP server: install, transports, tools, resources, prompts |
| [`recipes.md`](recipes.md) | https://trainox.ai/guide/recipes/ | tested step-by-step recipes for agents |
| [`errors.md`](errors.md) | https://trainox.ai/guide/errors/ | every error code: status, meaning, fix, `next_action`, CLI exit |
| [`api.md`](api.md) | https://trainox.ai/guide/api/ | every REST endpoint with its API-key scope ([OpenAPI](https://trainox.ai/api/v1/openapi.json)) |

Mirrored on 2026-12-14 from the `.md` variants the site serves (`https://trainox.ai/guide/<page>.md`, `/guide.md`,
`/llms.txt`). The copies are byte-identical to the live pages, with two exceptions: one sentence in `guide.md` and one
in `mcp.md` had a loopback example address replaced by a neutral placeholder.

## Notes for readers of this repository

- The pages say `pipx install trainox-mcp`. Until that package is published on PyPI, install from this repository:
  `pipx install git+https://github.com/trainox-ai/trainox.git`.
- The pages say `python trainox_cli.py …`. After installing, the same program is on your PATH as `trainox …`.
- Some pages mention the maintainers' internal test files (for example under "proved by"). Those tests run against
  the hosted service and are not part of this repository.

To refresh the mirror:

```bash
curl -sS -o docs/llms.txt https://trainox.ai/llms.txt
curl -sS -o docs/guide.md https://trainox.ai/guide.md
for p in quickstart cli python mcp recipes errors api; do curl -sSf -o docs/$p.md https://trainox.ai/guide/$p.md; done
```
- [models-and-licenses.md](models-and-licenses.md) — Permissive model catalog, licenses & export profiles
- [integrity-changelog.md](integrity-changelog.md) — Scientific & medical integrity guarantees (V131C)
