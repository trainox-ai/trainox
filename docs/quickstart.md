# Quick start

Copy, paste, run. The commands below were run against a test server; only drawing needs a browser.

Two quick starts: one for a person at a terminal, one for an agent that has nothing but an API key. Both were run against a test server on 2026-10-20; the only thing that needs a browser is drawing by hand.

## For a person: from pictures to a trained model

- Create a project (one per problem), add a dataset, upload pictures — a folder, or a YOLO-format annotation .zip that brings its labels.
- Label a few hundred pictures in the Label studio (boxes or picture-level classes) or the Seg studio (outlines); let Auto-label / Auto-segment propose the rest and review them.
- Split into train / validation / test on purpose; train a permissive model (D-FINE, Mask R-CNN v2, MobileNetV3/ConvNeXt, or UNet2D/ResNet34-UNet); watch it in Activity; download the .safetensors weights (or export ONNX) or run Predict on new pictures or a video.

Install the full SDK, `trainox` CLI and `trainox-mcp` MCP server from PyPI (Python 3.10+, MIT) with `pipx install trainox-mcp` (`pip install trainox-mcp` and zero-install `uvx trainox-mcp --toolset essential` also work; Git fallback: `pipx install git+https://github.com/trainox-ai/trainox.git` from https://github.com/trainox-ai/trainox), or fetch the two standalone files directly with curl below:

```
pipx install trainox-mcp                                    # installs trainox, trainox-mcp and the SDK from PyPI
# or zero-install MCP server: uvx trainox-mcp --toolset essential
# or Git fallback: pipx install git+https://github.com/trainox-ai/trainox.git
# or download the two standalone files directly:
pip install requests
curl -O https://trainox.ai/cli/trainox.py   # the library
curl -O https://trainox.ai/cli/trainox_cli.py
python trainox_cli.py login tx_live_…   # the key from Settings → API keys (scope: run)
python trainox_cli.py upload ./photos -p helmets      # a folder of pictures; a YOLO-format zip brings its labels
python trainox_cli.py classes add -p helmets helmet
python trainox_cli.py label open 501 --open           # draw in the studio
python trainox_cli.py estimate -p helmets --epochs 50
python trainox_cli.py train -p helmets --epochs 50 -y # spends credits; watch it
python trainox_cli.py download -p helmets -o .        # preserves server .safetensors filename
python trainox_cli.py predict -p helmets ./new-photos -y
python trainox_cli.py results 702 -o ./out
```

## For an agent: with nothing but an API key

Every step is one HTTP call with the header X-API-Key, or one library call. Idempotency-Key on the calls that start work makes a retried request safe; every error has the same {detail, code, hint, next_action} shape (error catalog).

```
export TRAINOX_API_KEY=tx_live_…
python trainox_cli.py whoami --json                         # who am I, what may this key do, credits
python trainox_cli.py project create helmets --json
python trainox_cli.py images upload a.jpg b.jpg -p helmets -d train --json
python trainox_cli.py classes add -p helmets helmet --json
python trainox_cli.py labels add-box 501 --class 12 --xywh 0.5 0.5 0.2 0.3 --json
python trainox_cli.py labels add-polygon 502 --class 12 --points "0.1,0.1 0.5,0.1 0.5,0.6" --json
python trainox_cli.py estimate -p helmets --epochs 20 --json
python trainox_cli.py train -p helmets --epochs 20 -y --no-wait --json   # → a job id
python trainox_cli.py status --job 801 --json                 # poll; exit 3 when it failed
python trainox_cli.py download -p helmets -o .                                 # preserves server .safetensors filename
python trainox_cli.py predict -p helmets ./new-photos -y --json
python trainox_cli.py results 802 --json
```

```
# the same in Python
from trainox import Trainox
tx = Trainox("tx_live_…")
p = tx.create_project("helmets")
d = tx.create_dataset(p["id"], "train", split="train")
img = tx.upload_image(d["id"], "a.jpg")
cls = tx.create_class(p["id"], "helmet")
tx.add_box(img["id"], cls["id"], 0.5, 0.5, 0.2, 0.3)
job = tx.train(p["id"], epochs=20)
tx.wait_for(job["id"])
tx.download_model(tx.latest_model(p["id"])["id"], ".")  # preserves server .safetensors filename
```

## From zero to a detection in 5 minutes

```
KEY=tx_live_…   # scope run
curl -X POST https://trainox.ai/detect/ \
  -H "Authorization: Api-Key $KEY" -H "Idempotency-Key: $(uuidgen)" \
  -F project=12 -F image=@photo.jpg          # or JSON: {"project": 12, "image_base64": "…"}
# → 202 {"job_id": 702, "results": "/api/v1/jobs/702/results/", …}
curl -H "Authorization: Api-Key $KEY" https://trainox.ai/jobs/702/results/
# → 409 not_finished … then 200 {"model_id", "image": {"w", "h"}, "detections": [{"class", "class_id", "confidence", "box": {"x", "y", "w", "h"}}]}
```

Price, per-key rate, picture size cap and how long results are kept: GET /api/v1/detect/info/. A key limited to a project answers 404 for any other project; a read key answers 403 with next_action; a retried call with the same Idempotency-Key and picture is answered with the first job and is not billed again.

## What needs a browser, and what does not

- Needs a browser: drawing a box or an outline by eye (the studios), signing in, creating API keys, the staff console, paid-storage settings, invoice requests, deleting forever.
- Does not: everything else — projects, datasets, classes, uploads, labels by coordinates, auto-label / auto-segment and their review, training, models, predict, exports, archive and restore, the medical import, status and cancel.
- `label open ID` / `seg open ID` print the exact studio page for a picture, so a script can hand a human the one thing it cannot do.
