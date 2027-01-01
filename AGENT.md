# Trainox CLI — reference for an AI agent

You are reading the complete instruction set for driving the Trainox platform
from a command line. Everything an agent needs to turn a request like

> "Upload the train split of this YOLO dataset to my project, then
> auto-label only the unlabelled images with my trained model at
> confidence 0.5"

into the right commands, in the right order, is on this page. Nothing here
requires knowledge of the platform that is not written down.

Every command is `trainox <command> [options]` (after `pipx install trainox-mcp` or `pip install trainox-mcp` from PyPI; Git fallback: `pipx install git+https://github.com/trainox-ai/trainox.git`), or `python trainox_cli.py <command> [options]` from the folder containing `trainox_cli.py` and `trainox.py`. For AI coding agents via MCP, run `uvx trainox-mcp --toolset essential` (profiles: `essential`, `core`, `readonly`, `medical`, `full`; meta-tools: `trainox_tools_search`, `trainox_cli_call`; offline resources: `trainox://quickstart`, `trainox://models-and-licenses`, `trainox://errors`, `trainox://commands`).

## The two switches that appear everywhere

| switch | means | accepts |
|---|---|---|
| `-p` / `--project` | which project | id, exact name, or a unique partial name |
| `-m` / `--model` | which trained model | `latest`, id, or a unique partial display name |

Neither takes an id the user has to know. Resolve names by asking the
platform — `projects` then `models -p "NAME"` — and pass the name straight
through:

```bash
python trainox_cli.py models  -p "Qr"
python trainox_cli.py predict -p "Qr" -m "Qr v2" -i photo.jpg
```

`-m` names a model on `predict`, `autolabel`, `autoseg` and `download`.

**The two exceptions:** on `train` and `estimate`, `-m` is the model
**size** (`n|s|m|l|x`) — both describe a run that has no model to pick yet.
Never pass a model name to those; to continue an existing model, use
`train --from latest|<id>`.

---

## 1. Before anything else: the key

Every command authenticates with an API key. Resolution order:

1. `--key tx_live_…` on the command
2. `TRAINOX_API_KEY` in the environment  ← **prefer this in scripts**
3. `~/.trainox/config.json`, written by `login`
4. an interactive prompt — which **hangs a non-interactive script**, so
   always supply the key by one of the first three routes

```bash
export TRAINOX_API_KEY=tx_live_xxxxxxxx
python trainox_cli.py whoami
```

### Scopes — check before planning work

`whoami` prints the scope. It decides what is possible:

| scope | can |
|---|---|
| `read` | list projects/models/jobs, `usage`, `estimate`, `backup`, `status` |
| `write` | the above + `upload`, `project create/archive/restore`, `approve` |
| `run` | the above + `train`, `autolabel`, `autoseg`, `export`, `predict` |

If a command needs more than the key has, it exits non-zero and names the
scope required. **Do not retry — a bigger key has to be made in the web app.**

### `login` / `logout` — for people, not for agents

```bash
python trainox_cli.py login          # prompts for a key, saves it to ~/.trainox/config.json
python trainox_cli.py logout         # forgets the saved key
```

`python trainox_cli.py login` **prompts on stdin**. An agent that runs it in a
non-interactive shell will hang until the command is killed. Use
`TRAINOX_API_KEY` or `--key` instead — they need no setup step and leave
nothing on disk.

`logout` is safe and non-interactive, but only affects the saved key; it does
not revoke anything server-side. Revoking happens in the web app.

### What no key can ever do

Permanent deletion (`purge`). `project delete` explains this and exits 1. It
is not a permissions problem to route around; archive is the reversible
alternative and every key with `write` has it.

---

## 2. Exit codes — how to tell what happened

One table for every command (since V102 P3.3; `exit_for()` in `trainox_cli.py` is the only place an error becomes
an exit code, and the error catalog on `/guide/errors/` names the exit per code):

| code | meaning | what an agent should do |
|---|---|---|
| `0` | success | continue |
| `1` | the request was refused or failed | read stderr (or the JSON `error`): it names the code, the cause and usually the fix |
| `2` | bad usage · or partial / findings | your command line was wrong (`--help`); on `health show|refresh` a HIGH finding, on `medical import --wait` a partial import — read them, nothing is blocked |
| `3` | the job ran and failed | `status --job <id>` shows the error; held credits are released |
| `4` | the job was cancelled | someone cancelled it; start again if it was not you |
| `5` | a quota or a limit (credits, caps, 429) | top up, raise the cap, or wait for the window (`429` carries `Retry-After`); nothing was started |
| `6` | permission or terms (role, scope, research-use terms) | ask the owner for the role or a bigger key scope, or accept the terms; nothing was started |
| `7` | the server could not be reached (network, timeout, 502–504) | wait and retry — idempotent calls are safe to repeat; `status` / `doctor` print `since <time>`; jobs already running are not cancelled by an outage |

Errors print one sentence and one suggested command, never a traceback. Add
`--debug` to see the server's raw response.

Three commands and one flag for scripts (V102 P3.3):

```
python trainox_cli.py doctor [--json]          # python, config, server, version skew, clock, key — exit 0 when all is well, 7 unreachable
python trainox_cli.py wait 812 [--json]        # follow ANY job to the end, one line per step; exit 0 / 3 failed / 4 cancelled
python trainox_cli.py --version                # the library version, and the version the server ships when they differ
python trainox_cli.py train -p helmets -e 20 -y --idempotency-key run-2026-10-24-a
```

`--idempotency-key KEY` is on every creating or spending command (`train`, `autolabel`, `autoseg`, `predict`,
`export`, `import`, `import images`, `version create|export`, `active next|mistakes`, `sample create`,
`medical import`). Repeat the SAME command with the same key after a timeout or a crash and you get the first
answer back (`Idempotent-Replay: true` on the wire) instead of a second job or a second charge; the same key with
a different body is refused with `idempotency_key_reused` (422), and a key whose first request is still running
answers `idempotency_in_progress` (409) — retry in a few seconds.

## 2b. The same commands as MCP tools (V102 P3.4)

`python -m trainox_mcp` (folder `cli/trainox_mcp/`, README there) serves every command on this page as an MCP tool
named `trainox_<noun>_<verb>` — the same arguments as the command's flags (a JSON Schema generated from the parser),
the same JSON answer, the same error codes and the same exit table above (`is_error` + `{error, exit, exit_meaning,
retry}`). `trainox_wait` streams one progress notification per step; `trainox://guide/errors`, `trainox://commands`,
`trainox://jobs/{id}` are resources; the workflows of §6 are prompts. The key comes from `TRAINOX_API_KEY` or the
saved login — never a tool input.

## 3. Naming things

### Projects — `-p/--project`

Accepts, in order of precedence: the numeric id, the exact name, or a unique
partial name. A partial name matching two projects is refused with the list of
matches — use the id then.

**Names with spaces must be quoted**: `-p "Chest X-ray study"`. This is the
single most common mistake; an unquoted multi-word name is parsed as extra
arguments and fails with exit code 2.

Discover ids and names: `python trainox_cli.py projects`

### Models — `-m`/`--model` (autolabel/autoseg/predict/download)

Accepts: `latest`, a numeric artifact id, or part of the display name.
Discover them: `python trainox_cli.py models -p "NAME"`, or
`python trainox_cli.py models` with no `-p` for every model in the account
(same columns plus PROJECT, newest 100).

`download` also has `--model-id ID`, which takes a bare id and needs no
`-p`. Prefer `-p NAME -m NAME` — an agent has names, not ids.

`latest` means the newest model that is still downloadable — models expire, so
the newest row is not always the newest usable one.

### Datasets / splits

Splits are `train`, `val`, `test`. They are derived from folder names on
upload; there is no separate "create dataset" step.

---

## 4. Commands

### Discovery (free, `read`)

```bash
python trainox_cli.py whoami                       # account, scope, credits
python trainox_cli.py projects                     # id, images, labelled, classes, name
python trainox_cli.py models                       # every model you have, with PROJECT
python trainox_cli.py models   -p "NAME"           # trained models in one project
python trainox_cli.py status                       # recent jobs
python trainox_cli.py usage                        # where credits went
```

### `project` — create and manage

```bash
python trainox_cli.py project create "NAME" [-d "DESCRIPTION"] [--task-type TYPE] [-y]
python trainox_cli.py project archive  -p "NAME" [-y]
python trainox_cli.py project restore  -p "NAME"
python trainox_cli.py project archived
python trainox_cli.py project delete   -p "NAME"      # always refuses; see §1
```

* `--task-type`: `object_detection` (default, matches the web app),
  `segmentation`, `classification`
* `archive` is **reversible** — the project and its images leave the lists and
  `restore` brings them back
* `delete` is **permanent** and **not available to any API key**
* `project runs-on -p NAME [--set platform|own_worker]` (V102 P12.2): where the GPU work runs. Pinned
  to `own_worker`, new GPU jobs are leased ONLY by your own worker-token machines (P12) and the
  platform fleet never sees them — the pin binds at lease time, a run the fleet already holds
  finishes there, and a queued job's `queue.note` says "Waits for your own worker — last seen …".
  Setting it is OWNER-only (`owner_only`); pictures already imported stay in platform storage either
  way — the pin moves the COMPUTE.
* `-y` skips the confirmation prompt. **Always pass `-y` in a script**, or the
  command waits on stdin forever.

### `project modality` — the kind of pictures (`write`)

```bash
python trainox_cli.py project modality -p "NAME" radiology     # general | dermatology | ophthalmology | endoscopy | dental | radiology | ultrasound | veterinary | other
```

Anything but `general` makes a **medical project** (research use only): every page carries the
notice, uploads need the de-identification confirmation, and the DICOM import is open. The list a
server offers is `GET /api/v1/medical/config/`; an option the server does not enable is refused
with `modality_not_enabled`.
The library: `tx.set_modality(project_id, "radiology")` or `tx.update_project(project_id, name=…, description=…,
modality=…, is_public=…)` — the same `PATCH /projects/<id>/` the project header sends.

### `upload` — send a dataset (`write`)

```bash
python trainox_cli.py upload FOLDER -p "NAME" [--split train|val|test] [-y] [--no-wait]
```

**The layout is detected. Do not ask the user whether they have labels.**

Recognised, in any of these nestings:

```
images/train/a.jpg + labels/train/a.txt      images/a.jpg + labels/a.txt
train/images/a.jpg + train/labels/a.txt      a.jpg        + a.txt
```

* image and label are paired by **filename stem**, wherever each one sits
* `data.yaml`, `classes.txt` or `obj.names` supplies the class names; without
  one the classes are imported as `class_0`, `class_1`, …
* a label row of `cls xc yc w h` is a **box**; `cls x1 y1 x2 y2 x3 y3 …`
  (even, ≥6 numbers) is a **segmentation polygon**. Both import correctly.
* **a folder with no labels imports as plain images** — that is a normal,
  supported outcome, not an error
* non-numeric project names are created if they do not exist (numeric / `#ID` targets strictly resolve existing project IDs and never create stray numeric projects)
* re-running the same upload is safe: images already in the project are
  skipped, and the command says how many

`--split` sends only that split. Without it, every image goes to the split its
path implies (anything unrecognised becomes `train`).

Concurrency: set `TRAINOX_UPLOAD_WORKERS` (default 4, max 16). Server-side,
`DATASET_IMPORT_IMAGE_WORKERS` (default 4, max 32) governs how many images the
import processes at once.

### `estimate` — what training would cost (free, `read`)

```bash
python trainox_cli.py estimate -p "NAME" [-e 50] [-m fast|balanced|accurate] [--task detect|segment|segmentation-medical|classification]
```

Size tiers: `fast`, `balanced`, `accurate` (backward-compatible aliases `n`, `s`, `m`, `l`, `x` are also accepted).
Exits `0` when ready and affordable, `3` with the reasons when not. **Call
this before `train`** — it is free and it is the only way to know the price
before committing.

### `train` — **SPENDS CREDITS** (`run`)

```bash
python trainox_cli.py train -p "NAME" -m fast -e 50 [-o DIR] [--task detect|segment|segmentation-medical|classification] [--from latest] [-y] [--no-wait]
python trainox_cli.py augment preview -p "NAME" --images 501,502 --augment light -o ./preview
```

* `-m` permissive model tier `fast|balanced|accurate` (legacy aliases `n|s|m|l|x` map to `fast`/`balanced`/`accurate`); optional `--arch` selects an exact backbone (`mobilenet_v3_large`, `convnext_tiny`, `scratch_cnn`, `unet2d`, `resnet34_unet`, etc.); bigger costs more
* `--from latest|<id>` fine-tunes an existing permissive `.safetensors` model across all 4 tasks; size and task come from
  the base, so do not pass `-m`/`--task` with it (pre-cutover legacy `.pt` models return HTTP `409 legacy_ultralytics_retired` and stay read-only downloadable for 90 days)
* `--task segment` trains permissive `Mask R-CNN v2` (`BSD-3-Clause`, `.safetensors`; `balanced` `ResNet50-FPNv2` ~175 MB default, `fast` `MobileNetV3-Large-FPNv2` ~94 MB lighter footprint) with single-pass polygon auto-seg and desktop/server ONNX export (only returns `409 segment_engine_migrating` if an operator explicitly sets `TRAINOX_PRETRAINED_BACKBONES=0`)
* `-o` saves the weights when it finishes
* without `--no-wait` the command watches to completion, which can be hours
* `--patience N` (0–300, default 30; 0 = never stop early), `--augment none|light|standard|strong|custom`
  (+ `--augment-custom '{"fliplr": 0.5}'`; on ALL medical projects flips stay OFF by default — including in
  `custom` preset — unless explicit anatomical consent `--allow-anatomical-flips` / `--allow-flips` is passed),
  `--preprocess resize=fit,grayscale,auto_contrast=luminance` (also applied to every prediction of the model;
  `auto_contrast` = `off` | `channel` (each colour separately, can change colours) | `luminance` (brightness only,
  keeps colours, preprocessing version 3); the old bare `auto_contrast` / `true` = `channel`, answers show the name),
  `--version v3` (train on a frozen `schema_version=2` dataset version freezing boxes, masks, `frozen_class_id`,
  `confirmed_empty`, and medical series geometry; older `schema_version=1` versions are labeled `legacy_exploratory`).
  An out-of-range value is REFUSED, never adjusted. Medical training without a usable validation series refuses
  with `409 medical_val_series_missing` (no silent slice-wise holdout). See `/guide/integrity-changelog/`.
* `augment preview -p NAME --images 501,502 --augment light -o ./preview` saves example PNGs of a preset (boxes
  moved with the pictures; drawn on the server, nothing stored; an example — the trainer draws new values each epoch)
* every finished train job has `training_end` {reason, epochs_requested, epochs_completed, best_epoch, patience,
  text}: `completed`, `early_stopped` ("Finished early at epoch 72 of 100: no improvement for 30 epochs. The best
  model (epoch 42) was saved."), `canceled_by_user`, `stopped_by_system`, `failed` or `unknown`. An early-stopped run is
  charged for the GPU seconds it used; the rest of the hold is released. `status --job ID` prints the sentence.

### `autolabel` / `autoseg` — **SPEND CREDITS** (`run`)

```bash
python trainox_cli.py autolabel -p "NAME" -t 0.5 --scope unlabeled [-m latest] [-y]
python trainox_cli.py autoseg   -p "NAME" -t 0.5 --scope unlabeled [-y]
```

* `autolabel` draws boxes; `autoseg` draws outlines
* `-t/--threshold` confidence 0.0–1.0
* `--scope unlabeled` (default) only touches images with no labels;
  `--scope all` re-labels everything
* results land in a **review queue** — they are suggestions, not labels, until
  approved

**"Describe what to find" (`--prompt`, V102).** A comma list (`"helmet, cat"`) or a sentence
(`"the red cat on the car"`) becomes ONE plan on the server (`POST …/autolabel/plan/` and
`…/autoseg/plan/`, library `plan_prompt()`, CLI `--plan-only`) that both engines use:

```bash
python trainox_cli.py autolabel -p "NAME" --prompt "the red cat on the car" --plan-only     # no job, no credits
python trainox_cli.py autoseg   -p "NAME" --prompt "polyp" -y
python trainox_cli.py autolabel -p "NAME" --prompt "person without a helmet" --box-threshold 0.4 --text-threshold 0.3 -y
```

* **objects** (`vocabulary`, with synonyms) are what the open-vocabulary detector is asked for — it finds KINDS of
  objects, never a relation; colour and size words go into the detector phrase (`"red cat"`) AND are checked
  afterwards on the box (`attribute_notes`: "colour matched: 41 % of the pixels read as red");
* **relations** are applied AFTER detection by geometry on the worker, for this list only:
  `on` · `in / inside` · `next to / beside / near` · `left of` · `right of` · `above / over` · `below / under` ·
  `in front of` · `with / holding / wearing` · `without`. The subject box is kept when an object box satisfies the
  rule (for `without`: when none does); object boxes are never dropped; every suggestion carries
  `extra.rule = {relation, kept, why}` and `extra.dropped_nearby` (what the rule removed on that picture);
* anything else — `behind`, `between`, a pose or an action (`sleeping`, `riding`), a state (`broken`, `open`) — is
  listed in `unsupported` and in `warnings` BEFORE the job runs ("both are found; the relation is not checked");
* refusals: `prompt_empty` (400) · `prompt_unsupported` (422: no object left after the unsupported words, the body
  names them) · `bad_threshold` (400);
* permissive built-in zoo keys (`--model-key`): `builtin:pipeline:coco_det_auto_label` (D-FINE COCO boxes),
  `builtin:pipeline:prompt_label_owlv2` (OWLv2 Apache-2.0 open-vocabulary boxes), and
  `builtin:pipeline:prompt_seg_owlv2_sam21` (OWLv2 + SAM 2.1 Apache-2.0 box-to-mask outlines);
* `--text-threshold` / `--box-threshold` (0–1) are the open-vocabulary OWLv2 detector's thresholds; defaults apply when omitted.

### `approve` — turn suggestions into labels (`write`, free)

```bash
python trainox_cli.py approve -p "NAME" --above 0.8 [--kind label|segment] [--mode merge|replace] [-y]
```

**`--kind` must match what produced the queue**: `label` for `autolabel`
(default), `segment` for `autoseg`. Approving with the wrong kind reports an
empty queue — the command names the other queue when that happens.

### `export` / `backup` — get the data out

```bash
python trainox_cli.py export -p "NAME" -o DIR [--format yolo|yolo_seg|coco|voc|manifest|nifti_masks|dicom_seg] [--no-images] [--no-wait]
python trainox_cli.py backup -p "NAME" -o DIR [--no-images]
```

* `export` builds an archive on the server (`run` scope, no credits) and
  downloads it through a short-lived link
* `backup` does a comparable job locally and needs only `read`
* `--format yolo_seg` requires real masks unless `--boxes-as-polygons`
* `--format nifti_masks` and `--format dicom_seg` export the SERIES of a medical project as mask volumes (V102 P4):
  one NIfTI per class per series written with the import's own affine, or one DICOM Segmentation object per series
  with synthetic UIDs. The pictures are not in such an archive, `series.json` says what was written, and a series
  with no masks is skipped with its reason instead of failing the export.

### `download` — a trained model

```bash
python trainox_cli.py download -p "NAME" -o .                 # newest usable model (preserves server .safetensors filename)
python trainox_cli.py download -p "NAME" -m "Qr v2" -o DIR    # one of them, by name
python trainox_cli.py download --model-id 27 -o DIR           # by bare id, no -p
```

### `predict` — run a model over pictures (`run`)

Two lanes, told apart by the source. **One picture** is free and answers in
seconds (the model-try lane); **many pictures** is a job that holds credits
and writes three files.

```bash
# ONE picture — no credits, max 12 MB, drawn locally
python trainox_cli.py predict -p "NAME" -i photo.jpg [-m latest] [-c 0.4] [-o DIR]

# MANY pictures — SPENDS CREDITS. Exactly one source:
python trainox_cli.py predict -p "NAME" --dataset test -o ./out              # a dataset, by name or id
python trainox_cli.py predict -p "NAME" --all-images -o ./out                # every image in the project
python trainox_cli.py predict -p "NAME" --zip pictures.zip -o ./out           # a zip from your disk
python trainox_cli.py predict -p "NAME" --folder ./pictures -o ./out          # a folder; zipped here first
python trainox_cli.py predict -p "NAME" --video clip.mp4 --every 3 -o ./out   # a video: every 3rd frame (v94 W3)
python trainox_cli.py detect  -p "NAME" -i photo.jpg -o ./out                 # the PUBLIC API: POST /detect/, flat price per picture (v94 W4)
python trainox_cli.py detect  -p "NAME" --image-url https://…/photo.jpg --annotated
python trainox_cli.py predict -p "NAME" --dataset test -m "Qr v2" -c 0.3 --iou 0.5 --imgsz 960 --classes qr_code --outputs json,csv --max-credits 20 -y
python trainox_cli.py predict -p "NAME" --dataset test --no-wait              # start and leave
python trainox_cli.py predict -p "NAME" --dataset test --heatmaps -o ./out    # + heatmaps.zip: one "where was the model looking" overlay per picture (V102 P8)
```

`--heatmaps` (stills only, never video) adds one extra model pass per picture, billed as GPU time like the
rest of the run. The overlays are INDICATIVE, not proof: for detection models the map is class-agnostic
(Eigen-CAM over the backbone features — what the model responded to, not evidence for one class); for a
classification model it is Grad-CAM for the predicted class. A medical-segmentation model gets none: its
own output already is a per-pixel map. The job's summary carries `heatmaps.method` and the warning.

The batch lane prints the model, the image count, the credits it will **hold**
and your balance, then asks (`-y` skips the question; without a terminal and
without `-y` it refuses and exits 2). The charge is the real GPU time, settled
when the job ends; the hold is the ceiling. `--max-credits N` refuses before
starting when the hold would exceed N.

It writes three files into `-o`:

| file | what |
|---|---|
| `predict-<job>-results.json` | every detection: `class_id`, `class_name`, `conf`, `bbox_xyxy` (pixels), `bbox_norm` (0..1), `polygon` for segmentation models; plus a `summary` with per-class counts |
| `predict-<job>-annotated.zip` | the pictures with boxes drawn, one `annotated/<name>.jpg` per input |
| `predict-<job>-summary.csv` | one row per image: `file, image_id, width, height, detections, <one column per class>` |

A `--video` run writes three different files (a frame costs what an image costs; `--every N` visits every Nth frame and the hold is on those):

| file | contents |
|---|---|
| `predict-<job>-results.json` | one entry per visited frame: `frame`, `time` (seconds), `width`, `height`, `detections` as above; `video` (fps, frame_count, duration_seconds, frame_stride, codec) and a `summary` with `frames`, `chunks`, `resumed_from_chunk` |
| `predict-<job>-annotated.mp4` | the video with boxes drawn, H.264, same clock as the original (every 3rd frame → plays at fps/3) |
| `predict-<job>-per_second.csv` | one row per second: `second, time, frames, max_detections, <one column per class>` — the class columns are the MOST of that class seen in a single frame of that second, not a sum |

The worker processes a video in 30-second chunks it keeps on its own disk; a worker that is killed and comes back resumes from the last finished chunk and the run is charged once for every lease (`summary.resumed_from_chunk` says where it picked up).

`results.json` carries `"research_use_only": true`. The files stay on the
server for a limited time (default 7 days); after that `results` reports them
as expired and the run has to be repeated.

`--folder` and `--zip` upload through `POST /infer-inputs/` (files above 25 MB
take a presigned PUT and `finalize`); the archive must hold at most 5000
images, no nested zips, no paths that climb out. Video is refused for now.

### `detect` — the public API: one picture at a flat price (`run`, API keys only)

`POST /api/v1/detect/` is the door for programs: multipart `image` (or a public `image_url`), `project`,
optional `model`, `conf`, `classes`, `outputs=json[,zip]`. It answers 202 with a `job_id`, where to poll and
what was held; the price is `PUBLIC_API_CREDITS_PER_IMAGE` per picture, rounded up — not GPU seconds. The
results come from the same `GET /jobs/<id>/results/` as `predict`. Ten requests a minute per key; the 11th
is a 429 with `Retry-After`. The library call is `tx.detect(project_id, "photo.jpg", annotated=True)`;
the full reference is at `/guide/api/` (OpenAPI at `/api/v1/openapi.json`) and `tests/examples/08_detect.py`
goes through the whole cycle with nothing but `requests` and a key.

### `runs` and `results` — find a finished predict job and fetch it later (`read`)

```bash
python trainox_cli.py runs -p "NAME"              # every predict run, newest first (v94 W5)
python trainox_cli.py runs -p "NAME" -m latest    # only one model's runs
python trainox_cli.py results 702                 # the summary
python trainox_cli.py results 702 -o ./out        # and download the three files
```

`runs` prints each run's job id, state, what it counted (`3,766 frames · 5,515
detections`) and until when its files are kept. The library call is
`tx.predict_runs(project_id, artifact_id)` (`GET /api/v1/predict-runs/`).

**The same input twice (v94 W5).** When the same content (an upload is
identified by its sha256, not its row), the same model and the same settings
already ran and its files still exist, `predict` prints that job and its
`results` command and starts nothing (exit 0). `--run-again` pays for another
run. The library raises `TrainoxError` code `already_predicted` (its `detail`
carries `previous_run`) unless `run_again=True`. Every `predict_batch` call
sends an `Idempotency-Key` (pass `idempotency_key=` to choose it), so the
client's own retry after a timeout cannot start a second job.

Exits 1 while the job is still running (code `not_finished` — poll `status
--job 702` instead) and when the files have expired.

### `medical` — DICOM import, de-identified on the server (`write`; research use only)

```bash
python trainox_cli.py medical terms show   -p "NAME"                       # the terms text + whether you accepted them
python trainox_cli.py medical terms accept -p "NAME" -y                    # once per project (exit 6 if declined)
python trainox_cli.py medical import dicom -p "NAME" ./dicom_folder_or.zip [--dataset train] [--window lung|bone|soft_tissue|brain|auto] [--auto-release] [--wait] [-y]
python trainox_cli.py medical imports list    -p "NAME" [--status queued,running]
python trainox_cli.py medical imports show 12 -p "NAME"
python trainox_cli.py medical imports report 12 -p "NAME" [-o report.json]
python trainox_cli.py medical imports release 12 -p "NAME" [--include-flagged]
python trainox_cli.py medical imports cancel 12 -p "NAME"
```

* the project must be medical (`project modality`) and the terms accepted; `import` asks the
  attestation itself (`-y` answers it) and sends `confirm_deidentified=true` **per import**
* a folder is zipped here (every file — DICOM often has no extension); a `.zip` is sent as is
* **pre-flight is local**: file count, how many look like DICOM, and — when `pydicom` is installed
  on this machine — the header tags that will be dropped; then the server's estimate (pictures,
  credits, caps). Nothing is uploaded before you confirm
* the server keeps only a whitelist of technical tags (profile `ps3.15-basic+trainox`), hashes every
  UID with the project's salt, converts each slice to a lossless PNG, deletes the original, and
  **holds the pictures until you release them** — read `imports report` first (what was dropped,
  what was rejected and why, whether the burned-in-text check ran)
* `--wait` exit codes: `0` done · `2` partial (some files rejected — the report lists them by
  `file #n` and code) · `3` failed · `4` cancelled · `5` over a cap · `6` terms not accepted
* states: `queued → running → done | partial | failed | cancelled`; `show` prints `next_actions`
* pictures flagged for burned-in text are released only with `--include-flagged`
* the library: `tx.medical_import(project_id, path, confirm_deidentified=True)`, `tx.wait_for_medical_import`
  (or `tx.import_status("medical-<n>")` / `tx.wait_for_import`, the one door for every import kind),
  `tx.medical_import_report`, `tx.release_medical_import`, `tx.series(...)`, `tx.evaluation(artifact_id)`

### `pack` / `datasheet` — what a reviewer needs to believe a number (`read` / `write`)

```
python trainox_cli.py pack show 66 --json                 # the whole record of one trained model
python trainox_cli.py pack download 66 -o pack.zip        # pack.json + methods.md + citation.bib + datasheet
python trainox_cli.py pack verify 66                      # does the server still produce this pack? (exit 1 if not)
python trainox_cli.py pack verify 66 --file pack.json      # does the pack a reviewer holds still match?
python trainox_cli.py datasheet show 41 -p "NAME" [--markdown] [-o datasheet.md]
python trainox_cli.py datasheet set 41 -p "NAME" --set licence=CC-BY-4.0 --set source="our clinic, 2026"
```

A pack gathers what is already stored into one document: the dataset version with its membership and label hashes,
the split seed and the test-set fingerprint recorded at training, the training configuration and why training
ended, the metrics, the Health summary of that day, the library versions the run reported, a Methods paragraph, a
BibTeX entry, and a content hash over all of it with a permanent id. **It is byte-stable:** the same model always
produces the same bytes, which is what makes the hash worth anything, so there is no clock inside it. It never
describes a machine.

`pack verify` answers two different questions. Without a file it recomputes the version's hashes from the rows that
exist now, so **a label that was edited after the version was frozen shows up** (`recomputed.label_hash`). With a
file it also checks the document against its own hash (`self_hash`), which catches a number someone edited in the
zip — that check needs no server at all. Exit 1 when anything does not match; `--json` lists every check with what
it means.

A datasheet describes the dataset version: counts, classes, splits, picture sizes, where the pictures came from,
de-identification, preprocessing, known limitations taken from the Health report, and the hashes. The source,
licence and consent fields are the owner's to type (`datasheet set`); anything not typed prints as "not stated",
because a reader must never have to assume a licence. Both forms travel inside a version export
(`datasheet.md`, `datasheet.json`).

### `masks` — carry a mask along the slices of a volume (`run`, costs no credits)

```
python trainox_cli.py masks propagate 7 -p "NAME" --image 501 --class lesion --slices 8 [--direction both|forward|back]
python trainox_cli.py masks propagate 7 -p "NAME" --image 501 --class lesion --stop-iou 0.3 --wait
```

Draw ONE mask on one slice, then carry it to the neighbouring slices with the same SAM the studio's Smart Select
uses. It is a job: `--wait` prints one line per slice with the overlap that decided whether to go on, and
`trainox_cli.py wait JOB` does the same later. It charges nothing, so it is capped by count instead — one run at a
time per project, a maximum number of slices per run, and a daily ceiling per account (`too_many_slices`,
`propagate_in_flight`, `propagate_daily_limit`). Every mask it produces is a SUGGESTION marked `propagated`:
approve or reject each slice with `review`/`approve`, and until then it is left out of every volume in millimetres.

### `series` — the DICOM series of a medical project (`read` / `write`)

```bash
python trainox_cli.py series list   -p "NAME"
python trainox_cli.py series show 7 -p "NAME"            # geometry, window, the pictures in slice order
python trainox_cli.py series rename 7 -p "NAME" --label "Chest CT, soft tissue"
python trainox_cli.py series delete 7 -p "NAME" -y         # purges its pictures; irreversible
python trainox_cli.py series view 7 -p "NAME" --json       # V102 P4: geometry + three planes + every measurement
python trainox_cli.py series planes 7 -p "NAME"            # what the three-plane view can show, and why not when it cannot
python trainox_cli.py series plane 7 -p "NAME" --plane coronal --index 12 -o cut.png
python trainox_cli.py series crosshair 7 -p "NAME" --plane coronal --index 12 --x 100 --y 40
python trainox_cli.py series measure 7 -p "NAME" --json    # mm, mm², mm³ per class — null where the spacing is unknown
python trainox_cli.py series finding 7 -p "NAME" --class lesion --value yes
python trainox_cli.py series review 7 -p "NAME" --status approved

A volume's millimetres come from the spacing stored at import. Where it is unknown every millimetre field is null
and `missing` says so — nothing is ever computed from an assumed 1 mm. A mask volume leaves the service as
`export --format nifti-masks` (one file per class per series, written with the import's own affine) or
`--format dicom-seg` (one Segmentation object per series, synthetic UIDs, no reference to any source study).
```

**`series review --status rejected` is a real filter (V102.14.8).** The pictures of a Rejected series are
left out of the dataset export and a version's export, the training build of every task, the auto-label and
auto-segment "unlabelled" selection, the evaluation / test-split fingerprint, the reproducibility pack and
datasheet counts, and the "usable pictures" numbers. They are **not deleted, not moved and not billed**:
they stay in the gallery and the series viewer, marked (`usable: false` on the series row), and setting any
other state (`approved`, `needs_review`, or clearing it) brings them straight back with nothing to re-run.
"Needs review" and "Approved" change nothing.

Every door that applies the rule says so FIRST, in the same words and numbers — the answer carries
`rejected_series: {code: "excluded_rejected_series", message: "1 series (21 pictures) is Rejected and will
be left out.", usable, excluded, series, series_ids}`, or `null` when nothing is rejected. Read it before
you start work, and print it: a run that quietly covers fewer pictures than the operator expects is the one
surprise this rule exists to prevent. The training estimate already counts the pictures that will REALLY be
used, so the credit hold matches the run.

To use them anyway, for ONE run: `--include-rejected` on `train`, `export`, `autolabel`, `autoseg` and
`version create` (library: `include_rejected=True`; the API field has the same name). The decision is
recorded on the job payload, on the version and in the archive's `rejected_series.json`, so a
reproducibility pack says what was really in it — never retry a run blindly to "get more pictures".

### `source` — somewhere your pictures already live, connected read-only (V102 P10)

A data source is an S3-compatible bucket (AWS, MinIO, Arvan, R2 — GCS through its S3-interoperability
endpoint with an HMAC key) or a PACS speaking DICOMweb (QIDO/WADO, e.g. Orthanc). Trainox only ever READS
from it: the key you enter should itself be read-only. The secret comes from the ENVIRONMENT (never the
command line — `ps` and the shell history see argv), is sealed at rest on the server, and is never shown
again; every answer carries at most its last 4 characters. A source is scoped to ONE project and ONE
prefix, and every address is checked against private and metadata ranges before every use (SSRF).

```bash
TRAINOX_SOURCE_ACCESS_KEY=… TRAINOX_SOURCE_SECRET_KEY=… \
python trainox_cli.py source add "lab bucket" -p study --kind s3 \
       --endpoint https://s3.amazonaws.com --bucket scans --prefix 2026/     # scope: write
python trainox_cli.py source add "the PACS" -p study --kind dicomweb --url https://pacs.example.org/dicom-web
python trainox_cli.py source list -p study                 # or the bare: source -p study
python trainox_cli.py source test 3 -p study               # one real read-only call, answered in words
python trainox_cli.py source browse 3 -p study             # objects under the prefix / the PACS's studies
python trainox_cli.py source browse 3 -p study --study 1.2.840…             # that study's series
python trainox_cli.py source import 3 -p study --import-as dataset_zip --object datasets/labeled.zip
python trainox_cli.py source import 3 -p study -d train --import-as images --object 2026/a.jpg --object 2026/b.jpg
python trainox_cli.py source import 3 -p study -d slices --study 1.2… --series 1.3… --confirm-deidentified
python trainox_cli.py source recheck 3 -p study            # what is NEW since the last look
python trainox_cli.py source revoke 3 -p study
```

`source import` is a fetch JOB with steps (watch it like any job); what arrives is handed to the EXISTING
importer — DICOM goes through the medical import with its de-identification exactly as an upload would
(`--confirm-deidentified` records the same once-per-project statement), a labeled dataset ZIP goes through
the dataset import (validated against the project's task before any rows are created; `-d/--dataset` is
optional for `--import-as dataset_zip`, single `.zip` under `auto`, or 0-dataset projects where default
`train`/`val`/`test` splits are created automatically), and loose pictures land in the chosen split.
Checking runs on demand; scheduled sync is not enabled. Azure Blob has no S3 door on this
deployment — put an S3-compatible gateway in front of it (`source_kind_unsupported` says so).
Refusals: `host_not_allowed` (private/metadata address), `source_redirected` (redirects are never
followed), `source_too_large` / `too_many_objects` (the caps are on the limits page), `outside_prefix`,
`source_revoked`, `credentials_unreadable`, `invalid_dataset_zip`, `task_mismatch`.

### `worker` — the tokens a worker reserved for this account runs with (V102 P12; `account`, never an API key)

A worker token (`txw_…`) leases YOUR account's jobs and nothing else; it is minted in Settings or here
with a signed-in session — deliberately NOT reachable with an API key (creating a credential with a
credential is how one leak becomes permanent).

**The worker software is not distributed** (owner decision, V102.14.13): there is no download, no image
and no installer, and no command line to give a customer. A worker reserved for a customer's projects is
arranged by e-mail — the address is in the `contact` field of these answers, built by the server from one
setting — and the operator then connects it to one of these tokens. `--tier` is a LABEL: nothing reads it
when a job is handed out, priced or queued. The guide is `/guide/workers/`.

```bash
python trainox_cli.py worker tokens                        # each machine: state as a sentence, last seen
python trainox_cli.py worker token-create "lab-1" --tier medium   # the secret is shown ONCE and never stored
python trainox_cli.py worker token-revoke 3
python trainox_cli.py worker doctor                        # address → server → token → list, in the order they fail
```

### `eval report` — the held-out numbers of a model, for a paper (`read`)

```bash
python trainox_cli.py eval report -m 66                    # JSON summary: precision, recall, mAP50, mAP50-95, test-set fingerprint
python trainox_cli.py eval report -p "NAME" -m latest --csv -o eval.csv
python trainox_cli.py eval report -m 66 --cite             # one citation-style line ending with the research-use-only sentence
```

Exits 1 when the run has no held-out evaluation (train with a labelled test split first).

### `models eval` / `models thresholds` / `models errors` — the deep evaluation (V102 P8)

A model trained on a platform with P8 (and a labelled test split) carries MEASURED curves: per-class
precision/recall swept over every confidence, calibration (how often a prediction at confidence c was
right) with ECE, ROC-AUC where a negative count honestly exists (classification presence — detection has
no countable true negatives, so it reports PR + AP instead), and an F1-optimal threshold suggestion.
Every number travels with its denominator (`n_gt`, bin counts, test-set size).

```bash
python trainox_cli.py models eval 66                             # the per-class table: AP, ROC-AUC, ECE, suggested + stored
python trainox_cli.py models eval 66 --json                      # the full evaluation incl. curves points
python trainox_cli.py models thresholds 66                       # stored + suggested, as the picker reads them
python trainox_cli.py models thresholds-set 66 --suggested       # store the F1-optimal set  (scope: write)
python trainox_cli.py models thresholds-set 66 --set cat=0.4 --set dog=0.55
python trainox_cli.py models thresholds-set 66 --clear
python trainox_cli.py models errors 66 --class cat --kind fp     # the false alarms, as a saved list + gallery link
```

A STORED threshold is applied by Predict and the public `/detect/` per class (the request's `conf` stays
the floor for classes without one), so set it once and every door answers the same. `models errors` kinds:
`fp` (extra, duplicate, or poorly aligned box), `fn` (misses one), `loc` (finds it but draws it loosely) — the
answer is a P1 saved-list token whose `app_link` opens exactly those pictures in the gallery and studios.
Refusals: `no_curves`, `bad_class`, `bad_threshold`, `no_error_examples` — each says what to do next.

### What needs a browser, and what does not

Only DRAWING needs the studio: a person tracing a box or an outline by eye. Everything else about annotations
is scriptable: `labels add-box` / `labels add-polygon` write a label from coordinates, `labels set-class`
changes classes in bulk, `review approve` / `review reject` decide what a model suggested. To hand a picture to
a human, print its studio page and open it:

```bash
python trainox_cli.py label open 501            # → https://…/app/projects/7/datasets/3/label-gallery?image=501
python trainox_cli.py seg open 501 --open       # the masks studio, opened in the default browser
```

### `seg` — Smart Select (`SAM 2.1`) interactive segmentation (`run` / `read` / `write`)

Drive the exact same warm Apache-2.0 `SAM 2.1` Smart Select lane that powers Seg Studio. Previews and
refinements stay strictly draft-only (zero `Label` writes) until you explicitly commit with `seg assign`,
which preserves existing labels, increments `labels_version`, and never auto-approves:

```bash
python trainox_cli.py seg preview 501 -p "NAME" --point 0.42,0.43 --json                  # run: draft preview
python trainox_cli.py seg preview 501 --box 0.1,0.2,0.7,0.8 --point 0.5,0.5:neg --json    # run: box + negative point
python trainox_cli.py seg status 77 --wait --json                                         # read: poll status & polygons
python trainox_cli.py seg refine 77 --point 0.10,0.78:neg --json                          # run: stateful refinement
python trainox_cli.py seg assign 77 --class helmet -p "NAME" --create-class --json        # write: commit Label row(s)
python trainox_cli.py seg discard 77 --json                                               # write: cancel/discard draft
```

Not available to API keys at all, by the scope table: signing in, managing API keys,
the staff console, paid-storage settings, invoice requests, and "delete forever" (archive instead).

### `datasets` / `classes` / `images` / `labels` — the pages, scripted (`read` to look, `write` to change)

```bash
python trainox_cli.py datasets -p "NAME"                              # list
python trainox_cli.py datasets create -p "NAME" batch-2 --split train
python trainox_cli.py datasets clear -p "NAME" batch-2 -y             # empties it (pictures go to the archive)
python trainox_cli.py classes -p "NAME"                               # with label counts
python trainox_cli.py classes add -p "NAME" helmet --color "#22c55e"
python trainox_cli.py classes rename 12 hard-hat
python trainox_cli.py classes delete 12 13 -y                          # AND their labels
python trainox_cli.py images -p "NAME" -d batch-2 -n 50
python trainox_cli.py images -p "NAME" --has masks                   # boxes | masks | both | neither | empty (declared empty)
python trainox_cli.py images -p "NAME" --filter TOKEN                 # a saved list (a health finding's filter_token), in its order
python trainox_cli.py images counts -p "NAME" -d batch-2              # all · boxes · masks · both · neither · empty
python trainox_cli.py images filter-show TOKEN                        # what a saved list stands for; splits; "out of date?"
python trainox_cli.py images filter-create -p "NAME" --status needs_review   # mint a saved list (or --ids 1,2 / --series ID)
python trainox_cli.py images upload a.jpg b.jpg -p "NAME" -d batch-2  # single files; a folder: `upload`
python trainox_cli.py images delete 501 502 -y                         # val/test pictures: add --confirm-heldout
python trainox_cli.py images move 501 502 -p "NAME" --to batch-3       # across a held-out split: add --confirm
python trainox_cli.py images restore 501                               # back from the archive
python trainox_cli.py images archived -p "NAME"
python trainox_cli.py labels list 501                                  # the labels of one picture
python trainox_cli.py labels add-box 501 --class 12 --xywh 0.5 0.5 0.2 0.3
python trainox_cli.py labels add-polygon 501 --class 12 --points "0.1,0.1 0.5,0.1 0.5,0.6"
python trainox_cli.py labels update 9001 --class 13
python trainox_cli.py labels set-class --to 13 --from 12 -p "NAME" -d batch-2
python trainox_cli.py labels delete 9001 9002
```

* coordinates are fractions of the picture (0–1): `x_center y_center width height`; a polygon is a list of
  `x,y` points, at least three, and is stored as a label whose box is the polygon's bounds with the outline in
  `extra.polygons` — exactly what the Seg studio writes. On a whole-image `classification` project (`task_type="classification"`),
  every box/polygon `labels` write (`add-box`, `add-polygon`, `update`, `replace`, `set-class`, `import`), suggestion approval,
  interactive seg, track, slice-propagation, and blind-reader box write is refused with HTTP `409 task_mismatch` (0 rows
  written, 0 credits held) — use `images set-class` (`POST /api/v1/images/<id>/class-label/`) instead.
* every command takes `--json` and prints the same answer as JSON: stdout is exactly one JSON document, every
  human line (the preamble, "server reachable") goes to stderr, and a command that starts a job prints the queued
  job and does not wait (`--json` implies `--no-wait`); every `--help` ends with `scope:` and `example:`
* the library: `tx.datasets`, `create_dataset`, `clear_dataset`, `classes`, `create_class`, `rename_class`,
  `delete_class(es)`, `images`, `upload_image`, `delete_image(s)`, `move_images`, `restore_image(s)`,
  `labels`, `add_box`, `add_polygon`, `add_labels`, `update_label`, `delete_label`, `relabel`, `studio_url`

### `review` — what a model suggested (`write`)

```bash
python trainox_cli.py review -p "NAME" [--kind seg]                  # how many pictures wait
python trainox_cli.py review approve 501 502 -p "NAME" [--mode replace]
python trainox_cli.py review reject 503 -p "NAME"
python trainox_cli.py review edit 77 --class 12 --xywh 0.4 0.4 0.1 0.1   # fix a suggestion, then approve
```

`approve` (below) is the older bulk form: everything above a confidence. Library: `approve_image`, `reject_image`,
`reject_images`, `update_suggestion`, `review_queue`, `queue_counts`.

### `archive` — bring things back (`write`)

```bash
python trainox_cli.py archive restore-projects 5 6
python trainox_cli.py archive restore-images 501 502
python trainox_cli.py project show -p "NAME" --json                   # one project's counts, model, modality
python trainox_cli.py project scope -p "NAME" --kind auto_label --splits train   # how many pictures a run would touch
```

"Delete forever" is not available to API keys (see `project delete --help`). Library: `restore_projects`,
`restore_images`, `project`, `scope_preview`.

### `status` / `cancel` — jobs

```bash
python trainox_cli.py status                                  # recent
python trainox_cli.py status -p "NAME"                        # one project
python trainox_cli.py status --status failed --kind train     # filtered
python trainox_cli.py status --job 488 -f                     # watch one
python trainox_cli.py cancel 488 -y
```

* the first line of `status` is the server: `reachable (NN ms)` or `unreachable since <time> (N min)`
  (exit `7`). The time is remembered on this machine (`~/.trainox/outage.json`) until a command succeeds.
* the second line is `support contact: set` / `NOT set` (V102.14.14), from `GET /health/`'s
  `support_contact.available` — a BOOLEAN, never the address. "NOT set" is why a screen offers no e-mail
  line for a dedicated worker; the server's `TRAINOX_SUPPORT_EMAIL` is the one place it comes from.
* `--status`: `queued`, `running`, `succeeded`, `failed`, `canceled`, or
  `active` for anything unfinished
* `--kind`: `train`, `auto_label`, `auto_segment`, `predict`,
  `export_dataset`, `import_dataset`
* `models -p NAME --activate ID` chooses the project's active model (`none` clears it); `models -p NAME --upload
  model.safetensors` uploads external weights where staff uploads are enabled (`set_active_model`, `upload_model`); `runs --delete-input ID` removes an
  uploaded predict input; `import discard JOB` throws away a stopped zip import's kept archive
* cancelling returns credits held for the unused part; GPU time already spent
  is still charged

### `import status` — any import through one door (`read`)

```bash
python trainox_cli.py import status 512                 # a dataset / images zip import (a job id)
python trainox_cli.py import status medical-12          # a medical import
python trainox_cli.py import status medical-12 --watch  # follow it: exit 0 done, 3 failed / canceled
python trainox_cli.py import status medical-12 --json   # the raw row
```

* the same row the Activity page shows: `status`, `progress`, `message` ("Uploading 40%" is the
  browser's phase; on the server it reads "Converting n / N files"), `counters {unit: files, done, total,
  failed}`, `queue {position, ahead, eta_seconds}` while it waits for a slot, `next_actions[]`
  (report → release for a medical import), and `cancel_url` / `detail_url`
* imports run on an elastic pool: one thread per import up to a server ceiling, at most
  `TRAINOX_IMPORT_PER_USER_CAP` (3) of YOUR imports at once; beyond that yours wait in order, and
  `queue.position` tells you where. Nothing is lost by waiting; nothing is charged for waiting.
* library: `tx.import_status(id)` and `tx.wait_for_import(id, on_progress=...)` take the same ids

### `health` — is the dataset healthy before you spend credits? (`read`, free)

```bash
python trainox_cli.py health refresh -p helmets             # compute the report (small: at once; large: waits)
python trainox_cli.py health show -p helmets --json         # the last report, never recomputed
python trainox_cli.py health show -p helmets -d batch-2     # one dataset (it still sees copies / series in other splits)
```

* exit `0` = no HIGH finding, **`2` = at least one HIGH finding** (leakage across splits, zero-area boxes, no labels at
  all). A HIGH finding never blocks training — the exit code is for an agent's own decision.
* each finding: `{id, severity, check, count, unit, images, examples (≤ 20 image ids), explanation, fix, filter_token,
  images_path, filter_path, by_dataset, app_link}` — `count` is what the text names (`unit`: boxes / pairs / outlines /
  classes / labels / series / pictures) and `images` is the number of PICTURES the list opens ("166 boxes in 91
  pictures"); `by_dataset` is one row per split `{dataset_id, name, split, images, app_link}` and their `images` add up
  to the finding's; `GET <images_path>` lists exactly those pictures in order (the token expires after 14 days, error
  `filter_unavailable` after that); `GET <filter_path>` (= `/image-filters/<token>/`) says what the list is and
  whether it is `stale` (pictures or labels changed since the check). The report carries `scope`
  (`{kind: project | dataset, name, splits, images, text}`): a project report covers every split, a dataset report one.
* every picture row (`GET /images/`) carries `label_count`, `box_count` and `mask_count` (a mask = a label with
  outlines; a box = any other label — one rule for the badges, the filters and Health);
  `?has=boxes|masks|both|neither|empty` filters by it and `GET /images/counts/` gives the six numbers over the same
  list. A saved list goes into every studio URL as `?filter=<token>`; the studio then lists only it, in order.
* V114 — every picture row of `GET /images/` also carries `class_ids` (the DISTINCT class ids of its labels, boxes and
  masks alike, ascending, at most 12) and `class_ids_more` (how many more distinct classes it has; 0 when none), both
  computed in ONE query per page. A route that does not compute them (the picture detail
  `GET /images/<id>/`) answers `null` for both, never `[]` — `null` means "not computed here", `[]` means "no labels".
  To draw a gallery you need no label request at all; `GET /class-labels/?project=` gives the names and colours once.
* `stale: true` = pictures or labels changed after the report; run `health refresh`. `not_checked` lists what the
  check cannot see (near-duplicates: no perceptual hash is stored).
* library: `tx.dataset_health(project_id, dataset_id=None)`, `tx.dataset_health_refresh(project_id, wait=True)`

### `split` — an automatic train / valid / test split (`read` to preview, `write` to apply / undo; free)

```bash
python trainox_cli.py split preview -p helmets --ratio 70/20/10 --seed 7   # the plan; changes nothing
python trainox_cli.py split apply -p helmets --ratio 70/20/10 --seed 7 -y  # apply exactly that plan (by its token)
python trainox_cli.py split apply -p helmets --keep-test -y                # keep the test split frozen, split the rest
python trainox_cli.py split undo -p helmets                                # within 7 days
```

* only labeled pictures (`--include-negatives` adds pictures marked empty; unlabeled ones never move); a series or an
  exact copy group always stays in ONE split; classes are balanced best-effort and a class that cannot reach valid /
  test is named in a warning. Same pictures + same seed = the same split (the seed defaults to the project id).
* rows only: pictures move between the project's split datasets (missing `valid` / `test` datasets are created);
  no file is copied or deleted. A non-empty test split is refused unless `--keep-test` or `--confirm-replace-test`.
* apply prints the new **test fingerprint**; the evaluation report shows the last split's seed, ratio and fingerprint.
* library: `tx.split_preview(...)`, `tx.split_apply(project_id, token, ...)`, `tx.split_undo(project_id)`, `tx.split_state(project_id)`

### `version` — dataset versions: what a model was trained on, frozen (`read` / `write`; export `run`)

```bash
python trainox_cli.py version create -p helmets --name "after review"   # freeze pictures + labels (or get the identical latest back)
python trainox_cli.py version list -p helmets
python trainox_cli.py version show -p helmets v3 --json                  # split table, classes, missing pictures, diff vs v2
python trainox_cli.py train -p helmets --version v3 -y                   # train on exactly v3
python trainox_cli.py version export -p helmets v3 --format coco -o ./out   # byte-reproducible archive named …-v3-coco.zip
```

* a version holds the labeled pictures with their split and their labels AS THEY WERE; later edits never change it.
  `train` without `--version` freezes the current pictures as a version automatically (or reuses the identical latest),
  so every model says "trained on vN (images, classes, split seed)".
* deleting pictures is never blocked by a version; the version then reports "K images no longer available" and a
  train on it is refused with `version_images_missing` (restore them, or create a new version).
* at most 50 versions per project (`TRAINOX_DATASET_VERSIONS_MAX`); `data.yaml` and COCO `info` carry
  `trainox_version` + `dataset_version`.
* library: `tx.versions(p)`, `tx.create_version(p, name)`, `tx.version(p, id)`, `tx.compare_versions(p, a, b)`,
  `tx.resolve_version(p, "v3")`, `tx.train(p, …, dataset_version_id=id)`, `tx.export_dataset(p, fmt, dataset_version_id=id)`

### `models compare` — which model should I use? (`read`, free)

```bash
python trainox_cli.py models compare 12 13 14 -p helmets           # 2–5 models side by side
python trainox_cli.py models compare 12 13 -p helmets --json        # the document
python trainox_cli.py models compare 12 13 -p helmets --csv > cmp.csv
```

* provenance (epochs asked / done and why it ended, image size, dataset version, augmentation, patience), val AND test
  scores, a per-class table, training time, credits spent, size.
* **ranked only when comparable**: same test pictures (stored test fingerprints equal) and the same class list;
  otherwise `banner` says why and `best` is null — every number is still there. `best` follows the written `rule`
  (highest test mAP50-95; tie → smaller model; then newer). A model without a test split says "No held-out evaluation".
* library: `tx.compare_models(project_id, [12, 13])`, `tx.compare_models_csv(...)`

### `video` — a clip: import it, follow one object through it, export what you get (`write`; reads are `read`)

```bash
python trainox_cli.py video import clip.mp4 -p site --every-n 5 --wait
python trainox_cli.py video tracks 7 -p site
python trainox_cli.py video draw 7 -p site --frame 0 --class van --box 0.4,0.5,0.2,0.3
python trainox_cli.py video draw 7 -p site --frame 40 --class van --box 0.8,0.5,0.2,0.3 --track 1
python trainox_cli.py video fill 7 -p site --track 1
python trainox_cli.py video export 7 -p site -o tracks.zip
python trainox_cli.py video untrack 7 -p site --track 1 --guesses-only
python trainox_cli.py video predicted 702
```

* `video import` works in ANY project and asks for no de-identification attestation. DICOM, NIfTI and slides
  still need a medical project — they carry patient data; a clip of a conveyor belt does not, and asking
  about it teaches people to click past the question where it matters.
* the frames are STAGED: they enter the dataset when the import is released (`--auto-release` skips the
  report step). A clip sampled every 5th frame has frames numbered 0, 5, 10 … — the SOURCE video's numbers.
* `video draw` without `--track` starts a new object and tells you its number; with `--track` it says "this
  is that one again". Drawing on a frame where that object already is MOVES it rather than doubling it.
* `video fill` writes the straight line between the frames you drew. Every filled box is marked a guess,
  never overwrites one you drew, and is recomputed if you move a keyframe. The answer's `needs_a_look` names
  the gaps where the object moved further than its own width — measured, and the only ones worth opening.
* `video export` gives per-frame YOLO plus `tracks.json`. The YOLO line has no track number in it (a trainer
  would refuse the file); the JSON is what carries which box is which object, and marks the guesses.
  `--no-guesses` keeps them out of the YOLO files and still lists them in the JSON.
* `video predicted <JOB>` reads a finished VIDEO prediction as objects rather than loose boxes, computed on
  the way out from the run's own detections and never stored. `--iou` and `--skip` are yours to move.
  Nothing it returns is a label.
* library: `tx.tracks(p, s)`, `tx.draw_keyframe(p, s, frame=…, cls=…, box=…)`, `tx.fill_track(p, s, t)`,
  `tx.clear_track(p, s, t)`, `tx.download_tracks(p, s, "tracks.zip")`, `tx.predicted_tracks(job)`

### `train --task segmentation-medical` / `--task classification` — the two torch tasks (V102 P7; `run`)

```bash
python trainox_cli.py upload ./scans-by-class -p "Chest" -y        # folder-per-class → one class per picture
python trainox_cli.py images set-class 410 -p "Chest" --class consolidation   # or label in the studio (digits 1-9)
python trainox_cli.py estimate -p "Chest" --task classification --imgsz 128
python trainox_cli.py train    -p "Chest" --task classification -e 40 --imgsz 128 -y
python trainox_cli.py train    -p "Liver" --task segmentation-medical -e 25 --imgsz 256 -y
python trainox_cli.py predict  -p "Liver" --dataset test -m latest -y          # a complete series → volume_masks.zip
```

* the one line that picks the task: **Boxes → detection · Precise outlines / volumes → medical
  segmentation · One label per picture → classification.**
* `segmentation-medical` (`Research Use Only` — never for clinical diagnosis): `fast` (`UNet2D`, `MIT`, zero external pretraining) stays default after our 2D/2.5D benchmark gate; `balanced` (`ResNet34-UNet`, `BSD-3-Clause` ImageNet-1k encoder with deterministic 1/3/5-channel `conv1` adaptation) is recommended for `2.5D` multi-slice series. Measured as Dice / IoU / HD95 per class on the test split with validation-locked thresholds (`threshold_source=val_locked`) — HD95 names its unit (mm when the import recorded spacing, px otherwise). **A series must sit wholly inside one split** (`series_split_leak` refuses the run and names the series; missing validation series refuses with `medical_val_series_missing`); 2.5D prediction builds real series-isolated `(z-1,z,z+1)` / `(z-2..z+2)` neighbor stacks and predicting over a COMPLETE series adds `volume_masks.zip` (one NIfTI per series using the stored 4x4 `Series.affine`, or labeled `identity_fallback` when none was stored). See `/guide/integrity-changelog/`.
* `classification` trains on IMAGE-LEVEL labels (`Image.meta`, set by `images set-class`, the studio's `One label per picture` toolbar mode + `ClassifyBar`, or a folder-per-class zip). `fast` (`MobileNetV3-Large`, `BSD-3-Clause`, default) is phone-eligible (`--profile phone_pwa` produces an `8.47 MB < 10 MB` FP16 ONNX with `1.0000` Top-1 parity); `balanced` (`ConvNeXt-Tiny`, `BSD-3-Clause`) maximizes small-dataset accuracy; `--arch scratch_cnn` (`MIT`) keeps zero external pretraining. Metrics: accuracy, per-class P/R/F1, confusion, ROC-AUC; every prediction carries `probs`.
* All 4 tasks persist zero-pickle `.safetensors` (`trainox-safetensors/1`), support row-by-row fine-tuning by class name (`--from latest|<id>`), and export ONNX via `models export <ID> --format onnx [--profile standard_onnx|phone_pwa]` with profile-suffixed filenames (`...-desktop-fp32.onnx` / `...-phone-fp16.onnx`), `sidecar.json` (`trainox-export-sidecar/2`), `LICENSE_NOTICE.txt`, and `THIRD_PARTY_LICENSES.txt` (pre-V131B legacy P7 `.pt` dicts return `export_not_supported_for_task`). See `/guide/models-and-licenses/` for the complete permissive model catalog.
* **Project task-boundary enforcement (`409 task_mismatch`, 0 credits held, 0 `Label`/`Image`/`Dataset` rows written, 0 jobs created):**
  * **Pre-import dataset ZIP validation (direct `import-dataset`, chunked `complete`, and S3 `source import`):** YOLO box/polygon archives are refused on `classification` projects (general or medical); folder-per-class classification archives are refused on non-classification projects (`detect`, `segment`, `segmentation-medical`); 2D YOLO box-only archives are refused on `segmentation-medical` projects (and accepted with a non-blocking `task_warning` on 2D `segment` Outlines projects). 2D medical `detect` projects (such as `dermatology`, `ophthalmology`, or `radiology` X-ray boxes) succeed once de-identification consent is confirmed.
  * **Whole-image classification projects (`task_type="classification"`, whether `modality="general"` OR medical such as `radiology` X-ray classification):** accept ONLY `--task classification` and whole-image class labels (`POST /api/v1/images/<id>/class-label/` / `images set-class`); EVERY box/polygon write or job (`POST /labels/`, `PUT/PATCH /labels/<id>/`, `POST /labels/bulk-create/`, `POST /labels/bulk-relabel/`, `auto-label-suggestions` approvals, `auto-seg-suggestions` approvals, `interactive-seg-requests` create & assign-label, `autoseg`, `autolabel`, `autoseg/plan`, `autolabel/plan`, `import-coco`, `series/.../tracks/`, `tracks/.../fill/`, `series/.../propagate/`, `readers/.../adjudicate/`, and `reader-labels` writes) returns HTTP `409 task_mismatch`. `models export --profile phone_pwa` is enabled ONLY on non-medical `mobilenet_v3_large` (medical models and all other arches return `409 export_profile_not_eligible`).
  * **Non-classification medical projects (`modality != "general"`, e.g., `radiology`, `pathology`, `dermatology`, `ultrasound`, etc. — Research Use Only):** allow `--task detect` (2D X-ray / WSI boxes), `--task segment` (2D outlines when masks exist), `--task segmentation-medical` (2D/2.5D slice volumes when `Series` rows exist via `task_blockers()` / `series_split_guard()`), and `--task classification` only when images carry `meta.class_label_id`. Omitted `--task` defaults to `segmentation-medical` when `Series` rows exist (e.g., `Sample · synthetic slices`), else `detect`. `modality` enforces RUO framing, anatomical flips-off default, de-identification consent, and blocks `models export --profile phone_pwa` (`409 export_profile_not_eligible`; `standard_onnx` only) on ALL medical models.
  * **Non-classification general projects (`modality="general"`):** accept `detect` and `segment` (plus `classification` only when images carry `meta.class_label_id`), and refuse `segmentation-medical` with `409 task_mismatch`. `models export --profile phone_pwa` is enabled ONLY on `D-FINE-Nano` (`fast`).
* billing is the same gpu-seconds engine as every train; the ESTIMATE uses measured per-task multipliers
  (V102 §7) and the invoice is the measured seconds, as always.
* library: `tx.set_image_class(img, cls)`, `tx.train(project, task="segmentation-medical", ...)`; the
  rest is the ordinary train / predict surface.

### `readers` — several people label the SAME pictures blind; the disagreement becomes a report (`read`; writes are `write`)

```bash
python trainox_cli.py readers -p mri                                      # the sets (bare noun = list)
python trainox_cli.py readers create -p mri --name "study 1" --dataset train --reader 12 --reader 15
python trainox_cli.py readers open 3 -p mri                               # MY seat: studio link + assignment id
python trainox_cli.py readers consent 7 -p mri                            # the research-use terms, per seat
python trainox_cli.py readers mark 7 -p mri --image 410 --class lesion --box 0.4,0.5,0.2,0.3
python trainox_cli.py readers done 7 -p mri --image 410                   # a picture with no finding is still finishable
python trainox_cli.py readers close 3 -p mri                              # freeze; the report opens
python trainox_cli.py readers report 3 -p mri                             # kappa + words, per-pair stats, ranking
python trainox_cli.py readers image 3 -p mri --image 410                  # every reader's boxes, side by side
python trainox_cli.py readers adjudicate 3 -p mri --image 410 --from-reader 1
python trainox_cli.py readers promote-test 3 -p mri --dataset test --confirm
```

* BLINDNESS IS THE SERVER'S: a reader reads and writes only through their OWN assignment id
  (`not_your_assignment` otherwise), the report answers `set_still_open` until the set is closed, and a
  reader's labels live in their own table — training, export and Health never see them.
* a VIEWER-role member can hold a seat: the seat is the permission. Creating and closing a set is
  owner/admin; adjudicating writes ordinary labels (editor and up).
* the agreement numbers: Cohen's kappa (two readers) / Fleiss' (3+) on per-image class presence, greedy
  one-to-one IoU matching at ≥ 0.5 for boxes (detection F1 + mean matched IoU), Dice of rasterised outlines
  for masks. "No variance" returns `null`, never 1.0. `--csv FILE` saves the ranking (RUO line on medical).
* `adjudicate --from-reader N` REPLACES the picture's ordinary labels with reader N's (marked
  `gold_from_reader` in `extra`); `--waive` records "no gold needed". When nothing is left the set is `done`.
* `promote-test` moves the gold pictures into a split with the SAME held-out confirm a bulk move has.
* library: `tx.reader_sets(p)`, `tx.create_reader_set(p, name, ds, readers)`, `tx.open_reader_set(p, s)`,
  `tx.reader_consent(p, a)`, `tx.add_reader_label(a, img, cls, x, y, w, h)`, `tx.reader_done(p, a, img)`,
  `tx.close_reader_set(p, s)`, `tx.reader_report(p, s)`, `tx.reader_set_image(p, s, img)`,
  `tx.reader_adjudicate(p, s, img, from_reader=…)`, `tx.reader_promote_test(p, s, ds, confirm=True)`

### `search` — find pictures by meaning (`read`; `search embed` is `run`, no credits)

```bash
python trainox_cli.py search status -p helmets
python trainox_cli.py search embed -p helmets --wait
python trainox_cli.py search like 501 -p helmets --limit 20
python trainox_cli.py search text "a ruler" -p helmets
python trainox_cli.py search duplicates -p helmets
python trainox_cli.py search duplicates -p helmets --threshold 0.98
python trainox_cli.py search diverse -p helmets -n 50 --unlabeled
```

* nothing works until the pictures are embedded. `search status` says how many are; every other verb refuses
  with `not_embedded` and the number. `search embed` is a JOB, costs no credits, and does ONLY the pictures
  that have no vector — run it again after an upload and it does the new ones. One run at a time per project
  (`embed_in_flight`), `TRAINOX_EMBED_DAILY_RUNS` a day (`embed_daily_limit`).
* `search text` the FIRST time a phrase is used answers `{"pending": true, "job": …}`: the words have to be
  turned into a vector by the same model, which needs a worker for about a second. Ask again after the job and
  it is instant, for that account, for ever.
* a score only means something NEXT TO OTHER SCORES FROM THE SAME QUERY. CLIP's text numbers all sit around
  0.20-0.35, so what comes back is what scored at least `0.85` of the best one, not everything above some
  absolute line — otherwise a text search answers "all of them". `--relative 0.75` widens it to the long tail,
  `--relative 0` gives the raw ranking, and the answer prints the cut it used (`cut_at`).
* `search duplicates` groups pictures the model cannot tell apart — consecutive video frames and two
  photographs from almost the same place included. That is what the split must keep together, and it is NOT a
  byte-for-byte copy. When the answer says `crowded: true` the dataset's pictures all share a composition and
  the threshold is the knob, not the data.
* `search diverse -n 50 --unlabeled` is what to label first: each picture as unlike the ones already chosen as
  possible, which teaches a model more than the first 50 in upload order.
* the vectors never leave the account: no command and no API route returns one, and the database deletes a
  vector in the same statement that deletes its picture.
* the model is CLIP ViT-B/32 (MIT); `search status --json` carries the licence and what counts as a duplicate.
* library: `tx.embeddings(p)`, `tx.embed_project(p)`, `tx.search_images(p, text=…|like=…)`,
  `tx.duplicate_images(p)`, `tx.diverse_images(p, n=50)`, `tx.embedding_models()`

### `models capabilities` / `models rights` — permissive catalog & model attribution (`read`, `read`; no credits)

```bash
python trainox_cli.py models capabilities
python trainox_cli.py models capabilities --task detect --json
python trainox_cli.py models rights 66
python trainox_cli.py models rights 66 --notice
python trainox_cli.py models rights 66 --include-ort-web --json
```

* `models capabilities` reads the approved 100% permissive model catalog (`Apache-2.0`, `BSD-3-Clause`, `MIT` ONLY; zero Objects365 pretraining) across all 7 capabilities (`detect`, `segment`, `classification`, `segmentation-medical`, `interactive_segment`, `open_vocab_detect`, `semantic_search`), including per-action rights (`hosted_train`, `hosted_infer`, `download`, `onnx_export`, `phone_demo`, `commercial_embed`, `publication`).
* `models rights <MODEL>` returns the truthful rights record, deterministic `LICENSE_NOTICE.txt` (`--notice`), verbatim third-party SPDX license texts, and `trainox-export-sidecar/2` license block for one model artifact. Pre-cutover `legacy_pt` rows always report `commercial_use_allowed: false` and `permissive: false`.
* library: `tx.model_capabilities(task=None)`, `tx.model_rights(model_id, include_ort_web=False)`

### `models formats` / `models exports` / `models export` — take the model out of Trainox (`read`, `read`, `run`; no credits)

```bash
python trainox_cli.py models formats
python trainox_cli.py models export 66 --format onnx --wait
python trainox_cli.py models export 66 --format tensorrt --imgsz 960
python trainox_cli.py models exports 66
python trainox_cli.py models exports 66 --json
```

* four formats: `onnx` (portable), `tensorrt` (an engine), `coreml` (iOS / macOS), `tflite` (Android, embedded).
  `models formats` prints, per format, what must be installed on a worker, the exact `pip` line, **whose licence
  the runtime is under**, and a usage snippet. All active Trainox permissive models use Apache-2.0, BSD-3-Clause, or
  MIT licenses and ship `LICENSE_NOTICE.txt` attribution; Trainox adds no copyleft restriction.
* an export is a JOB (`queued → running → succeeded | failed`) with four steps and `Idempotency-Key`. It costs no
  credits, so it is capped by COUNT instead, per person: the same export twice at once is refused
  (`export_in_flight`, 409, carries the job id), `MODEL_EXPORT_MAX_RUNNING_PER_USER` run with
  `MODEL_EXPORT_MAX_QUEUED_PER_USER` waiting (`export_active_limit`, 429), `MODEL_EXPORT_MAX_NEW_PER_DAY` new ones a day
  (`export_daily_limit`, 429, carries used, limit, retry_after, retry_at).
* asking again for a file that exists answers 200 with `reused: true`, the file and `ready_until`, and creates no job;
  branch on `reused`, not on the status code alone. It never counts against a limit.
* a file is kept `MODEL_EXPORT_FILE_TTL_HOURS` (default 48); after that the row says `expired: true`, the download
  answers 410 `export_expired`, and exporting again is free. A failed export charges nothing and does not count.
* only the formats the server OFFERS can be exported (`models formats` says which; today ONNX). Any other one is
  refused before a job exists with `export_format_unavailable`, the reason and the command to convert it yourself
  (V104.10 — a TensorRT job used to be queued and sit at 0 % for ever).
* before the file is stored the worker runs BOTH models on up to five of the model's OWN pictures (its test split
  first; synthetic ones only when the project has none), one at a time at the size it was traced at, compares the
  raw head outputs element by element and matches every detection box for box (same class, IoU ≥ 0.9, confidence
  within 0.05). Over the tolerance, or different detections, and the export is thrown away (`sanity_failed`).
  Measured on our permissive D-FINE detector: outputs match PyTorch within strict sanity tolerance under pure
  `onnxruntime` with zero NMS post-processing required.
* `models export --wait` shows the step, the seconds it has taken and the age of the last heartbeat; a queued job
  says WHY it waits (with its code); silence over TRAINOX_NO_SIGNAL_SECONDS (45) is reported as possibly stuck with
  the cancel command. Ctrl+C stops WATCHING, never the job. `download --model-id <FILE-ID>` saves the sidecar next
  to the file.
* `models exports` says, per export, whether anybody has actually checked it. Some formats cannot be loaded back
  by the worker that wrote them (a Core ML package on a Linux worker, an engine built for another card): that is
  not a failed conversion, so the file is delivered with `checked: false` and the reason. Test it on the machine
  it is for before you rely on it.
* a finished export is easy to reach: each row of `models` carries `exports` (one per format: `state` ready or expired,
  `ready_until`, `download_url`, `sidecar_url`), `GET /jobs/<id>/` carries the same under `export_file`, and the notification
  (`model_export_ready`) carries it under `export`, read at that moment, so it cannot point at a file that has gone. A file
  stored before dates were recorded says `no_end_date: true`; it can still be downloaded and reused.
* the limits apply to staff and superusers too: nobody is exempt.
* an exported file is **not a model this platform runs**: it cannot be fine-tuned, Predict does not load it, and
  it is absent from every model picker and from `models` (`not_a_runnable_model` if something asks for it anyway, for
  example `--activate`). Asking to export it again is refused with `export_not_a_model`, 409, which carries
  `source_model_id`. A failed row of `models exports` carries `next_step`. Its sidecar JSON,
  stored next to it, carries the class names IN INDEX ORDER, the picture size, the preprocessing the converted
  model does NOT apply, the thresholds, the sanity numbers and both licences.
* a format whose libraries are missing on the worker fails with `dependency_missing` and the pip line. Nothing is
  installed on your behalf.
* library: `tx.export_formats()`, `tx.export_model(66, fmt="onnx")`, `tx.model_exports(66)`

### `active` — label the right pictures next, find your own labeling mistakes (`run`: it predicts and spends)

```bash
python trainox_cli.py active next -p helmets -m latest --limit 50 -y --wait            # unlabeled pictures, least sure first
python trainox_cli.py active mistakes -p helmets -m latest --splits val,test -y --wait  # your labels vs a confident model
python trainox_cli.py active show 12 -p helmets --json
python trainox_cli.py active dismiss 12 -p helmets --image 501 --kind class_mismatch --label 77   # keep my label (write)
```

* the GPU work is an ordinary predict over the scoped pictures, billed with the predict estimate (shown before it
  starts; `-y` in a script). The same model + settings on unchanged data returns the existing check (nothing spent).
* V102.14.26: ONE check of a kind per model at a time. While one is queued or running a second start is refused (`already_running`, 409, with `run_id`, `job_id` and `app_link`), whatever its settings. A running check carries `live` (`done`, `total`, `per_second`, `eta_seconds`; speed and time are null until a picture is done), and `GET /projects/<id>/active/?model_id=&kind=next|mistakes` narrows the list to one model and one kind.
* each item: `image_id`, `reason` ("low confidence 0.31", "classes disagree: cat 0.42 vs dog 0.39"; for mistakes
  `kind` = class_mismatch | missing_label | extra_label with both boxes), `images_path` = the gallery filter in that
  order, `stale` when labels changed since. Thresholds: confident ≥ 0.7, same object at overlap ≥ 0.5.
* nothing is changed automatically — these are suggestions from a model that can be wrong. Fix a label with the
  `labels` commands; "keep my label" = `active dismiss` / `tx.active_dismiss(...)` (hides that one suggestion).
* library: `tx.active_estimate`, `tx.active_start(p, model_id, "next"|"mistakes")`, `tx.active_run`, `tx.active_wait`

### `review list` / `review mark` — label status: needs_review → approved / rejected (`read`; `write` to mark)

```bash
python trainox_cli.py review list -p helmets                       # the queue + "N of M reviewed"
python trainox_cli.py review mark 501 502 -p helmets --as approved
python trainox_cli.py review mark 503 -p helmets --as rejected --comment "the box misses the left wing"
python trainox_cli.py review mark -p scans --as approved --series 77   # every slice of a series
python trainox_cli.py review history 503                           # who changed it, when, from → to
```

* unlabeled / labeled are derived from the labels; needs_review / approved / rejected are set by a person. Any label
  change of an approved or rejected picture sends it back to needs_review (history row by the system).
* approving a picture with no label records it as a declared negative; `--as labeled` clears the explicit status.
* at most 5 000 ids per call; another project's ids are counted (`not_in_project`) and never touched.
* `review approve` / `review reject` (without `mark`) are the v82 MODEL-SUGGESTION review, unchanged.
* training: `POST …/train/` with `"approved_only": true` trains on approved pictures only (refused when none).
* label writes may send `X-Labels-Version` (from `X-Labels-Version` on GET /labels/?image=); an older number →
  409 `label_conflict`, nothing written.
* one id goes through `PATCH /images/<id>/status/`, several through `POST /projects/<id>/review/status/`.
* library: `tx.label_review_queue(p)`, `tx.set_label_status(p, ids, "approved")`, `tx.set_image_status(id, "approved")`,
  `tx.label_status_history(image_id)`

### `members`, `invites` — several people in one project (`read`; `write` to invite, change or accept)

```bash
python trainox_cli.py members list -p helmets                      # who is in it, in which role; your own role
python trainox_cli.py members invite ada@example.com --role editor -p helmets   # prints the one-time link
python trainox_cli.py members role 42 --role viewer -p helmets
python trainox_cli.py members role 42 --role admin --confirm-admin -p helmets   # the OWNER only; read `roles` first
python trainox_cli.py members spending 42 --on --monthly-cap 200 -p helmets     # the OWNER only: may they spend?
python trainox_cli.py allowance show -p helmets                                  # a MEMBER: what the owner allows me (V101.2)
python trainox_cli.py spending request -p helmets --cap 500 --message "for the cat model"   # ask the owner
python trainox_cli.py spending requests -p helmets                               # the owner / admins: who asked for what
python trainox_cli.py spending approve 7 -p helmets --cap 300                    # the OWNER answers (or: decline 7 --note …)
python trainox_cli.py roles                                        # what each role may do, in words
python trainox_cli.py audit list -p helmets --group data           # the activity log: who did what
python trainox_cli.py audit trace 981 -p helmets                   # who gave that person their role
python trainox_cli.py members remove 42 -p helmets                 # effective on their next request
python trainox_cli.py members sharing -p helmets --viewer-can-export on
python trainox_cli.py members transfer --to 42 -p helmets --yes    # to an admin; moves when they accept
python trainox_cli.py invites list                                 # invitations to YOUR address
python trainox_cli.py invites accept 12                            # --accept-terms for a medical project
python trainox_cli.py invites decline 12
```

* roles: **owner** (one; pays, deletes, transfers) · **admin** (members, settings, delete / move pictures, split,
  versions) · **editor** (label, review, import, train, export) · **viewer** (read; export only when the owner turns
  on `viewer_can_export`). A role that lacks the action → 403 `role_forbidden` with your role and what is needed.
  A project you are not in → 404, never 403.
* only the OWNER grants, takes back or removes the admin role (403 `admin_grant_owner_only`, written to the activity
  log); making someone admin needs `confirm_admin: true` (`--confirm-admin`; 400 `confirmation_required` lists what an
  admin can do). An admin manages editors and viewers only.
* paid work a member starts is billed to the OWNER and needs THAT member's spending switch (owner only; off by
  default — being admin does not include it; 403 `spending_not_allowed`), under their monthly and overall limits (402
  `credit_cap_reached`, nothing held). The job shows `started_by`; the ledger row carries the id and the name.
* deleting pictures as an admin puts them in the owner's trash (restorable); purging, deleting a used class and
  deleting the project are the owner's.
* invites: only the invited address can accept, once, within 7 days; a wrong / used / expired / revoked link is the
  same 404 `invite_not_found`; at most 20 open per project (429 `too_many_invites`). The answer is identical whether or
  not the address has an account. Medical projects invite as viewer and every member accepts the research-use-only
  terms for themselves (`terms_required`).
* addresses in full only for owner and admins; others see them masked. `audit list` is the project's activity log —
  members, data, jobs (with credits), models, settings and refused attempts, append-only; owner / admin see everyone's,
  an editor or viewer their own. `audit trace EVENT` shows the chain of grants behind an event.
* an API key gets the key's scope AND the person's role: a write key of a viewer still cannot label.
* library: `tx.members(p)`, `tx.invite_member(p, email, role)`, `tx.set_member_role`, `tx.remove_member`,
* **V101.2 — the allowance a member sees.** `GET /api/v1/projects/<id>/my-allowance/` → `{role, can_spend,
  cap_credits_per_period, period: "month", period_start, resets_at, resets_on, used_in_period, remaining,
  owner_has_set_cap, pending_request, message}` — computed from the ledger (`started_by` rows), so a failed or canceled
  run gives its hold back; never the owner's balance. Every estimate (train, predict, scope-preview, active, medical
  import) carries `allowance: {this_job_estimate, remaining_before, remaining_after, within_allowance, reason, text}` for
  a non-owner (null for the owner). Refusals carry the numbers: `credit_cap_reached` {limit, used, remaining, needed,
  resets_at, next_actions}, `spending_not_allowed` {owner.display_name, next_action: "request_spending_access"},
  `owner_balance_insufficient` (the owner is short — no number). A member asks with `POST …/spending-requests/ {kind:
  access|cap, requested_cap, message}` (one open per member, 409 `spending_request_open`); the owner answers with
  `POST …/spending-requests/<id>/approve/ {monthly_cap, note}` or `…/decline/ {note}`; `…/withdraw/` takes it back.
  Library: `tx.allowance(pid)`, `tx.request_spending(pid, kind=…, requested_cap=…, message=…)`,
  `tx.spending_requests(pid)`, `tx.approve_spending_request(pid, rid, monthly_cap=…)`, `tx.decline_spending_request`,
  `tx.withdraw_spending_request`; a member's job JSON carries `allowance` (what they saw when it started).
  `tx.leave_project`, `tx.transfer_project`, `tx.revoke_invite`, `tx.project_sharing`, `tx.set_project_sharing`,
  `tx.set_member_spending(p, uid, can_spend=…, monthly_cap=…)`, `tx.roles()`, `tx.project_audit(p, actor=…, group=…)`,
  `tx.audit_trace(p, event_id)`, `tx.my_invites()`, `tx.invite_info(token_or_id)`,
  `tx.accept_invite(token_or_id, accept_terms=…)`, `tx.decline_invite(token_or_id)`

### `onboarding`, `sample`, `catalog` — getting started (`read`; `write` to hide the checklist or create a sample)

```bash
python trainox_cli.py onboarding show                                  # latest active project & inferred task
python trainox_cli.py onboarding show -p helmets --task detect         # project- & task-scoped steps + blockers
python trainox_cli.py onboarding show -p xrays --task classify --json  # whole-image classification (meta.class_label_id)
python trainox_cli.py sample create --wait         # 36 synthetic shape pictures, labeled + split, no credits; prints every step
python trainox_cli.py sample create --medical      # one synthetic series of 24 slices (research use only); prints the job id
python trainox_cli.py catalog                      # public datasets you can try + which importer takes each
```

* the checklist has no stored "done" flags and is scoped strictly to ONE project and task (V132):
  `detect` checks box `Label` rows, `segment` checks polygon/mask `Label` rows, `classify` checks
  `Image.meta["class_label_id"]` (never boxes or auto-label), and `segmentation-medical` checks live
  non-rejected `Series` + masks + mandatory `val` series split with an RUO notice. `onboarding show --hide /
  --show` hides or shows it in the app (`TRAINOX_GUIDED_CONTINUATION=1`).
* the sample is drawn from a fixed seed (same bytes every time, no network); its pictures count toward the picture
  allowance like an upload, and a full allowance is refused with the numbers (`sample_over_cap`, HTTP 402).
* **V101.2:** the sample is made by a BACKGROUND job (kind `create_sample`): `POST /sample-projects/` answers 202 with the
  job; `GET /jobs/<id>/` has `message` (the current step in words), `steps[]` (`{index, label, status, detail, seconds,
  done, total}` — append-only, at most 200 kept, older ones folded into `steps_collapsed`) and `step` (`index of total`);
  when it succeeds `result.project_id` is the project. `POST /jobs/<id>/cancel/` stops it and removes what it created.
  One sample of each kind at a time per account (`TRAINOX_SAMPLE_PER_USER`, default 1 → 409 `too_many_sample_jobs`);
  a second call for the same kind while it runs answers 200 with the same job (`already_running: true`).
* there is no import from a URL: download a catalog dataset at its source and upload it with the named importer.
* library: `tx.onboarding(project_id=None, task=None)`, `tx.onboarding_set_dismissed(True)`, `tx.sample_create(medical=False, wait=True,
  on_step=print)` (returns the finished job with `project_id`; `wait=False` returns the 202 body), `tx.dataset_catalog()`;
  `Job.steps`, `Job.current_step`

### `notifications` — the bell, and which events are e-mailed (`read`; `write` to mark read / change)

```bash
python trainox_cli.py notifications list --unread
python trainox_cli.py notifications read --all              # or: notifications read 12 13
python trainox_cli.py notifications prefs                   # the switches
python trainox_cli.py notifications prefs --on predict_finished --off export_ready
```

* events: train_succeeded, train_failed (also a run the system stopped), auto_label_ready, predict_finished,
  export_ready, import_finished (imports longer than NOTIFY_IMPORT_MIN_MINUTES, default 10), credits_low (once per
  downward crossing of the threshold, at most once a day), retention_warning (always e-mailed: it warns before a
  deletion). E-mail defaults: ON for the train results and credits_low, OFF for the rest; the bell lists everything.
* one entry per (event, object): a repeated report never makes a second entry or mail; at most
  NOTIFY_MAX_EMAILS_PER_HOUR (12) notification mails an hour per account. Every mail has a one-click unsubscribe for
  that event only.
* library: `tx.notifications(unread=True)`, `tx.notifications_read(ids | all=True)`, `tx.notification_prefs()`,
  `tx.notification_prefs_set(predict_finished=True)`

### `account` — your profile, its picture, "download my data" (`read` to show; `write` to change / export)

```bash
python trainox_cli.py account show --json
python trainox_cli.py account update --name "Ada Lovelace" --company "Synthetic Labs" --timezone Europe/Berlin
python trainox_cli.py account avatar ./me.png          # or: account avatar --remove
python trainox_cli.py account export -o ./my-trainox-data.json
```

* update is all-or-nothing: a field that is too long is refused (never cut) and nothing is saved; control and
  bidi characters are removed. Fields: display_name 2–80, company ≤120, role ≤80, use_case ≤200, timezone (IANA).
* avatar: still PNG / JPEG / WebP, ≤5 MB, ≤25 MP; the server keeps only a re-encoded 256 px PNG (no EXIF / GPS).
* export: one JSON of METADATA (profile, projects, datasets, classes, models, jobs, credit history, API key names)
  — no pictures, no keys, no wallet addresses. The download link lives 10 minutes; `account export` waits and saves.
* NOT available to API keys, on purpose: changing the sign-in address and requesting account deletion (a leaked key
  must not move or end the account). Do those in Settings → Profile in the browser.
* library: `tx.account()`, `tx.account_update(**fields)`, `tx.account_avatar(path)`, `tx.account_avatar_remove()`,
  `tx.account_export(wait=True)`, `tx.account_export_status(id)`, `tx.account_export_download(export, dest)`

---

### `artifacts` — trained-model files (`read`)

```bash
python trainox_cli.py artifacts download-url 66                   # ModelArtifact ID (same ID shown by `models`)
python trainox_cli.py artifacts download-url --artifact-id 66     # explicit ModelArtifact ID (/billing/models/<id>/download/)
python trainox_cli.py artifacts download-url --job-id 42          # explicit training Job ID (/billing/artifacts/<id>/download/)
python trainox_cli.py artifacts upload-limits                     # how many models you may upload and how large
```

### Every route has a verb (V102 P3) — the smaller ones, by noun

The command table (`cli/commands.json`, generated by `scripts/command_table.py`) is the single source: every
`trainox <noun> <verb>` with its arguments, scope, routes, error codes, exit codes and MCP tool name. These verbs
exist so that an agent never needs a raw HTTP call; each is one REST call. `--set KEY=VALUE` (repeatable) is the
generic field editor; `--replace` picks the PUT form of a route that also takes PATCH.

```bash
python trainox_cli.py review show 501 [--kind label|segment]              # one suggestion
python trainox_cli.py review delete 501 [--kind segment]
python trainox_cli.py review replace 501 --set label=12 --set x_center=0.5 # the whole suggestion (PUT)
python trainox_cli.py review pending-images -p NAME [--kind segment] [-n 50]
python trainox_cli.py review summary -p NAME [--kind segment]
python trainox_cli.py review approve-all -p NAME -y                        # auto-label, every pending one
python trainox_cli.py review approve-bulk 501 502 -p NAME                  # auto-segment, the listed ones
python trainox_cli.py review reject-all -p NAME [--kind segment] -y
python trainox_cli.py review reject-pending -p NAME -y                     # auto-segment, pending only
python trainox_cli.py datasets delete 12 -y                                # an EMPTY dataset
python trainox_cli.py datasets update 12 --set name=batch-3 [--replace]
python trainox_cli.py datasets download 12 -o batch.zip                    # SPENDS CREDITS (run)
python trainox_cli.py images update 501 --set source_name=cam-2.jpg [--replace]
python trainox_cli.py images locate 501 -p NAME [-d train] [--filter TOKEN]
python trainox_cli.py images status 501 --status approved [--comment TEXT]   # the PUT form; `review mark` is PATCH
python trainox_cli.py labels show 9001
python trainox_cli.py labels replace 9001 --set label=12 --set x_center=0.5
python trainox_cli.py labels by-images -p NAME -d train --images 501,502
python trainox_cli.py labels import labels.json -p NAME [-d train]
python trainox_cli.py models upload ./best.safetensors -p NAME
python trainox_cli.py classes show 12
python trainox_cli.py classes replace 12 --name helmet [--color "#ff0000"]
python trainox_cli.py project update -p NAME --set description="site A" [--replace]
python trainox_cli.py project terms -p NAME [--accept]                     # medical research-use terms
python trainox_cli.py project heldout -p NAME                               # the held-out guard's report
python trainox_cli.py project scope-get -p NAME [--scope unlabeled|all]
python trainox_cli.py active runs -p NAME
python trainox_cli.py archive summary
python trainox_cli.py archive jobs
python trainox_cli.py archive images-scope [-p NAME]
python trainox_cli.py archive restore-all-images [-p NAME] -y
python trainox_cli.py archive restore-all-projects -y
python trainox_cli.py account export-status [ID]
python trainox_cli.py account replace --set display_name=Sa
python trainox_cli.py notifications prefs-set --set train_done=false
python trainox_cli.py usage transactions
python trainox_cli.py usage credit-requests
python trainox_cli.py status cancel-preview 812
python trainox_cli.py status medical 3
python trainox_cli.py runs preview 812
python trainox_cli.py runs show 44
python trainox_cli.py runs inputs 7
python trainox_cli.py storage status
python trainox_cli.py storage enable                  # opt in with eligible storage credits
python trainox_cli.py import upload-status UPLOAD_ID
python trainox_cli.py import abort-upload UPLOAD_ID   # discard an unfinished transfer
python trainox_cli.py import resumable
python trainox_cli.py import continue 512
python trainox_cli.py import images pics.zip -p NAME -d train
python trainox_cli.py runs cancel-try 9                                          # a "Try this model" request
python trainox_cli.py medical export-coco -p NAME -o labels.json [--split train]
python trainox_cli.py medical import-coco labels.json -p NAME [--mode merge|replace]
python trainox_cli.py medical presign -p NAME --filename scan.zip --size-bytes 900000000
python trainox_cli.py medical import … --via-storage                       # large files: presign → PUT → import by key
python trainox_cli.py split state -p NAME
python trainox_cli.py version compare 3 -p NAME --with 2
```

## 5. What costs credits

| command | cost |
|---|---|
| `train` | **yes** — scales with size, epochs and image count |
| `autolabel`, `autoseg` | **yes** — scales with image count |
| `predict -i` | no credits, but leases a GPU (rate-limited) |
| `predict --dataset` / `--all-images` / `--zip` / `--folder` | **yes** — one pass over the images; the hold is quoted and confirmed first |
| `results` | no |
| `export` | no |
| everything else | no |

Check first with `estimate` (training) and `usage` (balance). Every paid
command prompts before spending unless `-y` is passed.

---

## 6. Workflows

### Upload a labelled dataset and train

```bash
export TRAINOX_API_KEY=tx_live_xxx
python trainox_cli.py project create "Road signs" -d "Dashcam frames" -y
python trainox_cli.py upload ./road-signs -p "Road signs" -y
python trainox_cli.py estimate -p "Road signs" -m fast -e 50     # free; check exit code
python trainox_cli.py train    -p "Road signs" -m fast -e 50 -o ./models -y
```

### The example from the top of this page

> Upload the train split, then auto-label only the unlabelled images with my
> trained model at confidence 0.5.

```bash
python trainox_cli.py upload ./dataset -p "My project" --split train -y
python trainox_cli.py models -p "My project"                       # find the model
python trainox_cli.py autolabel -p "My project" -m latest \
       -t 0.5 --scope unlabeled -y
python trainox_cli.py approve -p "My project" --kind label --above 0.8 -y
```

The `approve` step is required: auto-labelling produces suggestions, and
nothing is a label until it is approved.

### Segmentation

```bash
python trainox_cli.py upload ./seg-dataset -p "Cells" -y        # polygons detected
python trainox_cli.py train  -p "Cells" --task segment -m balanced -e 80 -y
python trainox_cli.py autoseg -p "Cells" -t 0.5 -y
python trainox_cli.py approve -p "Cells" --kind segment --above 0.8 -y
```

### Back up everything (read-only key is enough)

```bash
python trainox_cli.py projects
python trainox_cli.py backup -p "NAME" -o ./backup
```

---

## 7. Failure modes and what they mean

| message | cause | fix |
|---|---|---|
| `You have no project called 'x'` | name not found | `projects` to list; quote names with spaces |
| `'x' matches N projects` | ambiguous partial name | use the numeric id |
| `This API key is not valid any more` | revoked or expired | make a new key in the web app |
| `This request needs a 'run' key` | scope too small | make a `run` key; do not retry |
| `not available to API keys` | browser-only endpoint (e.g. purge) | no key can do it; use the web app |
| `The review queue is empty` | wrong `--kind`, or nothing pending | the message names the other queue |
| `Not enough credits` | balance short | `usage`; top up in the web app |
| `image limit reached` / `storage limit` | quota | free space or enable metered storage, then re-run the **same** upload — imported images are skipped |
| `No images in FOLDER` | wrong path, or unsupported types | `.jpg .jpeg .png .webp` only |
| `No matching split` | `--split` names a split not in the folder | the message lists the splits found |

**Rules for an agent handling failures**

1. Never retry a scope or permission failure — it will fail identically.
2. Retrying an interrupted `upload` is always safe; duplicates are skipped.
3. Never re-run `train`, `autolabel` or `autoseg` after a timeout without
   checking `status` first — the job is probably still running, and starting
   another spends credits twice.
4. Exit code `3` means the job ran and did not succeed. Read
   `status --job <id>` before deciding anything.
5. **A job stuck at `queued 0` is never a reason to enqueue another one.** Read
   `status --job <id>`: a queued GPU job carries `queue.why` with a `code`, the
   sentence, the one thing to do and up to two `links` (this account's Settings,
   and the e-mail address for a dedicated worker when one is configured). Starting
   a second job spends credits twice and leaves two waiting on the same cause.

### Why a job is still queued (V102.14.11)

`queue.why.code` on the job row. These are not refusals — the job exists and is
charged for nothing while it waits. Nothing is said for the first 25 seconds,
because a job that was just enqueued is ordinary.

| code | what it means | what to do |
|---|---|---|
| `queue_no_worker_online` | no worker has asked this server for work | nothing on the caller's side — the job is handed out as soon as one does; `/status` says what is up, and the `links` on the reason carry the e-mail address for a dedicated worker |
| `queue_worker_not_polling` | a worker is registered but stopped asking (the message says for how long) | nothing on the caller's side — a worker process can be up and still unable to reach this server; it is the asking that stopped |
| `queue_kind_not_enabled` | **no process that runs this kind is connected** | the message names what IS connected. The seven kinds are `auto_label`, `auto_segment`, `train`, `predict`, `mask_propagate`, `model_export`, `embed`, and the server **never widens** a list a worker declared. On a pinned project this is a message for the operator (the `links` carry the address) |
| `queue_worker_not_taking` | a worker is online and asking, but said it takes no job now (`worker_reason`: `disk_full`, `no_gpu`, `draining`, `other`) | nothing on the caller's side — the job is handed out the moment a worker takes jobs again; the operator frees the worker's disk (`python -m gpu_worker.work_area`) |
| `queue_pinned_to_own_worker` | the project is set to run only on your own workers (`project runs-on`) and none is asking | `project runs-on --set platform` puts it back on the shared machines; a worker reserved for these projects is arranged by e-mail (`/guide/workers/`) |
| `queue_waiting_for_credits` | the credit hold has not succeeded | top up; it starts on the next poll |
| `queue_waiting_its_turn` | jobs ahead of it | nothing — the message says how many |

---

## 8. Environment variables

| variable | default | effect |
|---|---|---|
| `TRAINOX_API_KEY` | — | the key, without `--key` |
| `TRAINOX_UPLOAD_WORKERS` | 4 (max 16) | concurrent image uploads, client side |
| `NO_PROXY` | — | set to `localhost` against a local server, or a configured proxy breaks the connection |

Server-side (set where the backend runs, not here):
`DATASET_IMPORT_IMAGE_WORKERS` (4), `TRAINOX_IMPORT_POOL_CEILING` (64), `TRAINOX_IMPORT_PER_USER_CAP` (3),
`DATASET_IMPORT_MAX_ZIP_MB` (2048), `TRAINOX_MAX_REQUEST_BODY_MB` (5120), `EXPORT_IMAGE_WORKERS` (8).
`DATASET_IMPORT_WORKERS` and `TRAINOX_MEDICAL_IMPORT_WORKERS` size nothing since V100 (the import pool is elastic).

Dataset ZIP image and thumbnail writes use `TRAINOX_IMPORT_S3_MAX_ATTEMPTS` (default 3, integer ≥ 1)
total sends per failed S3 request, including the initial send. Set it to 1 to disable retries.
`TRAINOX_IMPORT_S3_RETRY_DELAY_SECONDS` (default 5, finite number ≥ 0) sets the fixed delay between
transient failures and the next send. Each invalid or unset value falls back to its own default.

---

## 9. Quoting and paths

* Quote any name or path containing spaces: `-p "My project"`
* **Windows**: never leave a trailing backslash inside quotes — `"D:\models\"`
  is read by the shell as an escaped quote. Write `"D:\models"`.
* `-o` accepts a folder or a filename; an existing directory always wins over
  the extension rule.


> **Server address (v97).** The default is `https://trainox.ai/api/v1`. For a local backend: `python trainox_cli.py login --base-url http://localhost:8000/api/v1` (remembered with the key), or `TRAINOX_BASE_URL=http://localhost:8000/api/v1` in the environment. Precedence: `--base-url` > the remembered login > `TRAINOX_BASE_URL` > the default.
