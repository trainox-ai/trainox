# CLI reference

Generated from the command-line parser itself, so it cannot drift from the code.

Everything the pages do is here too, with just an API key. Install the SDK, `trainox` CLI and `trainox-mcp` MCP server from PyPI (Python 3.10+, MIT) via `pipx install trainox-mcp` (`pip install trainox-mcp` and `uvx trainox-mcp --toolset essential` also work; Git fallback: `pipx install git+https://github.com/trainox-ai/trainox.git` from https://github.com/trainox-ai/trainox), or download the two standalone files directly with `curl -O https://trainox.ai/cli/trainox.py` and `curl -O https://trainox.ai/cli/trainox_cli.py`. Only drawing by hand needs the studio: `label open ID` / `seg open ID` print the exact page for one picture. Every command accepts --json: stdout is then exactly one JSON document (the answer, or {"error": {code, message, hint, next_action, status}} with the same exit code), every human line goes to stderr, and a command that starts a job prints the queued job and does not wait. --key, --base-url and --debug are on every command too; every --help ends with the API-key scope it needs and one example.

```
pipx install trainox-mcp                              # installs trainox, trainox-mcp and the SDK from PyPI
# or zero-install MCP: uvx trainox-mcp --toolset essential
# or Git fallback: pipx install git+https://github.com/trainox-ai/trainox.git
trainox login tx_live_…                               # once; or export TRAINOX_API_KEY
trainox <command> --help
```

## Exit codes

One table for every command (since V102 P3.3; the error catalog names the exit per code). `wait JOB` follows any job and prints one line per step; `doctor` checks python, config, server, version, clock and key; a creating or spending command takes --idempotency-key, and a retry with the same key gets the first answer back (Idempotent-Replay) instead of a second job or charge.

| code | meaning | what a script should do |
|---|---|---|
| 0 | success | continue |
| 1 | the request was refused or failed (the error catalog has the code) | read stderr (or the JSON error): one sentence, one suggested command; the error catalog has the code |
| 2 | bad usage, or partial / not finished (health: a HIGH finding; medical import --wait: partial; search text --wait: the timeout ran out while the job was still queued) | a wrong command line: --help · a HIGH health finding or a partial import: read the findings, nothing is blocked |
| 3 | the job ran and failed | status --job ID shows the error; held credits are released |
| 4 | the job was cancelled | someone cancelled it; start again if it was not you |
| 5 | a quota or a limit (credits, caps, 429) | top up, raise the cap or wait for the window (429 carries Retry-After); nothing was started |
| 6 | permission or terms (role, scope, research-use terms) | ask the owner for the role / a bigger key scope, or accept the terms; nothing was started |
| 7 | the server could not be reached (network, timeout, 502–504) | wait and retry — idempotent calls are safe to repeat; status / doctor print since when |

## Scopes

read — look at your data · write — change your data · run — spend credits. They are cumulative. "browser" means the scope table keeps the action off every API key on purpose (sign-in, key management, the staff console, delete forever).

## Describe what to find (--prompt)

A comma list ("helmet, cat") or a sentence ("the red cat on the car") becomes ONE plan on the server (POST …/autolabel/plan/ and …/autoseg/plan/, library plan_prompt(), CLI --plan-only: no job, no credits). The open-vocabulary detector finds KINDS of objects — the plan's objects with their colour / size words ("red cat"); a relation is applied AFTERWARDS by geometry on the worker for the list below only, with the thresholds documented in gpu_worker/relations.py; colour and size are also checked on the box afterwards (attribute_notes). Anything else — a pose, an action, a state, "behind", "between" — is reported in `unsupported` and in `warnings` BEFORE the job runs: both objects are found, the relation is not checked. Every suggestion carries extra.rule {relation, kept, why} and extra.dropped_nearby. Refusals: prompt_empty, prompt_unsupported (the words are in the body), bad_threshold.

| relation | words that mean it | how it is handled |
|---|---|---|
| above | above, on top, over | applied by position after detection |
| below | below, beneath, under, underneath | applied by position after detection |
| inside | in, inside, into, within | applied by position after detection |
| in front of | in front of | applied by position after detection |
| left of | left of, on the left of, to the left of | applied by position after detection |
| next to | beside, by, close to, near, next to | applied by position after detection |
| on | atop, on, on top of, onto | applied by position after detection |
| right of | on the right of, right of, to the right of | applied by position after detection |
| with | carrying, containing, holding, wearing, with | applied by position after detection |
| without | lacking, missing, without | applied by position after detection |
| across from | across from | NOT applied: a scene layout is not read from boxes |
| attached to | attached to | NOT applied: attachment is not read from boxes |
| behind | behind | NOT applied: depth (behind) cannot be read from boxes |
| between | between | NOT applied: a three-object relation is not applied |
| facing | facing | NOT applied: orientation is not read from boxes |
| looking at | looking at | NOT applied: gaze is not read from boxes |
| opposite | opposite | NOT applied: a scene layout is not read from boxes |
| touching | touching | NOT applied: contact is not read from boxes |

## account

your profile: show | update | avatar | export (download my data)

### account avatar

upload a profile picture (still PNG / JPEG / WebP) or --remove it

```
usage: trainox_cli.py account avatar [-h] [--remove] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     [file]
```

| option | meaning |
|---|---|
| FILE | the picture file |
| --remove | remove the uploaded picture |

scope: write · example: python trainox_cli.py account avatar ./me.png

### account export

download my data: one JSON of metadata (no pictures, keys or wallet addresses)

```
usage: trainox_cli.py account export [-h] [-o OUT] [--no-wait] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -o --out | save the JSON here when it is ready |
| --no-wait | start it and return at once |

scope: write · example: python trainox_cli.py account export -o ./my-trainox-data.json

### account export-status

where the account-data export stands

```
usage: trainox_cli.py account export-status [-h] [--key TX_KEY]
                                            [--base-url URL] [--debug]
                                            [--json]
                                            [ID]
```

| option | meaning |
|---|---|
| ID |  |

scope: read · example: python trainox_cli.py account export-status

### account replace

replace the whole profile (PUT)

```
usage: trainox_cli.py account replace [-h] [--set KEY=VALUE] [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| --set |  |

scope: write · example: python trainox_cli.py account replace --set display_name=Sa

### account show

the profile: name, company, role, use case, timezone, picture

```
usage: trainox_cli.py account show [-h] [--key TX_KEY] [--base-url URL]
                                   [--debug] [--json]
```

scope: read · example: python trainox_cli.py account show --json

### account update

change name / company / role / use case / timezone (too long is refused)

```
usage: trainox_cli.py account update [-h] [--name NAME] [--company COMPANY]
                                     [--role ROLE] [--use-case USE_CASE]
                                     [--timezone TIMEZONE] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| --name | display name (2-80 characters) |
| --company |  |
| --role |  |
| --use-case |  |
| --timezone | an IANA name such as Europe/Berlin; empty = server default |

scope: write · example: python trainox_cli.py account update --name "Ada Lovelace" --timezone Europe/Berlin

## active

active learning: next (label these next) | mistakes | show  (SPENDS CREDITS)

### active dismiss

keep my label: hide one suggestion of a check (labels are not touched)

```
usage: trainox_cli.py active dismiss [-h] -p NAME --image IMAGE --kind KIND
                                     [--label LABEL] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     [--idempotency-key KEY]
                                     RUN
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| RUN | the check id |
| --image | the picture id of the suggestion |
| --kind | the suggestion's kind as `active show` prints it |
| --label | the label id, when the suggestion names one |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: write · example: python trainox_cli.py active dismiss 12 -p helmets --image 501 --kind class_mismatch --label 77

### active mistakes

list where your labels and a confident model disagree (valid + test by default)

```
usage: trainox_cli.py active mistakes [-h] -p NAME -m MODEL [--limit LIMIT]
                                      [--splits SPLITS] [--wait] [-y]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      [--idempotency-key KEY]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -m --model | a trained model (name, id or latest) |
| --limit | how many to list (1-500, default 50) |
| --splits | comma list of train, val, test (default val,test) |
| --wait | wait for the prediction and print the list |
| -y --yes |  |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py active mistakes -p helmets -m latest --splits val,test -y

### active next

rank the unlabeled pictures the model is least sure about

```
usage: trainox_cli.py active next [-h] -p NAME -m MODEL [--limit LIMIT]
                                  [--wait] [-y] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  [--idempotency-key KEY]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -m --model | a trained model (name, id or latest) |
| --limit | how many to list (1-500, default 50) |
| --wait | wait for the prediction and print the list |
| -y --yes |  |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py active next -p helmets -m latest --limit 50 -y --wait

### active runs

the active-learning runs of a project

```
usage: trainox_cli.py active runs [-h] -p NAME [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py active runs -p helmets

### active show

one check: its state and, when done, the ranked list

```
usage: trainox_cli.py active show [-h] -p NAME [--wait] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  [--idempotency-key KEY]
                                  RUN
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| RUN | the check id |
| --wait |  |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: read · example: python trainox_cli.py active show 12 -p helmets --json

## allowance

what the project owner allows you: show -p NAME

### allowance show

your spending switch, monthly limit, used and remaining this month (from the ledger)

```
usage: trainox_cli.py allowance show [-h] -p PROJECT [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name or id |

scope: read · example: python trainox_cli.py allowance show -p helmets

## approve

turn confident suggestions into real labels

```
usage: trainox_cli.py approve [-h] -p NAME [--above 0-1]
                              [--kind {label,segment}]
                              [--mode {merge,replace}] [-y] [--key TX_KEY]
                              [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --above | approve suggestions at least this confident (default 0.8) |
| --kind | boxes from autolabel, or outlines from autoseg (default label) (one of: label, segment) |
| --mode | keep the labels already on an image, or drop them first (default merge) (one of: merge, replace) |
| -y --yes |  |

scope: write · example: python trainox_cli.py approve -p helmets --above 0.8 -y

## archive

Restore from the archive.

### archive images-scope

what restore-all-images would touch

```
usage: trainox_cli.py archive images-scope [-h] [-p NAME] [--key TX_KEY]
                                           [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project |  |

scope: read · example: python trainox_cli.py archive images-scope -p helmets

### archive jobs

deletion jobs in flight

```
usage: trainox_cli.py archive jobs [-h] [--key TX_KEY] [--base-url URL]
                                   [--debug] [--json]
```

scope: read · example: python trainox_cli.py archive jobs

### archive restore-all-images

restore every archived picture

```
usage: trainox_cli.py archive restore-all-images [-h] [-p NAME] [-y]
                                                 [--key TX_KEY]
                                                 [--base-url URL] [--debug]
                                                 [--json]
```

| option | meaning |
|---|---|
| -p --project |  |
| -y --yes |  |

scope: write · example: python trainox_cli.py archive restore-all-images -p helmets -y

### archive restore-all-projects

restore every archived project

```
usage: trainox_cli.py archive restore-all-projects [-h] [-y] [--key TX_KEY]
                                                   [--base-url URL] [--debug]
                                                   [--json]
```

| option | meaning |
|---|---|
| -y --yes |  |

scope: write · example: python trainox_cli.py archive restore-all-projects -y

### archive restore-images

bring archived pictures back

```
usage: trainox_cli.py archive restore-images [-h] [--key TX_KEY]
                                             [--base-url URL] [--debug]
                                             [--json]
                                             ID [ID ...]
```

| option | meaning |
|---|---|
| ID |  |

scope: write · example: python trainox_cli.py archive restore-images 501 502

### archive restore-projects

bring archived projects back

```
usage: trainox_cli.py archive restore-projects [-h] [--key TX_KEY]
                                               [--base-url URL] [--debug]
                                               [--json]
                                               ID [ID ...]
```

| option | meaning |
|---|---|
| ID |  |

scope: write · example: python trainox_cli.py archive restore-projects 5 6

### archive summary

what the trash holds

```
usage: trainox_cli.py archive summary [-h] [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
```

scope: read · example: python trainox_cli.py archive summary

## artifacts

trained-model files: a download link, the upload limits

### artifacts download-url

a short-lived link to a model's weights (by ModelArtifact ID or --job-id)

```
usage: trainox_cli.py artifacts download-url [-h] [--artifact-id ARTIFACT_ID]
                                             [--job-id JOB_ID] [--key TX_KEY]
                                             [--base-url URL] [--debug]
                                             [--json]
                                             [ID]
```

| option | meaning |
|---|---|
| ID | ModelArtifact ID (same ID shown by `models`) |
| --artifact-id | ModelArtifact ID (/billing/models/<id>/download/) |
| --job-id | training Job ID (/billing/artifacts/<id>/download/) |

scope: read · example: python trainox_cli.py artifacts download-url 66

### artifacts upload-limits

how many models you may upload and how large

```
usage: trainox_cli.py artifacts upload-limits [-h] [--key TX_KEY]
                                              [--base-url URL] [--debug]
                                              [--json]
```

scope: read · example: python trainox_cli.py artifacts upload-limits

## audit

a project's activity log: list | trace (owner / admin: everyone's)

```
usage: trainox_cli.py audit [-h] [--key TX_KEY] [--base-url URL] [--debug]
                            [--json]
                            {list,trace} ...
```

scope: read · example: python trainox_cli.py audit list -p helmets

### audit list

who did what, newest first

```
usage: trainox_cli.py audit list [-h] -p PROJECT [--actor USER_ID]
                                 [--group {member,data,jobs,models,settings,refused}]
                                 [--from YYYY-MM-DD] [--to YYYY-MM-DD]
                                 [--before EVENT_ID] [--limit LIMIT]
                                 [--key TX_KEY] [--base-url URL] [--debug]
                                 [--json]
```

| option | meaning |
|---|---|
| -p --project | project name or id |
| --actor | one person (ids: members list) |
| --group |  (one of: member, data, jobs, models, settings, refused) |
| --from |  |
| --to |  |
| --before | older page |
| --limit | rows per page (≤ 200) |

scope: read · example: python trainox_cli.py audit list -p helmets --group data --json

### audit trace

the chain of grants behind one event (owner / admin)

```
usage: trainox_cli.py audit trace [-h] -p PROJECT [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  EVENT_ID
```

| option | meaning |
|---|---|
| EVENT_ID | from `audit list` |
| -p --project | project name or id |

scope: browser · example: (not available to API keys — trace audit grant chains in the web app)

## augment

augmentation: preview (example pictures of a preset, saved as PNG)

### augment preview

up to six pictures with a preset applied and their boxes moved with them

```
usage: trainox_cli.py augment preview [-h] -p NAME --images IDS
                                      [--augment {none,light,standard,strong,custom}]
                                      [--augment-custom JSON] [--allow-flips]
                                      [--allow-anatomical-flips] [--seed SEED]
                                      [-o DIR] [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --images | one to six picture ids, e.g. 501,502 |
| --augment |  (one of: none, light, standard, strong, custom) |
| --augment-custom |  |
| --allow-flips |  |
| --allow-anatomical-flips | medical projects: explicit anatomical consent for horizontal/vertical flips |
| --seed |  |
| -o --out | folder for the PNG files |

scope: read · example: python trainox_cli.py augment preview -p helmets --images 501,502 --augment light -o ./preview

## autolabel

have a model draw boxes (refused with 409 task_mismatch on classification projects)  (SPENDS CREDITS)

```
usage: trainox_cli.py autolabel [-h] -p NAME [-t 0-1] [--include-rejected]
                                [--plan-only] [--text-threshold 0-1]
                                [--box-threshold 0-1]
                                [--scope {unlabeled,all}] [--split NAME]
                                [-m NAME] [--model-key KEY] [--prompt TEXT]
                                [-y] [--no-wait] [--idempotency-key KEY]
                                [--key TX_KEY] [--base-url URL] [--debug]
                                [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -t --threshold | keep predictions this confident or better (default 0.35) |
| --include-rejected | also label the pictures of series marked Rejected, for THIS run only (V102.14.8; the decision is recorded on the job) |
| --plan-only | print what the description will do (objects, rules by position, unsupported words) and stop — no job, no credits |
| --text-threshold | advanced: the open-vocabulary detector's text threshold (default unchanged) |
| --box-threshold | advanced: the open-vocabulary detector's box threshold (default unchanged) |
| --scope | which images to run on. Omit and you are asked (one of: unlabeled, all) |
| --split | run on this split only. Repeat for more (--split train --split val). Omit for all of them. val and test can be auto-labelled, but their suggestions must be approved one image at a time -- see `rule held-out` (one of: train, val, test) |
| -m --model | one of YOUR trained models, by name or id, or 'latest'. See the `models` command |
| --model-key | advanced: a raw zoo key, or trained:artifact:<id> |
| --prompt | required by the prompt-driven models |
| -y --yes | do not ask before spending credits |
| --no-wait | start the job and exit instead of watching it |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py autolabel -p helmets --prompt "the cat on the car" --plan-only

## autoseg

have a model draw outlines (refused with 409 task_mismatch on classification projects)  (SPENDS CREDITS)

```
usage: trainox_cli.py autoseg [-h] -p NAME [-t 0-1] [--include-rejected]
                              [--plan-only] [--text-threshold 0-1]
                              [--box-threshold 0-1] [--scope {unlabeled,all}]
                              [--split NAME] [-m NAME] [--model-key KEY]
                              [--prompt TEXT] [-y] [--no-wait]
                              [--idempotency-key KEY] [--key TX_KEY]
                              [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -t --threshold | keep predictions this confident or better (default 0.35) |
| --include-rejected | also label the pictures of series marked Rejected, for THIS run only (V102.14.8; the decision is recorded on the job) |
| --plan-only | print what the description will do (objects, rules by position, unsupported words) and stop — no job, no credits |
| --text-threshold | advanced: the open-vocabulary detector's text threshold (default unchanged) |
| --box-threshold | advanced: the open-vocabulary detector's box threshold (default unchanged) |
| --scope | which images to run on. Omit and you are asked (one of: unlabeled, all) |
| --split | run on this split only. Repeat for more (--split train --split val). Omit for all of them. val and test can be auto-labelled, but their suggestions must be approved one image at a time -- see `rule held-out` (one of: train, val, test) |
| -m --model | one of YOUR trained models, by name or id, or 'latest'. See the `models` command |
| --model-key | advanced: a raw zoo key, or trained:artifact:<id> |
| --prompt | required by the prompt-driven models |
| -y --yes | do not ask before spending credits |
| --no-wait | start the job and exit instead of watching it |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py autoseg -p helmets --prompt "polyp" -y

## backup

copy a project to disk in YOLO layout

```
usage: trainox_cli.py backup [-h] -p NAME [-o DIR] [--no-images]
                             [--key TX_KEY] [--base-url URL] [--debug]
                             [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -o --out |  |
| --no-images | labels and class names only |

scope: read · example: python trainox_cli.py backup -p helmets -o ./backup

## cancel

stop a running job

```
usage: trainox_cli.py cancel [-h] [-y] [--key TX_KEY] [--base-url URL]
                             [--debug] [--json]
                             job_id
```

| option | meaning |
|---|---|
| JOB_ID | a job id or medical-<n> |
| -y --yes |  |

scope: write · example: python trainox_cli.py cancel 702 -y

## catalog

public datasets you can try (license, source, which importer)

```
usage: trainox_cli.py catalog [-h] [--key TX_KEY] [--base-url URL] [--debug]
                              [--json]
```

scope: read · example: python trainox_cli.py catalog --json

## classes

Classes of a project.

```
usage: trainox_cli.py classes [-h] [-p NAME] [--key TX_KEY] [--base-url URL]
                              [--debug] [--json]
                              VERB ...
```

| option | meaning |
|---|---|
| -p --project | the project (name or id) |

scope: read · example: python trainox_cli.py classes -p helmets

### classes add

add a class

```
usage: trainox_cli.py classes add [-h] -p NAME [--color #RRGGBB]
                                  [--key TX_KEY] [--base-url URL] [--debug]
                                  [--json]
                                  CLASS
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| CLASS |  |
| --color |  |

scope: write · example: python trainox_cli.py classes add -p helmets helmet

### classes delete

delete classes AND their labels

```
usage: trainox_cli.py classes delete [-h] [-y] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
                                     ID [ID ...]
```

| option | meaning |
|---|---|
| ID |  |
| -y --yes |  |

scope: write · example: python trainox_cli.py classes delete 12 -y

### classes rename

rename a class (and/or recolour it)

```
usage: trainox_cli.py classes rename [-h] [--color #RRGGBB] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     ID NEW_NAME
```

| option | meaning |
|---|---|
| ID |  |
| NEW_NAME |  |
| --color |  |

scope: write · example: python trainox_cli.py classes rename 12 hard-hat

### classes replace

replace a class (PUT): --name [--color]

```
usage: trainox_cli.py classes replace [-h] --name NAME [--color COLOR]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      ID
```

| option | meaning |
|---|---|
| ID |  |
| --name |  |
| --color |  |

scope: write · example: python trainox_cli.py classes replace 12 --name helmet --color "#ff0000"

### classes show

one class

```
usage: trainox_cli.py classes show [-h] [--key TX_KEY] [--base-url URL]
                                   [--debug] [--json]
                                   ID
```

| option | meaning |
|---|---|
| ID |  |

scope: read · example: python trainox_cli.py classes show 12

## datasets

Datasets of a project.

```
usage: trainox_cli.py datasets [-h] [-p NAME] [--key TX_KEY] [--base-url URL]
                               [--debug] [--json]
                               VERB ...
```

| option | meaning |
|---|---|
| -p --project | the project (name or id) |

scope: read · example: python trainox_cli.py datasets -p helmets

### datasets clear

remove every picture from a dataset (REVERSIBLE through the archive)

```
usage: trainox_cli.py datasets clear [-h] -p NAME [-y] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     DATASET
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| DATASET | name or id |
| -y --yes |  |

scope: write · example: python trainox_cli.py datasets clear -p helmets batch-2 -y

### datasets create

make a dataset

```
usage: trainox_cli.py datasets create [-h] -p NAME [--split {,train,val,test}]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      DATASET
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| DATASET |  |
| --split | which split its pictures belong to (one of: , train, val, test) |

scope: write · example: python trainox_cli.py datasets create -p helmets batch-2 --split train

### datasets delete

delete an empty dataset

```
usage: trainox_cli.py datasets delete [-h] [-y] [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
                                      ID
```

| option | meaning |
|---|---|
| ID |  |
| -y --yes |  |

scope: write · example: python trainox_cli.py datasets delete 12 -y

### datasets download

the dataset's pictures as one zip (SPENDS CREDITS)

```
usage: trainox_cli.py datasets download [-h] -o FILE [--key TX_KEY]
                                        [--base-url URL] [--debug] [--json]
                                        ID
```

| option | meaning |
|---|---|
| ID |  |
| -o --out |  |

scope: run · example: python trainox_cli.py datasets download 12 -o batch.zip

### datasets update

rename / change a dataset (--replace = PUT)

```
usage: trainox_cli.py datasets update [-h] [--set KEY=VALUE] [--replace]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      ID
```

| option | meaning |
|---|---|
| ID |  |
| --set |  |
| --replace |  |

scope: write · example: python trainox_cli.py datasets update 12 --set name=batch-3

## datasheet

the datasheet of a dataset version

### datasheet set

record the source / licence fields of a version

```
usage: trainox_cli.py datasheet set [-h] -p NAME [--set KEY=VALUE]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    VERSION
```

| option | meaning |
|---|---|
| VERSION | dataset version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest' |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --set |  |

scope: write · example: python trainox_cli.py datasheet set 41 -p helmets --set licence=CC-BY-4.0 --set source="our clinic, 2026"

### datasheet show

the datasheet of a dataset version

```
usage: trainox_cli.py datasheet show [-h] -p NAME [--markdown] [-o FILE]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
                                     VERSION
```

| option | meaning |
|---|---|
| VERSION | dataset version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest' |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --markdown | print (or save with -o) the Markdown page |
| -o --out |  |

scope: read · example: python trainox_cli.py datasheet show 41 -p helmets --markdown

## detect

the PUBLIC API: one picture through POST /detect/ (1 credit/call effective minimum vs nominal per-image rate; SPENDS CREDITS; API key only); --info: live effective single-call cost & limits

```
usage: trainox_cli.py detect [-h] [-p NAME]
                             (--info | -i PATH | --image-url URL) [-m NAME]
                             [-c 0-1] [--imgsz PX] [--classes A,B]
                             [--annotated] [-o PATH] [-y] [--no-wait]
                             [--idempotency-key KEY] [--key TX_KEY]
                             [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id); needed except with --info |
| --info | live effective single-call cost vs nominal per-picture rate, rate limit, size cap, and retention; spends nothing |
| -i --image | a picture on your disk |
| --image-url | a PUBLIC http(s) link to a picture |
| -m --model | which trained model (name, id or 'latest'). Default: the project default model, else its newest |
| -c --conf | keep detections this confident or better (default 0.25) |
| --imgsz | inference image size (default: the selected model's trained resolution) |
| --classes | only these class names |
| --annotated | also produce the picture with boxes drawn (annotated zip) |
| -o --out | folder for the files this writes (default: this folder) |
| -y --yes | do not ask before spending credits |
| --no-wait | start the job and exit instead of watching it |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py detect -p helmets -i ./one.jpg

## doctor

check python, config, server, version, clock and key; exit 0 when all is well

```
usage: trainox_cli.py doctor [-h] [--key TX_KEY] [--base-url URL] [--debug]
                             [--json]
```

scope: read · example: python trainox_cli.py doctor --json

## download

save a trained model to disk

```
usage: trainox_cli.py download [-h] [-p NAME] [-m NAME] [--model-id ID]
                               [-o PATH] [--key TX_KEY] [--base-url URL]
                               [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | take the newest model of this project |
| -m --model | which model of that project (name, id, or 'latest'). Needs -p. See the `models` command |
| --model-id | take this exact model by id, without naming a project (see the `models` command) |
| -o --out | folder or file path (default: . — preserves the server's .safetensors filename) |

scope: read · example: python trainox_cli.py download -p helmets -o .

## estimate

what a training run would cost (free, spends nothing)

```
usage: trainox_cli.py estimate [-h] -p NAME [-e N] [-m SIZE]
                               [--task {detect,segment,segmentation-medical,classification}]
                               [--arch {,dfine_nano,dfine_small,dfine_large,maskrcnn_mobilenet_v3_large_fpn_v2,maskrcnn_resnet50_fpn_v2,mobilenet_v3_large,convnext_tiny,scratch_cnn,unet2d,unet_scratch,resnet34_unet}]
                               [--imgsz PX] [--lr0 LR] [--key TX_KEY]
                               [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -e --epochs | passes over the data, 1-300 (default 50) |
| -m --variant | model size tier fast\|balanced\|accurate (aliases: n/s/m/l/x; default fast) (one of: fast, balanced, accurate, n, s, m, l, x) |
| --task | must match the project's task/modality (incompatible tasks return 409 task_mismatch) (one of: detect, segment, segmentation-medical, classification) |
| --arch | optional explicit architecture override (one of: , dfine_nano, dfine_small, dfine_large, maskrcnn_mobilenet_v3_large_fpn_v2, maskrcnn_resnet50_fpn_v2, mobilenet_v3_large, convnext_tiny, scratch_cnn, unet2d, unet_scratch, resnet34_unet) |
| --imgsz | image size (default: task default 640/256/128) |
| --lr0 | optional initial learning rate in [1e-6, 0.05] (omit for the task default) |

scope: read · example: python trainox_cli.py estimate -p helmets --epochs 50

## eval

the held-out evaluation report of a model (json | --csv | --cite)

```
usage: trainox_cli.py eval [-h] -m MODEL [-p PROJECT] [--csv] [--cite]
                           [-o OUT] [--key TX_KEY] [--base-url URL] [--debug]
                           [--json]
                           [{report}]
```

| option | meaning |
|---|---|
| VERB |  (one of: report) |
| -m --model | a model id, or a name inside -p |
| -p --project |  |
| --csv |  |
| --cite |  |
| -o --out |  |

scope: read · example: python trainox_cli.py eval report -p helmets -m latest

## export

build a dataset archive and download it

```
usage: trainox_cli.py export [-h] -p NAME [-o DIR] [--format FMT]
                             [--version V] [--no-images] [--boxes-as-polygons]
                             [--include-rejected] [--job JOB_ID] [--wait]
                             [--no-wait] [--key TX_KEY] [--base-url URL]
                             [--debug] [--json] [--idempotency-key KEY]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -o --out | folder (or a .zip filename) to save into |
| --format | one of: yolo, yolo_seg, coco, voc, manifest, nifti_masks, dicom_seg  (default yolo) (one of: yolo, yolo_seg, coco, voc, manifest, nifti_masks, dicom_seg) |
| --version | export exactly this dataset version (3, v3, #41 or latest) instead of the current rows |
| --no-images | labels only — much smaller, and enough to inspect the annotations |
| --boxes-as-polygons | with --format yolo_seg: write each box as a 4-corner shape when the project has no real masks |
| --include-rejected | also use the pictures of series marked Rejected, for THIS run only (V102.14.8; the decision is recorded on the job and in the archive) |
| --job | download an existing export job instead of starting a new one |
| --wait | wait for completion and download (default unless --no-wait is given) |
| --no-wait | queue it and exit instead of waiting |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py export -p helmets --format yolo -o ./export

## health

dataset health check: show | refresh  (exit 2 when a HIGH finding exists)

### health refresh

compute the report again (free)

```
usage: trainox_cli.py health refresh [-h] -p NAME [-d DATASET] [--no-wait]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset | one dataset (name or id) instead of the project |
| --no-wait | do not wait for a large report to finish |

scope: read · example: python trainox_cli.py health refresh -p helmets -d batch-2

### health show

the latest report (never computes)

```
usage: trainox_cli.py health show [-h] -p NAME [-d DATASET] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset | one dataset (name or id) instead of the project |

scope: read · example: python trainox_cli.py health show -p helmets --json

## images

Pictures.

```
usage: trainox_cli.py images [-h] [-p NAME] [-d DATASET] [-n N]
                             [--filter TOKEN] [--has KIND] [--key TX_KEY]
                             [--base-url URL] [--debug] [--json]
                             VERB ...
```

| option | meaning |
|---|---|
| -p --project | the project (name or id) |
| -d --dataset | only this dataset (name or id) |
| -n --limit |  |
| --filter | a saved list (a health finding's filter_token): only its pictures, in its order |
| --has | boxes \| masks \| both \| neither \| empty (declared empty) (one of: , boxes, masks, both, neither, empty) |

scope: read · example: python trainox_cli.py images -p helmets -d batch-2 -n 20 --has masks

### images archived

the archived pictures of a project

```
usage: trainox_cli.py images archived [-h] -p NAME [-n N] [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -n --limit |  |

scope: read · example: python trainox_cli.py images archived -p helmets

### images counts

how many pictures have boxes / masks / both / neither / are declared empty

```
usage: trainox_cli.py images counts [-h] -p NAME [-d DATASET] [--filter TOKEN]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset |  |
| --filter |  |

scope: read · example: python trainox_cli.py images counts -p helmets -d batch-2

### images delete

delete pictures and their labels (val/test need --confirm-heldout)

```
usage: trainox_cli.py images delete [-h] [-y] [--confirm-heldout]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    ID [ID ...]
```

| option | meaning |
|---|---|
| ID |  |
| -y --yes |  |
| --confirm-heldout | yes, even a val / test picture |

scope: write · example: python trainox_cli.py images delete 501 502 -y

### images filter-create

mint a saved list from ids, a review status or a series

```
usage: trainox_cli.py images filter-create [-h] -p NAME [--ids ID,ID]
                                           [--status STATUS] [--series ID]
                                           [-d DATASET] [--label TEXT]
                                           [--key TX_KEY] [--base-url URL]
                                           [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --ids | picture ids, in the order to walk them |
| --status | needs_review \| approved \| rejected \| labeled \| unlabeled |
| --series | a series id (slice order) |
| -d --dataset | scope the list to one dataset |
| --label |  |

scope: read · example: python trainox_cli.py images filter-create -p helmets --status needs_review

### images filter-show

what a saved-list token stands for (pictures, splits, expiry, out of date?)

```
usage: trainox_cli.py images filter-show [-h] [--key TX_KEY] [--base-url URL]
                                         [--debug] [--json]
                                         TOKEN
```

| option | meaning |
|---|---|
| TOKEN |  |

scope: read · example: python trainox_cli.py images filter-show TOKEN

### images locate

which page of the (filtered) list a picture is on

```
usage: trainox_cli.py images locate [-h] -p NAME [-d DATASET] [--filter TOKEN]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset |  |
| --filter |  |

scope: read · example: python trainox_cli.py images locate 501 -p helmets -d train

### images move

move pictures to another dataset of the project

```
usage: trainox_cli.py images move [-h] -p NAME --to DATASET [--confirm]
                                  [--key TX_KEY] [--base-url URL] [--debug]
                                  [--json]
                                  ID [ID ...]
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --to | the target dataset (name or id) |
| --confirm | yes, even across a held-out split |

scope: write · example: python trainox_cli.py images move 501 502 -p helmets --to batch-3

### images restore

bring archived pictures back

```
usage: trainox_cli.py images restore [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
                                     ID [ID ...]
```

| option | meaning |
|---|---|
| ID |  |

scope: write · example: python trainox_cli.py images restore 501

### images set-class

set (or clear) the picture's ONE class for classification

```
usage: trainox_cli.py images set-class [-h] -p NAME [--class NAME|ID] [--none]
                                       [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
                                       IMAGE
```

| option | meaning |
|---|---|
| IMAGE |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --class |  |
| --none | clear it |

scope: write · example: python trainox_cli.py images set-class 410 -p shapes --class circle

### images status

set a picture's label status (PUT form)

```
usage: trainox_cli.py images status [-h] --status
                                    {needs_review,approved,rejected,labeled}
                                    [--comment COMMENT] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| --status |  (one of: needs_review, approved, rejected, labeled) |
| --comment |  |

scope: write · example: python trainox_cli.py images status 501 --status approved

### images update

change a picture's row (--replace = PUT)

```
usage: trainox_cli.py images update [-h] [--set KEY=VALUE] [--replace]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| --set |  |
| --replace |  |

scope: write · example: python trainox_cli.py images update 501 --set source_name=cam-2.jpg

### images upload

upload single pictures into a dataset (a whole folder: `upload`)

```
usage: trainox_cli.py images upload [-h] -p NAME -d DATASET [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    FILE [FILE ...]
```

| option | meaning |
|---|---|
| FILE |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset | name or id |

scope: write · example: python trainox_cli.py images upload a.jpg b.jpg -p helmets -d batch-2

## import

imports of any kind: status ID [--watch]  (ID = a job id, or medical-<n>)

### import abort-upload

abort an unfinished ZIP upload

```
usage: trainox_cli.py import abort-upload [-h] [--key TX_KEY] [--base-url URL]
                                          [--debug] [--json]
                                          upload_id
```

| option | meaning |
|---|---|
| UPLOAD_ID |  |

scope: write · example: python trainox_cli.py import abort-upload UPLOAD_ID

### import continue

continue a stopped picture import

```
usage: trainox_cli.py import continue [-h] [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      ID
```

| option | meaning |
|---|---|
| ID |  |

scope: write · example: python trainox_cli.py import continue 512

### import discard

throw away the kept archive of a stopped zip import

```
usage: trainox_cli.py import discard [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
                                     [--idempotency-key KEY]
                                     id
```

| option | meaning |
|---|---|
| ID | the import job id |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: write · example: python trainox_cli.py import discard 712

### import images

a zip of pictures into one dataset

```
usage: trainox_cli.py import images [-h] -p NAME -d DATASET
                                    [--idempotency-key KEY] [--chunk-mb MB]
                                    [--parallel N] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    FILE.zip
```

| option | meaning |
|---|---|
| FILE.zip |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset |  |
| --idempotency-key |  |
| --chunk-mb |  |
| --parallel |  |

scope: write · example: python trainox_cli.py import images pics.zip -p helmets -d train --parallel 3

### import multipart-dataset

send a dataset ZIP in a single request

```
usage: trainox_cli.py import multipart-dataset [-h] [--key TX_KEY]
                                               [--base-url URL] [--debug]
                                               [--json]
                                               project_id file
```

| option | meaning |
|---|---|
| PROJECT_ID |  |
| FILE |  |

scope: write · example: python trainox_cli.py import multipart-dataset 7 dataset.zip

### import multipart-images

send an images ZIP in a single request

```
usage: trainox_cli.py import multipart-images [-h] [--key TX_KEY]
                                              [--base-url URL] [--debug]
                                              [--json]
                                              dataset_id file
```

| option | meaning |
|---|---|
| DATASET_ID |  |
| FILE |  |

scope: write · example: python trainox_cli.py import multipart-images 5 images.zip

### import resumable

picture imports that can continue

```
usage: trainox_cli.py import resumable [-h] [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
```

scope: write · example: python trainox_cli.py import resumable

### import status

where an import stands: progress, queue position, ETA, next actions. Example: import status medical-12 --watch

```
usage: trainox_cli.py import status [-h] [--watch] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    [--idempotency-key KEY]
                                    id
```

| option | meaning |
|---|---|
| ID | a job id (dataset / images zip import) or medical-<n> (a medical import) |
| --watch | follow it to the end (exit 0 done, 3 failed / canceled) |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: read · example: python trainox_cli.py import status medical-12 --watch

### import upload-status

show received ZIP parts

```
usage: trainox_cli.py import upload-status [-h] [--key TX_KEY]
                                           [--base-url URL] [--debug] [--json]
                                           upload_id
```

| option | meaning |
|---|---|
| UPLOAD_ID |  |

scope: write · example: python trainox_cli.py import upload-status UPLOAD_ID

## invites

invitations to you: list | show | accept | decline; revoke one you sent

```
usage: trainox_cli.py invites [-h] [--key TX_KEY] [--base-url URL] [--debug]
                              [--json]
                              {list,show,decline,accept,revoke} ...
```

scope: read · example: python trainox_cli.py invites

### invites accept

accept it while signed in as the invited address

```
usage: trainox_cli.py invites accept [-h] [--accept-terms] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     INVITE
```

| option | meaning |
|---|---|
| INVITE | an invite id from `invites list`, or the link / token |
| --accept-terms | a medical project: accept its research-use-only terms for yourself |

scope: write · example: python trainox_cli.py invites accept 12

### invites decline

say no to an invitation (its link stops working)

```
usage: trainox_cli.py invites decline [-h] [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      INVITE
```

| option | meaning |
|---|---|
| INVITE | an invite id from `invites list`, or the link / token |

scope: browser · example: (not available to API keys — decline invitations in the web app)

### invites list

open invitations sent to your address

```
usage: trainox_cli.py invites list [-h] [--key TX_KEY] [--base-url URL]
                                   [--debug] [--json]
```

scope: read · example: python trainox_cli.py invites list

### invites revoke

revoke an invitation you sent (owner / admin)

```
usage: trainox_cli.py invites revoke [-h] -p PROJECT [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     INVITE_ID
```

| option | meaning |
|---|---|
| INVITE_ID | from `members list` |
| -p --project | project name or id |

scope: write · example: python trainox_cli.py invites revoke 12 -p helmets

### invites show

what accepting means (project, role, medical terms)

```
usage: trainox_cli.py invites show [-h] [--key TX_KEY] [--base-url URL]
                                   [--debug] [--json]
                                   INVITE
```

| option | meaning |
|---|---|
| INVITE | an invite id from `invites list`, or the link / token |

scope: read · example: python trainox_cli.py invites show 12

## label

open: print the boxes studio page of one picture (the part that needs a browser)

### label open

print (and with --open, open) the boxes studio URL for a picture

```
usage: trainox_cli.py label open [-h] [--open] [--app-url URL] [--key TX_KEY]
                                 [--base-url URL] [--debug] [--json]
                                 IMAGE_ID
```

| option | meaning |
|---|---|
| IMAGE_ID |  |
| --open | also open it in the default browser |
| --app-url | the web app's origin when it is not this server (TRAINOX_APP_URL) |

scope: read · example: python trainox_cli.py label open 501 --open

## labels

Labels, by coordinates (0–1 of the picture).

### labels add-box

a bounding box by coordinates

```
usage: trainox_cli.py labels add-box [-h] --class CLASS_ID --xywh N [N ...]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
                                     IMAGE_ID
```

| option | meaning |
|---|---|
| IMAGE_ID |  |
| --class |  |
| --xywh | x_center y_center width height, each 0–1 |

scope: write · example: python trainox_cli.py labels add-box 501 --class 12 --xywh 0.5 0.5 0.2 0.3

### labels add-polygon

a mask outline by coordinates

```
usage: trainox_cli.py labels add-polygon [-h] --class CLASS_ID --points "x,y
                                         x,y …" [--key TX_KEY]
                                         [--base-url URL] [--debug] [--json]
                                         IMAGE_ID
```

| option | meaning |
|---|---|
| IMAGE_ID |  |
| --class |  |
| --points | at least three x,y pairs, each 0–1 |

scope: write · example: python trainox_cli.py labels add-polygon 501 --class 12 --points "0.1,0.1 0.5,0.1 0.5,0.6"

### labels by-images

the labels of many pictures in one call

```
usage: trainox_cli.py labels by-images [-h] -p NAME -d DATASET --images IDS
                                       [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset |  |
| --images |  |

scope: read · example: python trainox_cli.py labels by-images -p helmets -d train --images 501,502

### labels delete

delete labels

```
usage: trainox_cli.py labels delete [-h] [--key TX_KEY] [--base-url URL]
                                    [--debug] [--json]
                                    LABEL_ID [LABEL_ID ...]
```

| option | meaning |
|---|---|
| LABEL_ID |  |

scope: write · example: python trainox_cli.py labels delete 9001 9002

### labels import

bulk-import JSON box or polygon labels scoped to a project

```
usage: trainox_cli.py labels import [-h] -p NAME [-d DATASET] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    FILE
```

| option | meaning |
|---|---|
| FILE | JSON file with [{image, label, x_center, y_center, width, height} or polygon points] |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset | optional target dataset to restrict image IDs |

scope: write · example: python trainox_cli.py labels import labels.json -p helmets

### labels list

the labels of one picture

```
usage: trainox_cli.py labels list [-h] [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
                                  IMAGE_ID
```

| option | meaning |
|---|---|
| IMAGE_ID |  |

scope: read · example: python trainox_cli.py labels list 501

### labels replace

replace a whole label (PUT)

```
usage: trainox_cli.py labels replace [-h] [--set KEY=VALUE] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     ID
```

| option | meaning |
|---|---|
| ID |  |
| --set |  |

scope: write · example: python trainox_cli.py labels replace 9001 --set label=12 --set x_center=0.5

### labels set-class

change the class of many labels at once

```
usage: trainox_cli.py labels set-class [-h] --to CLASS_ID [--from CLASS_ID]
                                       [-p NAME] [-d DATASET]
                                       [--images [IMAGE_ID ...]]
                                       [--ids [LABEL_ID ...]] [--key TX_KEY]
                                       [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| --to |  |
| --from |  |
| -p --project |  |
| -d --dataset |  |
| --images |  |
| --ids |  |

scope: write · example: python trainox_cli.py labels set-class --to 13 --from 12 -p helmets -d batch-2

### labels show

one label

```
usage: trainox_cli.py labels show [-h] [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
                                  ID
```

| option | meaning |
|---|---|
| ID |  |

scope: read · example: python trainox_cli.py labels show 9001

### labels update

change a label's class and/or box

```
usage: trainox_cli.py labels update [-h] [--class CLASS_ID] [--xywh [N ...]]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    LABEL_ID
```

| option | meaning |
|---|---|
| LABEL_ID |  |
| --class |  |
| --xywh |  |

scope: write · example: python trainox_cli.py labels update 9001 --class 13

## login

save your API key

```
usage: trainox_cli.py login [-h] [--key KEY] [--base-url URL] [--json]
```

scope: — · example: python trainox_cli.py login tx_live_…

## logout

forget the saved key

```
usage: trainox_cli.py logout [-h] [--json]
```

scope: — · example: python trainox_cli.py logout

## masks

masks of a volume: propagate one slice's mask to the next ones

### masks propagate

carry a mask to the adjacent slices of a series (no credits)

```
usage: trainox_cli.py masks propagate [-h] -p NAME --image ID --class NAME|ID
                                      [--direction {forward,back,both}]
                                      [--slices N] [--stop-iou 0-0.95]
                                      [--wait] [--idempotency-key KEY]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      SERIES
```

| option | meaning |
|---|---|
| SERIES |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --image | the slice whose mask is the seed |
| --class |  |
| --direction |  (one of: forward, back, both) |
| --slices | how many slices in total (default: the server's cap) |
| --stop-iou | stop when the overlap with the slice before falls below this |
| --wait | follow the job, one line per slice |
| --idempotency-key |  |

scope: run · example: python trainox_cli.py masks propagate 7 -p study --image 501 --class lesion --slices 8

## medical

medical imaging: terms, DICOM import, reports (research use only)

### medical export-coco

the labels as COCO JSON (research use only)

```
usage: trainox_cli.py medical export-coco [-h] -p NAME [--split SPLIT]
                                          [-o FILE] [--key TX_KEY]
                                          [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --split |  |
| -o --out | optional output JSON file path; omit to print COCO JSON |

scope: read · example: python trainox_cli.py medical export-coco -p ct-liver -o labels.json

### medical import

import a DICOM zip or folder (de-identified on the server)

```
usage: trainox_cli.py medical import [-h] [--via-storage] -p PROJECT
                                     [--dataset DATASET] [--window WINDOW]
                                     [--windows WINDOWS] [--axis AXIS]
                                     [--labels LABELS] [--class-map CLASS_MAP]
                                     [--stride-s STRIDE_S] [--every-n EVERY_N]
                                     [--max-frames MAX_FRAMES]
                                     [--auto-release] [--wait] [-y]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json] [--idempotency-key KEY]
                                     {dicom,nifti,video,wsi} source
```

| option | meaning |
|---|---|
| --via-storage | large files: upload the bytes to storage first (a presigned PUT), then import by key |
| KIND |  (one of: dicom, nifti, video, wsi) |
| SOURCE | a .zip, a single file, or a folder (zipped here) |
| -p --project |  |
| --dataset | dataset name, id or split (default: train) |
| --window | CT preset: lung \| bone \| soft_tissue \| brain \| auto (default: the file's) |
| --windows | several windows at once, comma list → one picture per window of the same slice (CT) |
| --axis | nifti: axial (default) \| coronal \| sagittal |
| --labels | nifti: a label volume (segmentation mask) beside the image volume |
| --class-map | nifti: JSON file {"1": "liver", "2": "tumour"} naming the label values |
| --stride-s | video: keep one frame every N seconds (default 1.0) |
| --every-n | video: keep every Nth frame instead of a time stride |
| --max-frames | video: stop after this many kept frames (server cap applies) |
| --auto-release | release without the report step |
| --wait | watch until it ends; exit 0 done, 2 partial, 3 failed, 4 cancelled |
| -y --yes | accept the terms without asking |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: write · example: python trainox_cli.py medical import dicom ./scans.zip -p study --wait

### medical import-coco

labels from a COCO JSON file

```
usage: trainox_cli.py medical import-coco [-h] -p NAME
                                          [--mode {merge,replace}]
                                          [--key TX_KEY] [--base-url URL]
                                          [--debug] [--json]
                                          FILE
```

| option | meaning |
|---|---|
| FILE |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --mode |  (one of: merge, replace) |

scope: write · example: python trainox_cli.py medical import-coco labels.json -p ct-liver

### medical imports

list | show | cancel | release | report  (put the ID right after the verb: imports show 12 -p NAME)

```
usage: trainox_cli.py medical imports [-h] -p PROJECT [--status STATUS]
                                      [--include-flagged] [-o OUT]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      {list,show,cancel,release,report} [id]
```

| option | meaning |
|---|---|
| VERB |  (one of: list, show, cancel, release, report) |
| ID |  |
| -p --project |  |
| --status | filter the list: queued,running,done,partial,failed,cancelled |
| --include-flagged | release pictures flagged for burned-in text too |
| -o --out | report: save the JSON here |

scope: read · example: python trainox_cli.py medical imports list -p study

### medical presign

a presigned PUT for a large medical file

```
usage: trainox_cli.py medical presign [-h] -p NAME [--kind KIND] --filename
                                      FILENAME --size-bytes SIZE_BYTES
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --kind |  |
| --filename |  |
| --size-bytes |  |

scope: write · example: python trainox_cli.py medical presign -p ct-liver --filename scan.zip --size-bytes 900000000

### medical terms

show or accept the de-identification terms

```
usage: trainox_cli.py medical terms [-h] -p PROJECT [-y] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    [{show,accept}]
```

| option | meaning |
|---|---|
| VERB |  (one of: show, accept) |
| -p --project |  |
| -y --yes |  |

scope: write · example: python trainox_cli.py medical terms accept -p study -y

## members

people in a project: list | invite | role | remove | leave | transfer | sharing | audit

```
usage: trainox_cli.py members [-h] [--key TX_KEY] [--base-url URL] [--debug]
                              [--json]
                              {list,invite,role,spending,remove,leave,transfer,sharing,audit}
                              ...
```

scope: read · example: python trainox_cli.py members list -p helmets

### members audit

the project's activity log (same as `audit list`)

```
usage: trainox_cli.py members audit [-h] -p PROJECT [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name or id |

scope: read · example: python trainox_cli.py members audit -p helmets

### members invite

invite an address as admin / editor / viewer (owner / admin)

```
usage: trainox_cli.py members invite [-h] [--role {,admin,editor,viewer}]
                                     [--confirm-admin] [--spend]
                                     [--monthly-cap N] -p PROJECT
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
                                     email
```

| option | meaning |
|---|---|
| EMAIL | the address to invite |
| --role | default editor (viewer in a medical project); admin: the owner only, with --confirm-admin (one of: , admin, editor, viewer) |
| --confirm-admin | you read `roles`: an admin deletes pictures, starts runs, manages editors and viewers |
| --spend | owner only: they may start paid runs billed to you |
| --monthly-cap | owner only, with --spend: at most N credits a calendar month (default: no limit) |
| -p --project | project name or id |

scope: write · example: python trainox_cli.py members invite ada@example.com --role editor -p helmets

### members leave

leave a project you are a member of

```
usage: trainox_cli.py members leave [-h] -p PROJECT [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name or id |

scope: write · example: python trainox_cli.py members leave -p helmets

### members list

who is in the project, in which role; open invitations (owner / admin)

```
usage: trainox_cli.py members list [-h] -p PROJECT [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name or id |

scope: read · example: python trainox_cli.py members list -p helmets --json

### members remove

remove a member (effective on their next request)

```
usage: trainox_cli.py members remove [-h] -p PROJECT [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     USER_ID
```

| option | meaning |
|---|---|
| USER_ID | from `members list` |
| -p --project | project name or id |

scope: write · example: python trainox_cli.py members remove 42 -p helmets

### members role

change a member's role (never the owner; not your own; admin: the owner only; needs `trainox login`, not an API key — V120)

```
usage: trainox_cli.py members role [-h] --role {admin,editor,viewer}
                                   [--confirm-admin] -p PROJECT [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   USER_ID
```

| option | meaning |
|---|---|
| USER_ID | from `members list` |
| --role |  (one of: admin, editor, viewer) |
| --confirm-admin | making someone admin: you read `roles` first |
| -p --project | project name or id |

scope: browser · example: (not available to API keys — change member roles in the web app)

### members sharing

show or set: viewers may export (spending is per person: members spending)

```
usage: trainox_cli.py members sharing [-h] [--viewer-can-export on|off] -p
                                      PROJECT [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
```

| option | meaning |
|---|---|
| --viewer-can-export |  (one of: on, off) |
| -p --project | project name or id |

scope: read · example: python trainox_cli.py members sharing -p helmets --viewer-can-export on

### members spending

owner only: may this member start paid runs billed to you, and a monthly limit (needs `trainox login`, not an API key — V120)

```
usage: trainox_cli.py members spending [-h] [--on] [--off] [--monthly-cap N]
                                       -p PROJECT [--key TX_KEY]
                                       [--base-url URL] [--debug] [--json]
                                       USER_ID
```

| option | meaning |
|---|---|
| USER_ID | from `members list` |
| --on | allow spending |
| --off | stop spending |
| --monthly-cap | credits per calendar month (0 = no limit) |
| -p --project | project name or id |

scope: browser · example: (not available to API keys — manage member spending in the web app)

### members transfer

offer ownership to an admin (it moves when they accept; needs `trainox login`, not an API key — V120)

```
usage: trainox_cli.py members transfer [-h] --to USER_ID [-y] -p PROJECT
                                       [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
```

| option | meaning |
|---|---|
| --to | an admin's user id |
| -y --yes | confirm the hand-over |
| -p --project | project name or id |

scope: browser · example: (not available to API keys — transfer project ownership in the web app)

## models

list your trained models, with their names

```
usage: trainox_cli.py models [-h] [-p NAME] [--key TX_KEY] [--base-url URL]
                             [--debug] [--json] [--activate ID]
                             [--upload FILE]
                             VERB ...
```

| option | meaning |
|---|---|
| -p --project | only this project's models (name or id). Leave it out to list every model you have, each with the project it was trained in |
| --activate | alias for `models set-default`: make this trained model the project default for Auto-Label, Auto-Seg, and /detect/ (needs -p); 'none' clears it |
| --upload | alias for `models upload`: upload your own permissive .safetensors weights as a model of the project (needs -p) |

scope: read · example: python trainox_cli.py models -p helmets

### models capabilities

approved permissive model families, tiers, licenses, and rights matrix

```
usage: trainox_cli.py models capabilities [-h]
                                          [--task {detect,segment,classification,segmentation-medical,interactive_segment,open_vocab_detect,semantic_search}]
                                          [--key TX_KEY] [--base-url URL]
                                          [--debug] [--json]
```

| option | meaning |
|---|---|
| --task | filter by capability (omit to list all) (one of: detect, segment, classification, segmentation-medical, interactive_segment, open_vocab_detect, semantic_search) |

scope: read · example: python trainox_cli.py models capabilities --task detect

### models compare

put 2–5 models side by side (ranked only when comparable)

```
usage: trainox_cli.py models compare [-h] [-p NAME] [--csv] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     [MODEL ...]
```

| option | meaning |
|---|---|
| MODEL | model ids or names (2–5) |
| -p --project | the project (name or id) |
| --csv | print the comparison as CSV |

scope: read · example: python trainox_cli.py models compare 66 67 -p helmets

### models errors

the pictures a model got wrong, opened as a saved list in the gallery

```
usage: trainox_cli.py models errors [-h] --class NAME [--kind {fp,fn,loc}]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    MODEL
```

| option | meaning |
|---|---|
| MODEL |  |
| --class |  |
| --kind | fp false alarm · fn miss · loc loose match (one of: fp, fn, loc) |

scope: read · example: python trainox_cli.py models errors 66 --class cat --kind fp

### models eval

the measured curves of one model: AP, ROC-AUC, ECE, suggested + stored thresholds

```
usage: trainox_cli.py models eval [-h] [--thresholds] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  MODEL
```

| option | meaning |
|---|---|
| MODEL |  |
| --thresholds | with --json, print the thresholds block instead |

scope: read · example: python trainox_cli.py models eval 66

### models export

convert a permissive .safetensors model (all 4 tasks) to ONNX (no credits)

```
usage: trainox_cli.py models export [-h]
                                    [--format {onnx,tensorrt,coreml,tflite}]
                                    [--profile {standard_onnx,phone_pwa}]
                                    [--imgsz PX] [--opset N] [--half] [--wait]
                                    [--no-wait] [--timeout SEC]
                                    [--idempotency-key KEY] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    MODEL
```

| option | meaning |
|---|---|
| MODEL |  |
| --format |  (one of: onnx, tensorrt, coreml, tflite) |
| --profile | ONNX profile: standard_onnx (desktop/server, default) or phone_pwa (<10 MB on D-FINE-Nano & MobileNetV3-Large only) (one of: standard_onnx, phone_pwa) |
| --imgsz | the picture size to trace at (default: what the model was trained at, else task default) |
| --opset | ONNX opset version |
| --half | half precision (fp16) |
| --wait | follow the job to terminal completion (default) |
| --no-wait | return immediately after queueing without waiting |
| --timeout | max seconds to wait before returning the accepted job snapshot (0 = default wait ceiling) |
| --idempotency-key |  |

scope: run · example: python trainox_cli.py models export 66 --format onnx --profile standard_onnx --wait

### models exports

the exports of one trained model, with their sanity numbers

```
usage: trainox_cli.py models exports [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
                                     MODEL
```

| option | meaning |
|---|---|
| MODEL |  |

scope: read · example: python trainox_cli.py models exports 66

### models formats

the deployment formats a model can be exported to

```
usage: trainox_cli.py models formats [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
```

scope: read · example: python trainox_cli.py models formats

### models rights

truthful rights record, LICENSE_NOTICE.txt, and export license metadata for a trained model

```
usage: trainox_cli.py models rights [-h] [--notice] [--include-ort-web]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    MODEL
```

| option | meaning |
|---|---|
| MODEL |  |
| --notice | print the deterministic LICENSE_NOTICE.txt text directly |
| --include-ort-web | include ONNX Runtime Web (MIT) browser runtime attribution |

scope: read · example: python trainox_cli.py models rights 66 --notice

### models set-default

make a trained model the project default for Auto-Label, Auto-Seg, and /detect/ ('none' clears it)

```
usage: trainox_cli.py models set-default [-h] -p NAME [--key TX_KEY]
                                         [--base-url URL] [--debug] [--json]
                                         MODEL
```

| option | meaning |
|---|---|
| MODEL | trained model id, or 'none' to clear the project default |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py models set-default 66 -p helmets

### models thresholds

the per-class thresholds Predict applies: stored + suggested

```
usage: trainox_cli.py models thresholds [-h] [--key TX_KEY] [--base-url URL]
                                        [--debug] [--json]
                                        MODEL
```

| option | meaning |
|---|---|
| MODEL |  |

scope: read · example: python trainox_cli.py models thresholds 66

### models thresholds-set

store per-class thresholds on a model (Predict and /detect/ apply them)

```
usage: trainox_cli.py models thresholds-set [-h] [--set CLASS=0-1]
                                            [--suggested] [--clear]
                                            [--key TX_KEY] [--base-url URL]
                                            [--debug] [--json]
                                            MODEL
```

| option | meaning |
|---|---|
| MODEL |  |
| --set | one class and its threshold, repeatable |
| --suggested | store the F1-optimal suggestion of every class |
| --clear | remove the stored thresholds |

scope: write · example: python trainox_cli.py models thresholds-set 66 --suggested

### models upload

upload permissive .safetensors model weights into a project

```
usage: trainox_cli.py models upload [-h] -p NAME [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    FILE
```

| option | meaning |
|---|---|
| FILE | path to a permissive .safetensors checkpoint |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py models upload ./best.safetensors -p helmets

### models zoo

the built-in models auto-label / auto-segmentation can use

```
usage: trainox_cli.py models zoo [-h] [-p NAME] [--key TX_KEY]
                                 [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | the project (name or id) |

scope: read · example: python trainox_cli.py models zoo

## notifications

the bell: list | read | prefs (which events are e-mailed)

### notifications list

newest first; * = unread

```
usage: trainox_cli.py notifications list [-h] [--unread] [--limit LIMIT]
                                         [--key TX_KEY] [--base-url URL]
                                         [--debug] [--json]
```

| option | meaning |
|---|---|
| --unread | only the unread ones |
| --limit | how many (1-200, default 50) |

scope: read · example: python trainox_cli.py notifications list --unread

### notifications prefs

show the per-event e-mail switches, or change them (write key)

```
usage: trainox_cli.py notifications prefs [-h] [--on EVENT] [--off EVENT]
                                          [--key TX_KEY] [--base-url URL]
                                          [--debug] [--json]
```

| option | meaning |
|---|---|
| --on | e-mail this event (repeatable) |
| --off | stop e-mailing this event (repeatable) |

scope: read · example: python trainox_cli.py notifications prefs --on predict_finished --off export_ready

### notifications prefs-set

replace every notification preference (PUT)

```
usage: trainox_cli.py notifications prefs-set [-h] [--set KEY=VALUE]
                                              [--key TX_KEY] [--base-url URL]
                                              [--debug] [--json]
```

| option | meaning |
|---|---|
| --set |  |

scope: write · example: python trainox_cli.py notifications prefs-set --set train_done=false

### notifications read

mark notifications read (ids, or --all)

```
usage: trainox_cli.py notifications read [-h] [--all] [--key TX_KEY]
                                         [--base-url URL] [--debug] [--json]
                                         [ids ...]
```

| option | meaning |
|---|---|
| IDS | notification ids from `notifications list` |
| --all | mark every notification read |

scope: write · example: python trainox_cli.py notifications read --all

## onboarding

project- & task-scoped getting-started checklist: show [--project P] [--task T] [--hide | --show]

### onboarding show

each step done or not, scoped to a project and task

```
usage: trainox_cli.py onboarding show [-h] [-p PROJECT]
                                      [--task {detect,segment,classify,segmentation-medical}]
                                      [--hide] [--show] [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name or id to scope progress to |
| --task | task to check readiness for (inferred from the project when omitted) (one of: detect, segment, classify, segmentation-medical) |
| --hide | hide the checklist in the app (write key) |
| --show | show it in the app again (write key) |

scope: read · example: python trainox_cli.py onboarding show --project helmets --task detect

## pack

the reproducibility pack of a trained model

### pack download

the pack as a zip (pack.json, methods.md, citation.bib, datasheet)

```
usage: trainox_cli.py pack download [-h] [-o FILE] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    MODEL
```

| option | meaning |
|---|---|
| MODEL |  |
| -o --out |  |

scope: read · example: python trainox_cli.py pack download 66 -o pack.zip

### pack show

the reproducibility pack of a trained model

```
usage: trainox_cli.py pack show [-h] [--key TX_KEY] [--base-url URL] [--debug]
                                [--json]
                                MODEL
```

| option | meaning |
|---|---|
| MODEL |  |

scope: read · example: python trainox_cli.py pack show 66 --json

### pack verify

does a pack still match the server? (exit 1 when it does not)

```
usage: trainox_cli.py pack verify [-h] [-p NAME] [--file pack.json|pack.zip]
                                  [--key TX_KEY] [--base-url URL] [--debug]
                                  [--json]
                                  MODEL
```

| option | meaning |
|---|---|
| MODEL |  |
| -p --project | optional project label (accepted for compatibility) |
| --file | the pack JSON or zip a reviewer holds; without it, the stored state |

scope: read · example: python trainox_cli.py pack verify 66 --file pack.json

## predict

run one of your models over an image, a dataset, a video or a folder (SPENDS CREDITS) — pass one of --image, --folder, --zip, --video, --dataset, or --all-images

```
usage: trainox_cli.py predict [-h] -p NAME
                              [-i PATH | --dataset NAME|ID | --all-images | --zip PATH | --folder PATH | --video PATH]
                              [--every N] [-m NAME] [-c 0-1] [--iou 0-1]
                              [--imgsz PX] [--classes A,B] [--outputs LIST]
                              [--heatmaps] [--max-credits N] [--run-again]
                              [-o PATH] [--show N] [-y] [--no-wait]
                              [--idempotency-key KEY] [--key TX_KEY]
                              [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -i --image | ONE picture, answered in seconds, no credits (max 12 MB) |
| --dataset | every image in one of the project's datasets (SPENDS CREDITS) |
| --all-images | every image in the project (SPENDS CREDITS) |
| --zip | a .zip of images from your disk (SPENDS CREDITS) |
| --folder | a folder of images from your disk, zipped here first (SPENDS CREDITS) |
| --video | a video from your disk: annotated mp4 + counts per second + JSON per frame (SPENDS CREDITS; a frame costs what an image costs) |
| --every | video lane: predict every Nth frame (default 1 = all; 30 is about one a second). The annotated video keeps the original clock. |
| -m --model | which of your trained models (name, id, or 'latest'). Default: latest |
| -c --conf | keep detections this confident or better (default 0.25) |
| --iou | batch lane: overlap above which two boxes are one detection (default 0.45) |
| --imgsz | batch lane: inference size, one of 320 640 960 1280 (default 640) |
| --classes | batch lane: only these class names (default: every class the model knows) |
| --outputs | batch lane: which files to make — json, zip, csv (default: all three). For --video, zip means the annotated mp4 and csv the per-second counts. |
| --heatmaps | batch lane, stills only: also write one 'where was the model looking' overlay per picture (heatmaps.zip). Indicative, not proof; costs one extra model pass per picture (V102 P8) |
| --max-credits | batch lane: refuse before starting if the hold would be above N |
| --run-again | batch lane: predict even if the same input, model and settings already ran and its files still exist (pays again) |
| -o --out | folder for the files this writes (default: this folder) |
| --show | how many detections to print (default 20) |
| -y --yes | do not ask before spending credits |
| --no-wait | start the job and exit instead of watching it |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py predict -p helmets --folder ./photos -y

## project

Make and manage projects.

### project archive

remove a project from the list (REVERSIBLE)

```
usage: trainox_cli.py project archive [-h] -p NAME [-y] [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -y --yes |  |

scope: write · example: python trainox_cli.py project archive -p helmets -y

### project archived

list archived projects

```
usage: trainox_cli.py project archived [-h] [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
```

scope: read · example: python trainox_cli.py project archived

### project create

make a new project

```
usage: trainox_cli.py project create [-h] [-d TEXT]
                                     [--task-type {object_detection,segmentation,classification}]
                                     [-y] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
                                     NAME
```

| option | meaning |
|---|---|
| NAME | the project name. Quote it if it has spaces: "Chest X-ray study" |
| -d --description |  |
| --task-type | default object_detection, same as the web app (one of: object_detection, segmentation, classification) |
| -y --yes | do not ask if the name is already taken |

scope: write · example: python trainox_cli.py project create "Chest X-ray study"

### project delete

Permanently destroy a project.

```
usage: trainox_cli.py project delete [-h] -p NAME [-y] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -y --yes | has no effect: there is nothing here to confirm |

scope: browser · example: (not available to API keys)

### project heldout

the held-out guard's integrity report

```
usage: trainox_cli.py project heldout [-h] -p NAME [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py project heldout -p helmets

### project modality

change the kind of pictures (a medical modality makes it research use only)

```
usage: trainox_cli.py project modality [-h] -p PROJECT [--key TX_KEY]
                                       [--base-url URL] [--debug] [--json]
                                       modality
```

| option | meaning |
|---|---|
| MODALITY |  |
| -p --project |  |

scope: write · example: python trainox_cli.py project modality -p helmets radiology

### project restore

bring an archived project back

```
usage: trainox_cli.py project restore [-h] -p NAME [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py project restore -p helmets

### project runs-on

where this project's GPU work runs; --set pins it to your own workers (owner only)

```
usage: trainox_cli.py project runs-on [-h] -p NAME
                                      [--set {,platform,own_worker}]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --set | pin to your own machines, or back to the platform fleet (one of: , platform, own_worker) |

scope: read · example: python trainox_cli.py project runs-on -p study

### project scope

how many pictures a run would touch, before starting it

```
usage: trainox_cli.py project scope [-h] -p NAME
                                    [--kind {auto_label,auto_segment,train,predict}]
                                    [--scope SCOPE] [--splits SPLITS]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --kind |  (one of: auto_label, auto_segment, train, predict) |
| --scope | unlabeled (default) \| all \| … |
| --splits | comma list: train,val,test |

scope: read · example: python trainox_cli.py project scope -p helmets --kind auto_label --splits train

### project scope-get

the scope preview (GET form)

```
usage: trainox_cli.py project scope-get [-h] -p NAME [--scope {unlabeled,all}]
                                        [--key TX_KEY] [--base-url URL]
                                        [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --scope |  (one of: unlabeled, all) |

scope: read · example: python trainox_cli.py project scope-get -p helmets

### project show

one project's counts, model and modality

```
usage: trainox_cli.py project show [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py project show -p helmets --json

### project terms

the research-use terms of a medical project (--accept)

```
usage: trainox_cli.py project terms [-h] -p NAME [--accept] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --accept |  |

scope: read · example: python trainox_cli.py project terms -p ct-liver

### project update

change the project row (--replace = PUT)

```
usage: trainox_cli.py project update [-h] -p NAME [--set KEY=VALUE]
                                     [--replace] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --set |  |
| --replace |  |

scope: write · example: python trainox_cli.py project update -p helmets --set description="site A"

## projects

list your projects

```
usage: trainox_cli.py projects [-h] [--key TX_KEY] [--base-url URL] [--debug]
                               [--json]
```

scope: read · example: python trainox_cli.py projects

## readers

several people label the SAME pictures blind; the disagreement becomes a report, the resolution becomes gold

### readers adjudicate

a reader's labels become the picture's gold, or --waive

```
usage: trainox_cli.py readers adjudicate [-h] -p NAME --image ID
                                         [--from-reader N] [--waive]
                                         [--key TX_KEY] [--base-url URL]
                                         [--debug] [--json]
                                         SET
```

| option | meaning |
|---|---|
| SET |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --image |  |
| --from-reader |  |
| --waive | no gold needed for this picture |

scope: write · example: python trainox_cli.py readers adjudicate 3 -p mri --image 410 --from-reader 1

### readers close

end the blind phase: labels freeze, the report opens

```
usage: trainox_cli.py readers close [-h] -p NAME [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    SET
```

| option | meaning |
|---|---|
| SET |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py readers close 3 -p mri

### readers consent

accept the research-use terms for my seat

```
usage: trainox_cli.py readers consent [-h] -p NAME [--key TX_KEY]
                                      [--base-url URL] [--debug] [--json]
                                      ASSIGNMENT
```

| option | meaning |
|---|---|
| ASSIGNMENT |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py readers consent 7 -p mri

### readers create

2-5 members read the same pictures without seeing each other

```
usage: trainox_cli.py readers create [-h] -p NAME --name NAME --dataset
                                     NAME|ID --reader USER_ID [--images ID,ID]
                                     [--count N] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --name |  |
| --dataset | where the pictures come from |
| --reader | a member's user id; repeat it, 2-5 readers |
| --images | exactly these pictures |
| --count | a random sample instead |

scope: write · example: python trainox_cli.py readers create -p mri --name "study 1" --dataset train --reader 12 --reader 15

### readers done

tick one picture as finished on my seat

```
usage: trainox_cli.py readers done [-h] -p NAME --image ID [--undo]
                                   [--key TX_KEY] [--base-url URL] [--debug]
                                   [--json]
                                   ASSIGNMENT
```

| option | meaning |
|---|---|
| ASSIGNMENT |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --image |  |
| --undo | untick it |

scope: write · example: python trainox_cli.py readers done 7 -p mri --image 410

### readers image

one picture of a closed set: every reader's boxes side by side

```
usage: trainox_cli.py readers image [-h] -p NAME --image ID [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    SET
```

| option | meaning |
|---|---|
| SET |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --image |  |

scope: read · example: python trainox_cli.py readers image 3 -p mri --image 410

### readers labels

my blind labels on one seat

```
usage: trainox_cli.py readers labels [-h] -p NAME [--image ID] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     ASSIGNMENT
```

| option | meaning |
|---|---|
| ASSIGNMENT |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --image |  |

scope: read · example: python trainox_cli.py readers labels 7 -p mri

### readers mark

one blind box on my seat

```
usage: trainox_cli.py readers mark [-h] -p NAME --image ID --class NAME|ID
                                   --box cx,cy,w,h [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   ASSIGNMENT
```

| option | meaning |
|---|---|
| ASSIGNMENT |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --image |  |
| --class |  |
| --box | normalised, the order a YOLO line uses |

scope: write · example: python trainox_cli.py readers mark 7 -p mri --image 410 --class lesion --box 0.4,0.5,0.2,0.3

### readers mine

my seats in this project

```
usage: trainox_cli.py readers mine [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py readers mine -p mri

### readers open

my way in: the studio link and my assignment id

```
usage: trainox_cli.py readers open [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   SET
```

| option | meaning |
|---|---|
| SET |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py readers open 3 -p mri

### readers promote-test

move the gold pictures into a split (held-out confirm applies)

```
usage: trainox_cli.py readers promote-test [-h] -p NAME --dataset NAME|ID
                                           [--confirm] [--key TX_KEY]
                                           [--base-url URL] [--debug] [--json]
                                           SET
```

| option | meaning |
|---|---|
| SET |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset |  |
| --confirm |  |

scope: write · example: python trainox_cli.py readers promote-test 3 -p mri --dataset test --confirm

### readers report

the agreement report (kappa, per-pair stats, disagreements)

```
usage: trainox_cli.py readers report [-h] -p NAME [--csv FILE] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     SET
```

| option | meaning |
|---|---|
| SET |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --csv | save the ranking as CSV instead |

scope: read · example: python trainox_cli.py readers report 3 -p mri

### readers sets

this project's reader sets (also the bare `readers`)

```
usage: trainox_cli.py readers sets [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py readers -p mri

### readers show

one set: status and per-reader progress

```
usage: trainox_cli.py readers show [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   SET
```

| option | meaning |
|---|---|
| SET |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py readers show 3 -p mri

### readers unmark

remove one of my blind boxes

```
usage: trainox_cli.py readers unmark [-h] -p NAME [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     LABEL
```

| option | meaning |
|---|---|
| LABEL |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py readers unmark 91 -p mri

## results

summary + the three files of a finished predict job

```
usage: trainox_cli.py results [-h] [-o PATH] [--key TX_KEY] [--base-url URL]
                              [--debug] [--json]
                              JOB
```

| option | meaning |
|---|---|
| JOB | the predict job id |
| -o --out | download the files into this folder (default: print the summary only) |

scope: read · example: python trainox_cli.py results 702 -o ./out

## review

Review what a model suggested.

```
usage: trainox_cli.py review [-h] [-p NAME] [--kind {label,seg}]
                             [--key TX_KEY] [--base-url URL] [--debug]
                             [--json]
                             VERB ...
```

| option | meaning |
|---|---|
| -p --project | the project (name or id) |
| --kind |  (one of: label, seg) |

scope: read · example: python trainox_cli.py review -p helmets

### review approve

turn every pending suggestion of these pictures into labels

```
usage: trainox_cli.py review approve [-h] [--kind {label,seg}]
                                     [--mode {merge,replace}] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     IMAGE_ID [IMAGE_ID ...]
```

| option | meaning |
|---|---|
| IMAGE_ID |  |
| --kind |  (one of: label, seg) |
| --mode |  (one of: merge, replace) |

scope: write · example: python trainox_cli.py review approve 501 502 -p helmets

### review approve-all

approve every pending suggestion (--kind label | segment; train split, held-out protected)

```
usage: trainox_cli.py review approve-all [-h] -p NAME [--kind {label,segment}]
                                         [-y] [--key TX_KEY] [--base-url URL]
                                         [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --kind |  (one of: label, segment) |
| -y --yes |  |

scope: write · example: python trainox_cli.py review approve-all -p helmets -y

### review approve-bulk

approve the listed pending auto-segment suggestion IDs (`--kind segment`)

```
usage: trainox_cli.py review approve-bulk [-h] -p NAME
                                          [--kind {segment,label}]
                                          [--key TX_KEY] [--base-url URL]
                                          [--debug] [--json]
                                          ID [ID ...]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| ID | auto-segment suggestion IDs to approve |
| --kind | suggestion type (default: segment) (one of: segment, label) |

scope: write · example: python trainox_cli.py review approve-bulk 501 502 -p helmets

### review delete

delete one suggestion

```
usage: trainox_cli.py review delete [-h] [--kind {label,segment}]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| --kind |  (one of: label, segment) |

scope: write · example: python trainox_cli.py review delete 501

### review edit

change a pending suggestion's class and/or box before approving

```
usage: trainox_cli.py review edit [-h] [--class CLASS_ID] [--xywh [N ...]]
                                  [--kind {label,seg}] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  SUGGESTION_ID
```

| option | meaning |
|---|---|
| SUGGESTION_ID |  |
| --class |  |
| --xywh |  |
| --kind |  (one of: label, seg) |

scope: write · example: python trainox_cli.py review edit 77 --class 12

### review history

who changed a picture's label status, when, from → to, with the comment

```
usage: trainox_cli.py review history [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
                                     IMAGE_ID
```

| option | meaning |
|---|---|
| IMAGE_ID |  |

scope: read · example: python trainox_cli.py review history 501 -p helmets

### review list

pictures by label status (needs_review by default) and 'N of M reviewed'

```
usage: trainox_cli.py review list [-h]
                                  [--status {needs_review,approved,rejected,labeled,unlabeled}]
                                  [--limit LIMIT] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| --status |  (one of: needs_review, approved, rejected, labeled, unlabeled) |
| --limit |  |

scope: read · example: python trainox_cli.py review list -p helmets --status needs_review

### review mark

set the label status of pictures: --as needs_review|approved|rejected|labeled

```
usage: trainox_cli.py review mark [-h] --as
                                  {needs_review,approved,rejected,labeled}
                                  [--comment COMMENT] [--series SERIES]
                                  [--key TX_KEY] [--base-url URL] [--debug]
                                  [--json]
                                  [IMAGE_ID ...]
```

| option | meaning |
|---|---|
| IMAGE_ID | picture ids (or a comma list) |
| --as |  (one of: needs_review, approved, rejected, labeled) |
| --comment | one line; required with --as rejected |
| --series | every slice of this series instead of ids |

scope: write · example: python trainox_cli.py review mark 501 502 -p helmets --as approved

### review pending-images

pictures with pending suggestions

```
usage: trainox_cli.py review pending-images [-h] -p NAME
                                            [--kind {label,segment}] [-n N]
                                            [--key TX_KEY] [--base-url URL]
                                            [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --kind |  (one of: label, segment) |
| -n --limit |  |

scope: read · example: python trainox_cli.py review pending-images -p helmets

### review reject

throw away the pending suggestions of these pictures

```
usage: trainox_cli.py review reject [-h] [--kind {label,seg}] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    IMAGE_ID [IMAGE_ID ...]
```

| option | meaning |
|---|---|
| IMAGE_ID |  |
| --kind |  (one of: label, seg) |

scope: write · example: python trainox_cli.py review reject 503 -p helmets

### review reject-all

reject every suggestion

```
usage: trainox_cli.py review reject-all [-h] -p NAME [--kind {label,segment}]
                                        [-y] [--key TX_KEY] [--base-url URL]
                                        [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --kind |  (one of: label, segment) |
| -y --yes |  |

scope: write · example: python trainox_cli.py review reject-all -p helmets -y

### review reject-pending

auto-segment: reject every pending suggestion

```
usage: trainox_cli.py review reject-pending [-h] -p NAME [-y] [--key TX_KEY]
                                            [--base-url URL] [--debug]
                                            [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -y --yes |  |

scope: write · example: python trainox_cli.py review reject-pending -p helmets -y

### review replace

replace a whole suggestion (PUT)

```
usage: trainox_cli.py review replace [-h] [--set KEY=VALUE]
                                     [--kind {label,segment}] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     ID
```

| option | meaning |
|---|---|
| ID |  |
| --set |  |
| --kind |  (one of: label, segment) |

scope: write · example: python trainox_cli.py review replace 501 --set label=12

### review show

one suggestion

```
usage: trainox_cli.py review show [-h] [--kind {label,segment}] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  ID
```

| option | meaning |
|---|---|
| ID |  |
| --kind |  (one of: label, segment) |

scope: read · example: python trainox_cli.py review show 501

### review summary

pending suggestions per dataset and class

```
usage: trainox_cli.py review summary [-h] -p NAME [--kind {label,segment}]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --kind |  (one of: label, segment) |

scope: read · example: python trainox_cli.py review summary -p helmets

## roles

what owner / admin / editor / viewer may do, in plain words

```
usage: trainox_cli.py roles [-h] [--key TX_KEY] [--base-url URL] [--debug]
                            [--json]
```

scope: read · example: python trainox_cli.py roles --json

## runs

your predict runs (newest first) and where their files are

```
usage: trainox_cli.py runs [-h] [-p NAME|ID] [-m NAME] [-n N] [--key TX_KEY]
                           [--base-url URL] [--debug] [--json]
                           [--delete-input ID]
                           VERB ...
```

| option | meaning |
|---|---|
| -p --project | only this project (name, id or unique part of a name) |
| -m --model | only runs of this model (needs -p; name, id or 'latest') |
| -n --limit | how many to list (default 20, max 200) |
| --delete-input | delete one uploaded predict input before it expires |

scope: read · example: python trainox_cli.py runs -p helmets

### runs cancel-try

cancel a 'Try this model' request

```
usage: trainox_cli.py runs cancel-try [-h] [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      ID
```

| option | meaning |
|---|---|
| ID |  |

scope: run · example: python trainox_cli.py runs cancel-try 9

### runs inputs

one uploaded prediction input

```
usage: trainox_cli.py runs inputs [-h] [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
                                  ID
```

| option | meaning |
|---|---|
| ID |  |

scope: read · example: python trainox_cli.py runs inputs 7

### runs preview

a prediction's preview through the server (handles JSON and binary ZIP/CSV previews)

```
usage: trainox_cli.py runs preview [-h]
                                   [--kind {,annotated_zip,per_second_csv,heatmaps_zip}]
                                   [-o FILE] [--key TX_KEY] [--base-url URL]
                                   [--debug] [--json]
                                   ID
```

| option | meaning |
|---|---|
| ID |  |
| --kind | preview output kind (default: annotated_zip) (one of: , annotated_zip, per_second_csv, heatmaps_zip) |
| -o --out | optional file path to save binary preview bytes |

scope: read · example: python trainox_cli.py runs preview 812

### runs show

one prediction run

```
usage: trainox_cli.py runs show [-h] [--key TX_KEY] [--base-url URL] [--debug]
                                [--json]
                                ID
```

| option | meaning |
|---|---|
| ID |  |

scope: read · example: python trainox_cli.py runs show 44

## sample

sample projects: create [--kind shapes|classes|slices] (synthetic, labeled, split, ready to train; no credits)

### sample create

draw a sample project from a fixed seed (no photos, nothing downloaded) — a background job with steps; --wait follows it

```
usage: trainox_cli.py sample create [-h] [--kind {shapes,classes,slices}]
                                    [--medical] [--wait] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    [--idempotency-key KEY]
```

| option | meaning |
|---|---|
| --kind | which sample: shapes = boxes and outlines, classes = one label per picture, slices = medical volumes (research use only). Default: shapes (one of: shapes, classes, slices) |
| --medical | the older spelling of --kind slices |
| --wait | follow the job and print every step until the project exists |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: write · example: python trainox_cli.py sample create --wait --kind classes

## search

find pictures by meaning: like this one, like a description, or look-alikes

### search diverse

the N pictures least like each other: label these first

```
usage: trainox_cli.py search diverse [-h] -p NAME [--dataset ID] [-n N]
                                     [--unlabeled] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset | only this dataset (the dataset page asks it this way) |
| -n --number |  |
| --unlabeled | only pictures that have no label yet |

scope: read · example: python trainox_cli.py search diverse -p helmets -n 50 --unlabeled

### search duplicates

groups of pictures the model cannot tell apart

```
usage: trainox_cli.py search duplicates [-h] -p NAME [--dataset ID]
                                        [--threshold 0.5-1.0] [--key TX_KEY]
                                        [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset | only this dataset (the dataset page asks it this way) |
| --threshold | how alike counts as the same picture (the measured default is 0.96) |

scope: read · example: python trainox_cli.py search duplicates -p helmets

### search embed

compute a vector for every picture that has none (no credits)

```
usage: trainox_cli.py search embed [-h] -p NAME [--dataset ID] [--wait]
                                   [--idempotency-key KEY] [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset | only this dataset |
| --wait | follow the job to the end |
| --idempotency-key |  |

scope: run · example: python trainox_cli.py search embed -p helmets --wait

### search like

pictures like this one

```
usage: trainox_cli.py search like [-h] -p NAME [--dataset ID] [--limit N]
                                  [--relative 0-1] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  IMAGE
```

| option | meaning |
|---|---|
| IMAGE |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset | only this dataset (the dataset page asks it this way) |
| --limit |  |
| --relative | keep what scores at least this fraction of the best (default 0.85; 0 = all) |

scope: read · example: python trainox_cli.py search like 501 -p helmets

### search status

how much of this project can be searched, and with what model

```
usage: trainox_cli.py search status [-h] -p NAME [--dataset ID] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset | only this dataset (the dataset page asks it this way) |

scope: read · example: python trainox_cli.py search status -p helmets

### search text

pictures like a description ("a ruler", "blurry")

```
usage: trainox_cli.py search text [-h] -p NAME [--dataset ID] [--limit N]
                                  [--relative 0-1] [--wait] [--timeout S]
                                  [--poll S] [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
                                  WORDS
```

| option | meaning |
|---|---|
| WORDS |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset | only this dataset (the dataset page asks it this way) |
| --limit |  |
| --relative | keep what scores at least this fraction of the best (default 0.85; 0 = all) |
| --wait | words used for the first time need a worker: follow that job and print the result |
| --timeout | how long --wait waits before giving up (default 60; exit 2) |
| --poll | how often --wait asks (default 1) |

scope: read · example: python trainox_cli.py search text "a ruler" -p helmets --wait

## seg

Smart Select (SAM 2.1) interactive masks: preview, status, refine, assign, discard, open

### seg assign

commit a succeeded Smart Select draft to ground-truth Label rows (never auto-approves)

```
usage: trainox_cli.py seg assign [-h] --class CLASS [-p PROJECT] [-d DATASET]
                                 [--image-id IMAGE_ID] [--create-class]
                                 [--labels-version V] [--key TX_KEY]
                                 [--base-url URL] [--debug] [--json]
                                 [--idempotency-key KEY]
                                 REQUEST_ID
```

| option | meaning |
|---|---|
| REQUEST_ID | succeeded Smart Select request id |
| --class | target class id or class name |
| -p --project | optional project guard (name or id) |
| -d --dataset | optional dataset guard (name or id) |
| --image-id | optional image guard |
| --create-class | create the class in the project if it does not exist |
| --labels-version | optional optimistic concurrency guard (X-Labels-Version) |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: write · example: python trainox_cli.py seg assign 77 --class 12

### seg discard

cancel an active Smart Select request or discard an uncommitted draft

```
usage: trainox_cli.py seg discard [-h] [-p PROJECT] [-d DATASET]
                                  [--image-id IMAGE_ID] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  REQUEST_ID
```

| option | meaning |
|---|---|
| REQUEST_ID | Smart Select request id to cancel or discard |
| -p --project | optional project guard (name or id) |
| -d --dataset | optional dataset guard (name or id) |
| --image-id | optional image guard |

scope: write · example: python trainox_cli.py seg discard 77

### seg open

print (and with --open, open) the masks studio URL for a picture

```
usage: trainox_cli.py seg open [-h] [--open] [--app-url URL] [--key TX_KEY]
                               [--base-url URL] [--debug] [--json]
                               IMAGE_ID
```

| option | meaning |
|---|---|
| IMAGE_ID |  |
| --open | also open it in the default browser |
| --app-url | the web app's origin when it is not this server (TRAINOX_APP_URL) |

scope: read · example: python trainox_cli.py seg open 501

### seg preview

run a SAM 2.1 Smart Select draft preview on one image (never writes Label rows)

```
usage: trainox_cli.py seg preview [-h] [-p PROJECT] [-d DATASET]
                                  [--point X,Y[:pos|neg]] [--box X1,Y1,X2,Y2]
                                  [--model MODEL_KEY] [--wait] [--no-wait]
                                  [--timeout SECONDS] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  [--idempotency-key KEY]
                                  IMAGE_ID
```

| option | meaning |
|---|---|
| IMAGE_ID | target picture id |
| -p --project | optional project guard (name or id) |
| -d --dataset | optional dataset guard (name or id) |
| --point | normalized [0..1] click point; repeat for multiple points (default positive) |
| --box | normalized [0..1] box prompt |
| --model | Smart Select model key (default sam2.1_hiera_small) |
| --wait | wait for the mask result (default unless --no-wait is given) |
| --no-wait | return immediately after queueing the draft request |
| --timeout | wait timeout in seconds (default 45) |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py seg preview 501 --point 0.42,0.43

### seg refine

refine an existing Smart Select draft with additional positive/negative points or a box

```
usage: trainox_cli.py seg refine [-h] [-p PROJECT] [-d DATASET]
                                 [--image-id IMAGE_ID] [--point X,Y[:pos|neg]]
                                 [--box X1,Y1,X2,Y2] [--replace-points]
                                 [--wait] [--no-wait] [--timeout SECONDS]
                                 [--key TX_KEY] [--base-url URL] [--debug]
                                 [--json] [--idempotency-key KEY]
                                 REQUEST_ID
```

| option | meaning |
|---|---|
| REQUEST_ID | previous Smart Select request id |
| -p --project | optional project guard (name or id) |
| -d --dataset | optional dataset guard (name or id) |
| --image-id | optional image guard |
| --point | normalized [0..1] refinement click (e.g. 0.4,0.5:neg); repeat for multiple points |
| --box | updated normalized [0..1] box prompt |
| --replace-points | replace prior prompt points instead of appending |
| --wait | wait for the refined mask result (default unless --no-wait is given) |
| --no-wait | return immediately after queueing the refinement |
| --timeout | wait timeout in seconds (default 45) |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py seg refine 77 --point 0.10,0.78:neg

### seg status

read status, polygons, bbox, cleanup diagnostics, and provenance of a Smart Select request

```
usage: trainox_cli.py seg status [-h] [-p PROJECT] [-d DATASET]
                                 [--image-id IMAGE_ID] [--wait]
                                 [--timeout SECONDS] [--key TX_KEY]
                                 [--base-url URL] [--debug] [--json]
                                 REQUEST_ID
```

| option | meaning |
|---|---|
| REQUEST_ID | Smart Select request id |
| -p --project | optional project guard (name or id) |
| -d --dataset | optional dataset guard (name or id) |
| --image-id | optional image guard |
| --wait | poll until the request reaches a terminal status |
| --timeout | wait timeout in seconds (default 45) |

scope: read · example: python trainox_cli.py seg status 77

## series

series of a medical project: list | show | rename | delete, and (V102 P4) view | planes | plane | crosshair | measure | finding | review

### series crosshair

where a point of one plane is in the other two

```
usage: trainox_cli.py series crosshair [-h] -p NAME
                                       [--plane {axial,coronal,sagittal}]
                                       [--index N] [--x X] [--y Y]
                                       [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
                                       ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --plane |  (one of: axial, coronal, sagittal) |
| --index |  |
| --x |  |
| --y |  |

scope: read · example: python trainox_cli.py series crosshair 7 -p study --plane coronal --index 12 --x 100 --y 40

### series delete

purge a series and its pictures (irreversible)

```
usage: trainox_cli.py series delete [-h] -p PROJECT [-y] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    [ID]
```

| option | meaning |
|---|---|
| ID |  |
| -p --project |  |
| -y --yes |  |

scope: write · example: python trainox_cli.py series delete 7 -p study -y

### series finding

a series-level label: --class NAME --value yes|no|WORD|none

```
usage: trainox_cli.py series finding [-h] -p NAME [--class NAME|ID]
                                     [--value yes|no|WORD|none] [--note TEXT]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
                                     ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --class |  |
| --value |  |
| --note |  |

scope: write · example: python trainox_cli.py series finding 7 -p study --class lesion --value yes

### series list

every series of this project

```
usage: trainox_cli.py series list [-h] -p PROJECT [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project |  |

scope: read · example: python trainox_cli.py series list -p study

### series measure

every label of a series in mm, and the volume per class

```
usage: trainox_cli.py series measure [-h] -p NAME [--class NAME]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
                                     ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --class |  |

scope: read · example: python trainox_cli.py series measure 7 -p study --json

### series plane

one cut of one plane, as a PNG

```
usage: trainox_cli.py series plane [-h] -p NAME
                                   [--plane {axial,coronal,sagittal}]
                                   [--index N] [-o FILE] [--window NAME]
                                   [--level 0-255] [--width 0-255]
                                   [--no-scale] [--force] [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --plane |  (one of: axial, coronal, sagittal) |
| --index |  |
| -o --out |  |
| --window | stored \| soft_tissue \| lung \| bone \| brain |
| --level |  |
| --width |  |
| --no-scale | do not stretch the stack axis by the slice spacing |
| --force | show the reformatted planes even when the quality rule says they are unreliable; do not measure on them |

scope: read · example: python trainox_cli.py series plane 7 -p study --plane coronal --index 12 -o cut.png

### series planes

the three planes this series can show

```
usage: trainox_cli.py series planes [-h] -p NAME [--force] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --force | show the reformatted planes even when the quality rule says they are unreliable; do not measure on them |

scope: read · example: python trainox_cli.py series planes 7 -p study

### series rename

give a series another label

```
usage: trainox_cli.py series rename [-h] -p PROJECT [--label LABEL]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    [ID]
```

| option | meaning |
|---|---|
| ID |  |
| -p --project |  |
| --label | the new label |

scope: write · example: python trainox_cli.py series rename 7 -p study --label "Chest CT"

### series review

the series' own review state

```
usage: trainox_cli.py series review [-h] -p NAME
                                    [--status {needs_review,approved,rejected,}]
                                    [--comment TEXT] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --status |  (one of: needs_review, approved, rejected, ) |
| --comment |  |

scope: write · example: python trainox_cli.py series review 7 -p study --status approved

### series show

one series: its geometry, window and pictures in order

```
usage: trainox_cli.py series show [-h] -p PROJECT [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
                                  [ID]
```

| option | meaning |
|---|---|
| ID |  |
| -p --project |  |

scope: read · example: python trainox_cli.py series show 7 -p study

### series view

one series whole: geometry, planes, measurements, its own labels

```
usage: trainox_cli.py series view [-h] -p NAME [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
                                  ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py series view 7 -p study --json

## source

somewhere your pictures already live (a bucket, a PACS), connected read-only: browse it, import from it, ask what is new

### source add

connect a bucket or a PACS read-only (secret from the ENVIRONMENT, sealed at rest)

```
usage: trainox_cli.py source add [-h] -p NAME [--kind {s3,dicomweb}]
                                 [--endpoint URL] [--bucket NAME]
                                 [--prefix PATH/] [--region NAME] [--url URL]
                                 [--key TX_KEY] [--base-url URL] [--debug]
                                 [--json]
                                 NAME
```

| option | meaning |
|---|---|
| NAME |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --kind |  (one of: s3, dicomweb) |
| --endpoint | s3: the endpoint, e.g. https://s3.amazonaws.com (GCS: https://storage.googleapis.com with an HMAC key) |
| --bucket |  |
| --prefix | the ONE prefix this source may read under |
| --region |  |
| --url | dicomweb: the DICOMweb root, e.g. https://pacs…/dicom-web |

scope: write · example: python trainox_cli.py source add "lab bucket" -p study --kind s3 --endpoint https://s3.amazonaws.com --bucket scans --prefix 2026/

### source browse

what the source holds (objects, or studies / one study's series)

```
usage: trainox_cli.py source browse [-h] -p NAME [--under PATH/] [--after KEY]
                                    [--study UID] [--modality CT|MR|…]
                                    [--date YYYYMMDD[-YYYYMMDD]] [--limit N]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --under | s3: list deeper under the prefix |
| --after | s3: page after this key |
| --study | dicomweb: this study's series |
| --modality | dicomweb: filter studies |
| --date | dicomweb: StudyDate filter |
| --limit |  |

scope: read · example: python trainox_cli.py source browse 3 -p study

### source import

fetch a selection and hand it to the existing importer

```
usage: trainox_cli.py source import [-h] -p NAME [-d DATASET]
                                    [--import-as {auto,dataset_zip,images}]
                                    [--object PATH] [--study UID]
                                    [--series UID] [--auto-release]
                                    [--confirm-deidentified]
                                    [--idempotency-key KEY] [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -d --dataset | target split for raw images or DICOM (optional for dataset_zip or 0-dataset projects) |
| --import-as | auto (detect YOLO dataset ZIP, raw images, or DICOM) \| dataset_zip (YOLO/class-folder archive) \| images (raw pictures into a split) (one of: auto, dataset_zip, images) |
| --object | s3: one object under the prefix, repeatable |
| --study | dicomweb: the study |
| --series | dicomweb: the series to fetch |
| --auto-release | medical: release into the dataset without the manual review stop |
| --confirm-deidentified | medical: the once-per-project de-identification statement |
| --idempotency-key |  |

scope: write · example: python trainox_cli.py source import 3 -p study -d train --object 2026/a.jpg --object 2026/b.jpg

### source list

this project's connected data sources (never a secret)

```
usage: trainox_cli.py source list [-h] -p NAME [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py source list -p study

### source recheck

what is NEW since the last look (no scheduled sync — you ask)

```
usage: trainox_cli.py source recheck [-h] -p NAME [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py source recheck 3 -p study

### source revoke

cut a source off (its import history stays)

```
usage: trainox_cli.py source revoke [-h] -p NAME [--key TX_KEY]
                                    [--base-url URL] [--debug] [--json]
                                    ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: write · example: python trainox_cli.py source revoke 3 -p study

### source test

one real read-only call: can Trainox see it?

```
usage: trainox_cli.py source test [-h] -p NAME [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
                                  ID
```

| option | meaning |
|---|---|
| ID |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py source test 3 -p study

## spending

spending requests: request [--cap N] | requests | approve ID [--cap N] | decline ID | withdraw ID

### spending approve

owner only: switch spending on for the asker (--cap N: the monthly limit, 0 = none; needs `trainox login`, not an API key — V120)

```
usage: trainox_cli.py spending approve [-h] [--cap N] [--note NOTE] -p PROJECT
                                       [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
                                       REQUEST_ID
```

| option | meaning |
|---|---|
| REQUEST_ID | from `spending requests` |
| --cap | credits per month (default: the asked-for one; 0 = none) |
| --note | a sentence the member reads |
| -p --project | project name or id |

scope: browser · example: (not available to API keys — approve spending requests in the web app)

### spending decline

owner only: decline with --note

```
usage: trainox_cli.py spending decline [-h] [--note NOTE] -p PROJECT
                                       [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
                                       REQUEST_ID
```

| option | meaning |
|---|---|
| REQUEST_ID | from `spending requests` |
| --note | a sentence the member reads |
| -p --project | project name or id |

scope: write · example: python trainox_cli.py spending decline 7 -p helmets --note "not this month"

### spending request

ask the owner for spending access, or (--cap N) a higher monthly limit

```
usage: trainox_cli.py spending request [-h] [--cap N] [--message MESSAGE] -p
                                       PROJECT [--key TX_KEY] [--base-url URL]
                                       [--debug] [--json]
```

| option | meaning |
|---|---|
| --cap | ask for this many credits per month |
| --message | a sentence for the owner |
| -p --project | project name or id |

scope: write · example: python trainox_cli.py spending request -p helmets --cap 500 --message "for the cat model"

### spending requests

list the requests (the owner / admins: all; a member: own)

```
usage: trainox_cli.py spending requests [-h] -p PROJECT [--key TX_KEY]
                                        [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name or id |

scope: read · example: python trainox_cli.py spending requests -p helmets

### spending withdraw

take back your own open request

```
usage: trainox_cli.py spending withdraw [-h] -p PROJECT [--key TX_KEY]
                                        [--base-url URL] [--debug] [--json]
                                        REQUEST_ID
```

| option | meaning |
|---|---|
| REQUEST_ID | from `spending requests` |
| -p --project | project name or id |

scope: write · example: python trainox_cli.py spending withdraw 7 -p helmets

## split

automatic train / valid / test split: preview | apply | undo

### split apply

apply the plan (moves rows only; undo within the window)

```
usage: trainox_cli.py split apply [-h] -p NAME [--ratio RATIO] [--seed SEED]
                                  [--include-negatives] [--keep-test]
                                  [--confirm-replace-test] [-y] [--key TX_KEY]
                                  [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --ratio | train/valid/test percentages (default 70/20/10) |
| --seed | default: the project id (stored with the split) |
| --include-negatives | also split pictures marked as empty |
| --keep-test | keep the existing test split frozen; split the rest |
| --confirm-replace-test | allow changing a non-empty test split |
| -y --yes |  |

scope: write · example: python trainox_cli.py split apply -p helmets --ratio 70/20/10 --keep-test -y

### split preview

show the plan (counts, class table, warnings); changes nothing

```
usage: trainox_cli.py split preview [-h] -p NAME [--ratio RATIO] [--seed SEED]
                                    [--include-negatives] [--keep-test]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --ratio | train/valid/test percentages (default 70/20/10) |
| --seed | default: the project id (stored with the split) |
| --include-negatives | also split pictures marked as empty |
| --keep-test | keep the existing test split frozen; split the rest |

scope: read · example: python trainox_cli.py split preview -p helmets --ratio 70/20/10 --seed 7

### split state

the current automatic split

```
usage: trainox_cli.py split state [-h] -p NAME [--key TX_KEY] [--base-url URL]
                                  [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py split state -p helmets

### split undo

undo the latest automatic split

```
usage: trainox_cli.py split undo [-h] -p NAME [--run ID] [--key TX_KEY]
                                 [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --run | a split run id (default: the latest) |

scope: write · example: python trainox_cli.py split undo -p helmets

## status

what is running

```
usage: trainox_cli.py status [-h] [-p NAME] [--job ID] [-f] [--limit N]
                             [--status STATE] [--kind KIND] [--key TX_KEY]
                             [--base-url URL] [--debug] [--json]
                             VERB ...
```

| option | meaning |
|---|---|
| -p --project |  |
| --job | one job instead of the list |
| -f --follow | with --job, watch it to the end |
| --limit |  |
| --status | queued \| running \| succeeded \| failed \| canceled, or 'active' for anything not finished |
| --kind | train \| auto_label \| auto_segment \| export_dataset \| import_dataset |

scope: read · example: python trainox_cli.py status --json

### status cancel-preview

what cancelling a job would cost / refund

```
usage: trainox_cli.py status cancel-preview [-h] [--key TX_KEY]
                                            [--base-url URL] [--debug]
                                            [--json]
                                            ID
```

| option | meaning |
|---|---|
| ID |  |

scope: read · example: python trainox_cli.py status cancel-preview 812

### status medical

a medical import as Activity shows it

```
usage: trainox_cli.py status medical [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
                                     N
```

| option | meaning |
|---|---|
| N |  |

scope: read · example: python trainox_cli.py status medical 3

## storage

Metered storage settings

### storage enable

Opt in to paid storage at the account storage rate

```
usage: trainox_cli.py storage enable [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
```

scope: run · example: python trainox_cli.py storage enable

### storage status

show storage usage and metering

```
usage: trainox_cli.py storage status [-h] [--key TX_KEY] [--base-url URL]
                                     [--debug] [--json]
```

scope: read · example: python trainox_cli.py storage status

## train

train a model  (SPENDS CREDITS)

```
usage: trainox_cli.py train [-h] -p NAME
                            [-m {fast,balanced,accurate,n,s,m,l,x}]
                            [--from MODEL] [--check] [--ack CODE[,CODE]]
                            [-e N] [--imgsz PX] [--lr0 LR]
                            [--task {detect,segment,segmentation-medical,classification}]
                            [--arch {,dfine_nano,dfine_small,dfine_large,maskrcnn_mobilenet_v3_large_fpn_v2,maskrcnn_resnet50_fpn_v2,mobilenet_v3_large,convnext_tiny,scratch_cnn,unet2d,unet_scratch,resnet34_unet}]
                            [-o PATH] [--version V] [--patience N]
                            [--augment {,none,light,standard,strong,custom}]
                            [--augment-custom JSON] [--allow-flips]
                            [--allow-anatomical-flips] [--preprocess OPTS]
                            [--include-rejected] [-y] [--no-wait]
                            [--idempotency-key KEY] [--key TX_KEY]
                            [--base-url URL] [--debug] [--json]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -m --model | size tier: fast \| balanced \| accurate (aliases: n/s/m/l/x; default fast). Not used with --from (one of: fast, balanced, accurate, n, s, m, l, x) |
| --from | continue training one of YOUR models instead of starting fresh: a name, an id, or 'latest'. Its size and task are taken from that model |
| --check | with --from: print what you should know before continuing from that model and exit WITHOUT starting. 0 = nothing to say, 2 = warnings to read, 1 = a blocking problem |
| --ack | with --from: the warning codes you have read (FT_CLASS_ADDED, FT_FEWER_PICTURES, …). A blocking problem can never be acknowledged |
| -e --epochs | passes over the data, 1-300 (default: 50 fresh, 15 with --from) |
| --imgsz | image size (default: parent's trained size with --from, else task default 640/256/128) |
| --lr0 | optional initial learning rate in [1e-6, 0.05] (omit for the task's cold-start or fine-tune default) |
| --task | boxes (D-FINE) · outlines (Mask R-CNN v2) · medical volumes (UNet2D / ResNet34-UNet, RUO) · one label per picture (MobileNetV3 / ConvNeXt); incompatible tasks return 409 task_mismatch (default detect) (one of: detect, segment, segmentation-medical, classification) |
| --arch | optional explicit architecture override (e.g. mobilenet_v3_large, convnext_tiny, scratch_cnn, unet2d, resnet34_unet) (one of: , dfine_nano, dfine_small, dfine_large, maskrcnn_mobilenet_v3_large_fpn_v2, maskrcnn_resnet50_fpn_v2, mobilenet_v3_large, convnext_tiny, scratch_cnn, unet2d, unet_scratch, resnet34_unet) |
| -o --out | folder or .safetensors path to save the weights when it finishes, e.g. ./models |
| --version | train on this dataset version (3, v3, #41 or latest); default: the current pictures, frozen as a version automatically |
| --patience | stop when the validation score has not improved for N epochs (0-300, default 30; 0 = never stop early). Prevents wasted time and overfitting |
| --augment | train-time augmentation preset (default standard; light for a medical project) (one of: , none, light, standard, strong, custom) |
| --augment-custom | with --augment custom: the trainer settings, e.g. '{"fliplr": 0.5, "scale": 0.3}' |
| --allow-flips | medical projects: allow left-right / up-down flips |
| --allow-anatomical-flips | medical projects: explicit anatomical consent to enable horizontal/vertical flips (off by default including Custom) |
| --preprocess | e.g. resize=fit,grayscale,auto_contrast=luminance (applied to training AND to predictions of the model); auto_contrast = off \| channel \| luminance (brightness only, keeps colours; preprocessing version 3); a bare auto_contrast = channel, as before |
| --include-rejected | also use the pictures of series marked Rejected, for THIS run only (V102.14.8; the decision is recorded on the job and on the version) |
| -y --yes | do not ask before spending credits |
| --no-wait | start the job and exit instead of watching it |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py train -p helmets --epochs 50 -y

## upload

Upload a dataset folder.

```
usage: trainox_cli.py upload [-h] -p NAME [--split {train,val,test}]
                             [--create] [-y] [--no-wait] [--chunk-mb MB]
                             [--parallel N] [--key TX_KEY] [--base-url URL]
                             [--debug] [--json]
                             FOLDER
```

| option | meaning |
|---|---|
| FOLDER | the dataset folder. Quote it if it has spaces. |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --split | send only this split (default: all of them) (one of: train, val, test) |
| --create | create a new non-numeric project if it does not exist |
| -y --yes | do not ask before uploading |
| --no-wait | queue the import and exit |
| --chunk-mb | part size in MB (1-90; default: the server's, 64) |
| --parallel | send N parts at once (default 1; 3 is a good choice on a fast link) |

scope: write · example: python trainox_cli.py upload ./my-dataset -p helmets

## usage

where your credits went

```
usage: trainox_cli.py usage [-h] [--days N] [--ledger] [--limit N]
                            [--key TX_KEY] [--base-url URL] [--debug] [--json]
                            VERB ...
```

| option | meaning |
|---|---|
| --days | window for the breakdown (default 30) |
| --ledger | print the raw transaction rows instead |
| --limit | with --ledger, how many rows |

scope: read · example: python trainox_cli.py usage --days 30

### usage credit-requests

your pay-by-invoice requests

```
usage: trainox_cli.py usage credit-requests [-h] [--key TX_KEY]
                                            [--base-url URL] [--debug]
                                            [--json]
```

scope: read · example: python trainox_cli.py usage credit-requests

### usage deposits

your on-chain deposits, credited or not, each with one sentence

```
usage: trainox_cli.py usage deposits [-h] [--limit LIMIT]
                                     [--status {,credited,dust_zero,failed_sanity}]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json]
```

| option | meaning |
|---|---|
| --limit |  |
| --status |  (one of: , credited, dust_zero, failed_sanity) |

scope: read · example: python trainox_cli.py usage deposits --limit 20

### usage transactions

the credit ledger

```
usage: trainox_cli.py usage transactions [-h] [--key TX_KEY] [--base-url URL]
                                         [--debug] [--json]
```

scope: read · example: python trainox_cli.py usage transactions

## version

dataset versions: list | create | show | export

### version compare

two dataset versions side by side (accepts '9', '#9', 'v1', or 'latest')

```
usage: trainox_cli.py version compare [-h] -p NAME --with VERSION
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      VERSION
```

| option | meaning |
|---|---|
| VERSION | first version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest' |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --with | second version reference: database ID ('10' or '#10'), sequence number ('v2'), or 'latest' |

scope: read · example: python trainox_cli.py version compare 3 -p helmets --with 2

### version create

freeze the current labeled pictures and labels as a new version

```
usage: trainox_cli.py version create [-h] -p NAME [--name NAME] [--note NOTE]
                                     [--include-rejected] [--key TX_KEY]
                                     [--base-url URL] [--debug] [--json]
                                     [--idempotency-key KEY]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --name |  |
| --note |  |
| --include-rejected | freeze the pictures of series marked Rejected into this version too (V102.14.8; recorded on the version) |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: write · example: python trainox_cli.py version create -p helmets --name "after review"

### version export

export exactly one version (byte-reproducible archive)

```
usage: trainox_cli.py version export [-h] -p NAME
                                     [--format {yolo,yolo_seg,coco,voc,manifest,nifti_masks,dicom_seg}]
                                     [--no-images] [--no-wait] [-o DIR]
                                     [--key TX_KEY] [--base-url URL] [--debug]
                                     [--json] [--idempotency-key KEY]
                                     [VERSION]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| VERSION | dataset version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest' (default) |
| --format |  (one of: yolo, yolo_seg, coco, voc, manifest, nifti_masks, dicom_seg) |
| --no-images |  |
| --no-wait |  |
| -o --out |  |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: run · example: python trainox_cli.py version export -p helmets v3 --format coco -o ./out

### version list

the project's versions, newest first

```
usage: trainox_cli.py version list [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   [--idempotency-key KEY]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: read · example: python trainox_cli.py version list -p helmets

### version show

one version: split table, classes, missing pictures, difference from the previous

```
usage: trainox_cli.py version show [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   [--idempotency-key KEY]
                                   [VERSION]
```

| option | meaning |
|---|---|
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| VERSION | dataset version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest' (default) |
| --idempotency-key | send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back |

scope: read · example: python trainox_cli.py version show -p helmets v3 --json

## video

labelling a clip: the same object through its frames, and the export that carries which box is which

### video draw

draw one object on one frame (a keyframe)

```
usage: trainox_cli.py video draw [-h] -p NAME [--frame N] [--image ID] --class
                                 NAME|ID --box cx,cy,w,h [--track N]
                                 [--key TX_KEY] [--base-url URL] [--debug]
                                 [--json]
                                 CLIP
```

| option | meaning |
|---|---|
| CLIP |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --frame | its number in the clip |
| --image | or the picture's id |
| --class |  |
| --box | normalised, the order a YOLO line uses |
| --track | the object this is; leave it out for a new one |

scope: write · example: python trainox_cli.py video draw 7 -p site --frame 0 --class van --box 0.4,0.5,0.2,0.3

### video export

per-frame YOLO + a tracks JSON, as a zip

```
usage: trainox_cli.py video export [-h] -p NAME [-o FILE] [--no-guesses]
                                   [--key TX_KEY] [--base-url URL] [--debug]
                                   [--json]
                                   CLIP
```

| option | meaning |
|---|---|
| CLIP |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| -o --out |  |
| --no-guesses | leave the interpolated boxes out of the YOLO files |

scope: read · example: python trainox_cli.py video export 7 -p site -o tracks.zip

### video fill

fill the frames between a track's keyframes (every one a marked guess)

```
usage: trainox_cli.py video fill [-h] -p NAME --track N [--key TX_KEY]
                                 [--base-url URL] [--debug] [--json]
                                 CLIP
```

| option | meaning |
|---|---|
| CLIP |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --track |  |

scope: write · example: python trainox_cli.py video fill 7 -p site --track 1

### video import

sample a video into frames — any project, no consent step

```
usage: trainox_cli.py video import [-h] -p NAME [--dataset NAME]
                                   [--stride-s SECONDS] [--every-n N]
                                   [--max-frames N] [--auto-release] [--wait]
                                   [--idempotency-key KEY] [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   FILE
```

| option | meaning |
|---|---|
| FILE |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --dataset | dataset name, id or split (default: train) |
| --stride-s | keep one frame every N seconds (default 1.0) |
| --every-n | keep every Nth frame instead of a time stride |
| --max-frames |  |
| --auto-release | put the frames in the dataset without the report step |
| --wait | watch until it ends |
| --idempotency-key |  |

scope: write · example: python trainox_cli.py video import clip.mp4 -p site --every-n 5 --wait

### video predicted

what a finished video prediction saw: objects across frames, counts over time

```
usage: trainox_cli.py video predicted [-h] [--iou 0-1] [--skip N]
                                      [--key TX_KEY] [--base-url URL]
                                      [--debug] [--json]
                                      JOB
```

| option | meaning |
|---|---|
| JOB |  |
| --iou | how much two boxes must overlap to be the same object (default 0.3) |
| --skip | how many frames an object may be missed on and still be the same (default 2) |

scope: read · example: python trainox_cli.py video predicted 702

### video tracks

every object tracked through one clip

```
usage: trainox_cli.py video tracks [-h] -p NAME [--key TX_KEY]
                                   [--base-url URL] [--debug] [--json]
                                   CLIP
```

| option | meaning |
|---|---|
| CLIP |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |

scope: read · example: python trainox_cli.py video tracks 7 -p site

### video untrack

remove a track, or only the boxes nobody drew

```
usage: trainox_cli.py video untrack [-h] -p NAME --track N [--guesses-only]
                                    [--key TX_KEY] [--base-url URL] [--debug]
                                    [--json]
                                    CLIP
```

| option | meaning |
|---|---|
| CLIP |  |
| -p --project | project name (or id). 'test' finds 'test'; a partial name works if only one project matches |
| --track |  |
| --guesses-only | keep what you drew, throw away the straight line |

scope: write · example: python trainox_cli.py video untrack 7 -p site --track 1 --guesses-only

## wait

follow a job to the end, one line per step (exit 0 / 3 failed / 4 cancelled)

```
usage: trainox_cli.py wait [-h] [--key TX_KEY] [--base-url URL] [--debug]
                           [--json]
                           JOB
```

| option | meaning |
|---|---|
| JOB | the job id |

scope: read · example: python trainox_cli.py wait 812

## whoami

who the key belongs to

```
usage: trainox_cli.py whoami [-h] [--key TX_KEY] [--base-url URL] [--debug]
                             [--json]
```

scope: read · example: python trainox_cli.py whoami --json

## worker

run the GPU worker on your own machine: its tokens, and why it will not start

### worker doctor

can a worker here reach the server, and is its token live?

```
usage: trainox_cli.py worker doctor [-h] [--key TX_KEY] [--base-url URL]
                                    [--debug] [--json]
```

scope: read · example: python trainox_cli.py worker doctor

### worker token-create

STAFF ONLY (browser session only): mint the key a dedicated worker runs with for one account

```
usage: trainox_cli.py worker token-create [-h] [--for-user ID_OR_EMAIL]
                                          [--worker-id ID]
                                          [--tier {small,medium,large}]
                                          [--key TX_KEY] [--base-url URL]
                                          [--debug] [--json]
                                          NAME
```

| option | meaning |
|---|---|
| NAME |  |
| --for-user | the account the worker serves (required) |
| --worker-id | bind it to one worker_id and its two side lanes (required) |
| --tier | a label only: a rough size, and it changes nothing about scheduling (one of: small, medium, large) |

scope: browser · example: python trainox_cli.py worker token-create "the ward machine" --for-user 42 --worker-id ded-42-a

### worker token-revoke

stop a token now (browser session only; the worker holding it is refused on its next frame)

```
usage: trainox_cli.py worker token-revoke [-h] [--key TX_KEY] [--base-url URL]
                                          [--debug] [--json]
                                          ID
```

| option | meaning |
|---|---|
| ID |  |

scope: browser · example: python trainox_cli.py worker token-revoke 3

### worker tokens

the machines allowed to take this account's jobs (browser session only)

```
usage: trainox_cli.py worker tokens [-h] [--key TX_KEY] [--base-url URL]
                                    [--debug] [--json]
```

scope: browser · example: python trainox_cli.py worker tokens
