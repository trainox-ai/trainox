# Trainox API reference

Every /api/v1/ route with the methods it serves and the API-key scope each needs — generated from the URLconf and the scope table. The same facts as JSON: /api/v1/openapi.json.

## Authentication and scopes

Send the header X-API-Key: tx_live_… (keys are made in the app under Settings → API keys). Scopes are cumulative: read looks, write changes your data, run spends credits. A route marked browser is kept off every key on purpose (sign-in, key management, the staff console, paid-storage settings, invoice requests, delete forever). GET /api/v1/api-keys/self/ tells a script what its key may do.

## Errors, jobs and next_action

Every refusal is {"detail": one sentence, "code": a stable tag, "hint": what to do, "next_action": the request that moves you on}; the codes are listed in the error catalog (/guide/errors/). Work that takes time answers 202 with a job: poll GET /api/v1/jobs/<id>/ until status is succeeded / failed / canceled; results and downloads hang off the job. Starting calls accept Idempotency-Key, so a retry is safe.

## Pricing

Credits are held when a run starts and settled when it ends; a failed run is refunded. The public detect endpoint costs 0.05 credits per picture, flat. Training and bulk runs are estimated first (POST …/estimate/) and billed on the GPU seconds the worker reports.

## The public API in four requests

```
POST /api/v1/detect/  (X-API-Key, multipart image=…)          → 202 {job_id, poll, results, credits}
GET  /api/v1/jobs/<id>/                                          → status, progress
GET  /api/v1/jobs/<id>/results/                                  → 409 not_finished … then 200 {summary, outputs[]}
GET  <outputs[].url>                                            → the file (a short-lived link)
```

## Detect — the public API (one picture, flat price)

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/detect/ | run | One picture in, a job id out — the public API, priced flat per image; API keys only. |
| GET | /api/v1/detect/info/ | read | What one call to POST /api/v1/detect/ costs and allows, read from the server's knobs: credits per picture and per. |

## Jobs — poll, cancel, results

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/jobs/admin/credit-requests/ | browser | Staff: invoice / purchase-order requests (?status=open default \| all \| granted \| declined \| cancelled, ?limit=). |
| POST | /api/v1/jobs/admin/credit-requests/{pk}/decline/ | browser | Staff: decline an open request (JSON: `note`, shown to the requester). |
| POST | /api/v1/jobs/admin/credit-requests/{pk}/grant/ | browser | Staff: grant an open request. |
| GET | /api/v1/jobs/admin/deposits/ | browser | Staff: on-chain deposits — credited (PURCHASE) and the recorded-but-not-credited ones (dust_zero /. |
| GET | /api/v1/jobs/admin/early-access/ | browser | Staff only: list early-access requests (GET) or manually invite an email (POST). |
| POST | /api/v1/jobs/admin/early-access/ | browser | Staff only: list early-access requests (GET) or manually invite an email (POST). |
| PATCH | /api/v1/jobs/admin/early-access/{pk}/ | browser | Staff only: update status of an early-access request, optionally email or block domain/MX. |
| GET | /api/v1/jobs/admin/funnel-ops/ | browser | V132 — staff-only human telemetry summary (API keys refused 403 via server endpoint). |
| GET | /api/v1/jobs/admin/jobs/ | browser | Every user's jobs, newest first, with live metrics on the running ones. |
| POST | /api/v1/jobs/admin/jobs/{pk}/cancel/ | browser | Cancel ANY user's job. `?force=1` marks it canceled immediately and. |
| GET | /api/v1/jobs/admin/patterns/ | browser | Staff only: suspicious patterns around free credits — accounts from one address, brand-new admins, projects that changed owner more than once, the same model uploaded by several accounts, new members at their cap. Read-only; masked e-mails; nothing is blocked. |
| POST | /api/v1/jobs/admin/patterns/review/ | browser | Staff only: {key, note} — mark one report row reviewed, with a note other staff read. |
| GET | /api/v1/jobs/admin/users/ | browser | Users, grouped-by-email with their projects inside. |
| GET | /api/v1/jobs/admin/users/{pk}/ | browser | One user, completely. ?jobs= how many job rows (default 100, max 500). |
| POST | /api/v1/jobs/admin/users/{pk}/grant/ | browser | Staff-only (human session only; denied to all API keys by server endpoint):. |
| GET | /api/v1/jobs/admin/whoami/ | browser | Cheap gate for the frontend: any logged-in user may ask, staff get True. |
| GET | /api/v1/jobs/admin/workers/ | browser | One row per worker that has heart-beat in the last ~90s, with its live. |
| GET | /api/v1/jobs/medical-{iid}/ | read | V100 T3 — GET /jobs/medical-<n>/: a medical import in the job shape the Activity page reads. |
| POST | /api/v1/jobs/medical-{iid}/cancel/ | write | Cancel a queued or running medical import via its Activity id (POST /api/v1/jobs/medical-<id>/cancel/). |
| GET | /api/v1/jobs/my/ | read |  |
| GET | /api/v1/jobs/{pk}/ | read |  |
| GET | /api/v1/jobs/{pk}/cancel-preview/ | read | Tell the user what cancelling costs BEFORE they confirm it. |
| POST | /api/v1/jobs/{pk}/cancel/ | write |  |
| POST | /api/v1/jobs/{pk}/continue-import/ | browser | Re-queue a quota-stopped import against the archive already on disk. |
| GET | /api/v1/jobs/{pk}/download/ | read |  |
| GET | /api/v1/jobs/{pk}/export-download/ | read |  |
| GET | /api/v1/jobs/{pk}/results/ | read | The summary and fresh download links of a finished predict job (409 not_finished until then). |
| GET | /api/v1/jobs/{pk}/results/preview/ | read | Read ONE output of a finished predict job back through Django. |
| GET | /api/v1/jobs/{pk}/tracks/ | read | Read a finished video prediction's detections and turn them into tracks and a count per frame. |

## Medical — modality, consent, imports (DICOM, NIfTI, video, WSI), series, evaluation report, COCO (research use only)

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/medical/config/ | read | What this server offers for medical imaging: the modalities a project may declare, which import kinds are installed (DICOM, NIfTI, video, WSI), the caps, the consent text and its version. Read it first. Research use only. |
| GET | /api/v1/projects/{pk}/consent/ | read | GET: does this project need the de-identification confirmation, and have you given it. POST {confirm_deidentified: true}: give it (once per project). |
| POST | /api/v1/projects/{pk}/consent/ | write | GET: does this project need the de-identification confirmation, and have you given it. POST {confirm_deidentified: true}: give it (once per project). |
| GET | /api/v1/projects/{pk}/export-coco/ | read | COCO JSON of a project's labels (?split=test\|val\|train\|all) with per-image provenance in images[].trainox_meta and the test-set fingerprint in info.trainox. Research use only. |
| POST | /api/v1/projects/{pk}/import-coco/ | write | Import a COCO document's annotations onto this project's pictures (JSON body: the document, plus `mode` merge\|replace); pictures are matched by the export's provenance hash, then id, then file name. Answers the counts. Research use only. |
| GET | /api/v1/projects/{pk}/medical/imports/ | read | GET: this project's medical imports (?status=&kind=&page=&page_size=), newest first. POST: start one — multipart {file,…} or JSON {input_key,…}; `Idempotency-Key` header replays. Answers 202 with the row and `next_actions`. Research use only. |
| POST | /api/v1/projects/{pk}/medical/imports/ | write | GET: this project's medical imports (?status=&kind=&page=&page_size=), newest first. POST: start one — multipart {file,…} or JSON {input_key,…}; `Idempotency-Key` header replays. Answers 202 with the row and `next_actions`. Research use only. |
| POST | /api/v1/projects/{pk}/medical/imports/estimate/ | read | Before uploading: JSON {kind, size_bytes, source_items (files / frames / tiles you counted locally), params} → images to be created, caps hit, credits (0 in the pilot), balance. Never refuses, never spends. Research use only. |
| POST | /api/v1/projects/{pk}/medical/imports/presign/ | write | A presigned PUT for a large archive / volume / video / slide: JSON {kind, filename, size_bytes, content_type} → {url, key, headers}; then POST …/medical/imports/ with `input_key`. Research use only. |
| GET | /api/v1/projects/{pk}/medical/imports/{iid}/ | read | One medical import: status (queued → running → done \| partial \| failed \| cancelled), progress {seen, total, percent, stage, eta_seconds}, report summary, series[], next_actions[]. Research use only. |
| POST | /api/v1/projects/{pk}/medical/imports/{iid}/cancel/ | write | Cancel a queued or running import; converted-but-unreleased pictures are discarded and the archive is deleted. A finished import cannot be cancelled (409). Research use only. |
| POST | /api/v1/projects/{pk}/medical/imports/{iid}/release/ | write | Move a finished import's converted pictures into the dataset, in series order (JSON {include_flagged: false}); idempotent (`Idempotency-Key` honoured; a second call changes nothing). Charges the import when credits apply. Research use only. |
| GET | /api/v1/projects/{pk}/medical/imports/{iid}/report/ | read | The de-identification report of one import as a JSON document: profile and version, dropped-tag counts by group, rejected files by masked name and code, the burned-in-text summary, series. Research use only. |
| POST | /api/v1/projects/{pk}/readers/assignments/{aid}/consent/ | write | I accept the research-use terms for my seat (medical projects gate labelling on this). |
| GET | /api/v1/projects/{pk}/series/ | read | This project's series (a DICOM series, a NIfTI volume, a video, a slide): kind, modality, label, frame_count, live_frame_count, dataset. A series whose pictures have all been deleted is not listed. Research use only. |
| DELETE | /api/v1/projects/{pk}/series/{sid}/ | write | GET: one series with its geometry, window and its pictures in order (?page=&page_size=). PATCH {label, dataset}: rename / move. DELETE: purge the series and its pictures (irreversible). Research use only. |
| GET | /api/v1/projects/{pk}/series/{sid}/ | read | GET: one series with its geometry, window and its pictures in order (?page=&page_size=). PATCH {label, dataset}: rename / move. DELETE: purge the series and its pictures (irreversible). Research use only. |
| PATCH | /api/v1/projects/{pk}/series/{sid}/ | write | GET: one series with its geometry, window and its pictures in order (?page=&page_size=). PATCH {label, dataset}: rename / move. DELETE: purge the series and its pictures (irreversible). Research use only. |
| GET | /api/v1/projects/{pk}/series/{sid}/crosshair/ | read | Where a point of one plane is in the other two (and which stored picture it belongs to). |
| GET | /api/v1/projects/{pk}/series/{sid}/findings/ | read | GET: the series-level labels. POST {class_id, value, note}: set one ("this series contains a lesion": true). |
| POST | /api/v1/projects/{pk}/series/{sid}/findings/ | write | GET: the series-level labels. POST {class_id, value, note}: set one ("this series contains a lesion": true). |
| GET | /api/v1/projects/{pk}/series/{sid}/measurements/ | read | Every label of this series in millimetres: length, area per slice, and volume per class across the slices that. |
| GET | /api/v1/projects/{pk}/series/{sid}/overview/ | read | The whole-slide overview picture (the lowest pyramid level) of a slide series: a 302 to a short-lived link. Research use only. |
| GET | /api/v1/projects/{pk}/series/{sid}/planes/ | read | What the three-plane view can show: the planes with their counts and millimetres per pixel, the geometry, the. |
| GET | /api/v1/projects/{pk}/series/{sid}/planes/{plane}/{index}/ | read | One cut of one plane as a PNG. The stored plane is the picture itself; the other two are cut out of the stack. |
| POST | /api/v1/projects/{pk}/series/{sid}/propagate/ | run | POST {image_id, class_id, direction, slices, stop_iou}: carry the mask on one slice to the adjacent ones. |
| POST | /api/v1/projects/{pk}/series/{sid}/review/ | write | POST {status, comment}: the series' own review state — needs_review, approved, rejected, or "" to clear it. |
| GET | /api/v1/projects/{pk}/series/{sid}/tiles/{level}/{x}_{y}/ | read | One tile of a whole-slide series (`/tiles/<level>/<x>_<y>/`): a 302 to a short-lived link of the stored JPEG; 404 when that tile was blank glass (not stored). Research use only. |
| GET | /api/v1/projects/{pk}/series/{sid}/tracks/ | read | GET: every track in this clip. POST: draw one keyframe. |
| POST | /api/v1/projects/{pk}/series/{sid}/tracks/ | write | GET: every track in this clip. POST: draw one keyframe. |
| GET | /api/v1/projects/{pk}/series/{sid}/tracks/export/ | read | The clip as per-frame YOLO text plus one tracks JSON, in a zip. |
| POST | /api/v1/projects/{pk}/series/{sid}/tracks/{tid}/clear/ | write | Remove a track. `{"guesses_only": true}` keeps what the person drew and throws away the straight line. |
| POST | /api/v1/projects/{pk}/series/{sid}/tracks/{tid}/fill/ | write | Fill the frames between this track's keyframes with the straight line between them. |
| GET | /api/v1/trained-models/{pk}/evaluation/ | read | The held-out evaluation of one trained model with its provenance and the test-set fingerprint — ?as=json (default) \| csv \| citation. Research use only. |

## Projects — and everything that runs on one (train, predict, auto-label, export)

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/projects/ | read | Projects are always scoped to current user. |
| POST | /api/v1/projects/ | write | Projects are always scoped to current user. |
| DELETE | /api/v1/projects/{pk}.{format}/ | browser | DELETE project => archive (soft). |
| GET | /api/v1/projects/{pk}.{format}/ | browser | Projects are always scoped to current user. |
| PATCH | /api/v1/projects/{pk}.{format}/ | browser | Projects are always scoped to current user. |
| PUT | /api/v1/projects/{pk}.{format}/ | browser | Projects are always scoped to current user. |
| DELETE | /api/v1/projects/{pk}/ | write | DELETE project => archive (soft). |
| GET | /api/v1/projects/{pk}/ | read | Projects are always scoped to current user. |
| PATCH | /api/v1/projects/{pk}/ | write | Projects are always scoped to current user. |
| PUT | /api/v1/projects/{pk}/ | write | Projects are always scoped to current user. |
| GET | /api/v1/projects/{pk}/active-work.{format}/ | browser | What is running on this project right now. |
| GET | /api/v1/projects/{pk}/active-work/ | read | What is running on this project right now. |
| GET | /api/v1/projects/{pk}/active/ | read | The active-learning runs of the project, newest first (state only; open one for its list). |
| GET | /api/v1/projects/{pk}/active/estimate/ | read | What a "label next" or "label mistakes" check would cost: the pictures it predicts over and the predict estimate (nothing starts). |
| POST | /api/v1/projects/{pk}/active/mistakes/ | run | Find possible labeling mistakes: a trained model predicts over labeled pictures (valid + test by default) and confident disagreements with your labels are listed; nothing is changed. |
| POST | /api/v1/projects/{pk}/active/next/ | run | Find the pictures to label next: a trained model predicts over the unlabeled pictures (billed like any prediction) and the least certain come first, each with its reason. |
| GET | /api/v1/projects/{pk}/active/{rid}/ | read | One active-learning run: the predict job's state, then the ranked list with reasons, the gallery filter token, whether labels changed since (stale), next actions. |
| POST | /api/v1/projects/{pk}/active/{rid}/dismiss/ | write | Keep my label: hide one suggestion of a run (nothing about the labels changes). |
| GET | /api/v1/projects/{pk}/audit/ | read | The project's activity log, newest first: who did what (members, data, jobs, models, settings, refused. |
| GET | /api/v1/projects/{pk}/audit/{event_id}/trace/ | browser | The chain of grants behind one event: who gave its actor their role, who gave THEM theirs … up to the owner. |
| POST | /api/v1/projects/{pk}/augmentation/preview/ | read | Up to six example pictures of the project with an augmentation preset applied and their boxes moved with them (drawn on the server's CPU, nothing stored; an example, not the trainer's exact draw). |
| POST | /api/v1/projects/{pk}/auto-label.{format}/ | browser | Enqueue a bulk auto-label run over some of this project's images. |
| POST | /api/v1/projects/{pk}/auto-label/ | run | Enqueue a bulk auto-label run over some of this project's images. |
| POST | /api/v1/projects/{pk}/auto-seg.{format}/ | browser | Enqueue an auto-segmentation job for this project. |
| POST | /api/v1/projects/{pk}/auto-seg/ | run | Enqueue an auto-segmentation job for this project. |
| POST | /api/v1/projects/{pk}/autolabel/plan/ | read | Dry run of a "Describe what to find" description for auto-label: the plan in plain words, no job, no credits. |
| POST | /api/v1/projects/{pk}/autoseg/plan/ | read | Dry run of a "Describe what to find" description for auto-segmentation: the same plan as auto-label. |
| GET | /api/v1/projects/{pk}/datasets/{did}/health/ | read | The latest dataset health report of one dataset of the project. Never computes. |
| POST | /api/v1/projects/{pk}/datasets/{did}/health/refresh/ | read | Compute one dataset's health report again (200 inline, 202 + job when large). Free; honours Idempotency-Key. |
| GET | /api/v1/projects/{pk}/embeddings/ | read | GET: how much of this project is embedded. POST: embed the rest (202 + the job). |
| POST | /api/v1/projects/{pk}/embeddings/ | run | GET: how much of this project is embedded. POST: embed the rest (202 + the job). |
| POST | /api/v1/projects/{pk}/export-dataset/ | run |  |
| GET | /api/v1/projects/{pk}/export-yolo-manifest/ | read | Lightweight manifest for client-side YOLO export. |
| GET | /api/v1/projects/{pk}/export-yolo/ | run | Export whole project as a YOLO-style dataset zip:. |
| POST | /api/v1/projects/{pk}/export-yolo/ | run | Export whole project as a YOLO-style dataset zip:. |
| GET | /api/v1/projects/{pk}/health/ | read | The latest dataset health report of the project (state, stale flag, findings with a "show these images" token, next actions). Never computes. |
| POST | /api/v1/projects/{pk}/health/refresh/ | read | Compute the project's dataset health report again: 200 with the report when small, 202 with the job when large. Free; honours Idempotency-Key. |
| GET | /api/v1/projects/{pk}/heldout-integrity/ | read | How much of this project's val/test ground truth came from a model. |
| POST | /api/v1/projects/{pk}/image-filters/ | read | Make a saved list for this project from ids, a review status or a series (see the module docstring). |
| GET | /api/v1/projects/{pk}/images/diverse/ | read | `?n=50` — the n pictures least like each other. The ones to label first. |
| GET | /api/v1/projects/{pk}/images/duplicates/ | read | Groups of pictures the model cannot tell apart — which is what you want to know before you split. |
| GET | /api/v1/projects/{pk}/images/search/ | read | `?like=<image id>` finds pictures like that one; `?text=<words>` finds pictures like a description. |
| POST | /api/v1/projects/{pk}/import-dataset/ | write |  |
| GET | /api/v1/projects/{pk}/infer/estimate/ | read | Everything the Run form needs: the model, the source, the price, the. |
| POST | /api/v1/projects/{pk}/infer/start/ | run | Run a trained model over a dataset, the whole project, or an uploaded input (pictures, zip or video); holds the estimate, charges real GPU seconds. |
| DELETE | /api/v1/projects/{pk}/invites/{invite_id}/ | write | Revoke an open invitation. |
| GET | /api/v1/projects/{pk}/members/ | read | Who is in this project and in which role (owner, admin, editor, viewer); open invitations and full addresses. |
| POST | /api/v1/projects/{pk}/members/invite/ | write | Invite an address as admin, editor or viewer (medical projects default to viewer). The link works once, for the. |
| POST | /api/v1/projects/{pk}/members/leave/ | write | Leave this project (any member except the owner). |
| POST | /api/v1/projects/{pk}/members/transfer/ | browser | Offer ownership to an admin; they become owner when they accept, and you become an admin. |
| DELETE | /api/v1/projects/{pk}/members/{user_id}/ | write | Change a member's role (PATCH {role}) or remove them (DELETE). Never the owner; nobody changes their own role. |
| PATCH | /api/v1/projects/{pk}/members/{user_id}/ | browser | Change a member's role (PATCH {role}) or remove them (DELETE). Never the owner; nobody changes their own role. |
| GET | /api/v1/projects/{pk}/models/compare/ | read | Compare two to five trained models: provenance, val and test scores, a per-class table, time, credits and size; ranks them only when they were tested on the same pictures with the same classes (as=csv for a spreadsheet). |
| GET | /api/v1/projects/{pk}/my-allowance/ | read | What the project owner allows you here: can you spend, the monthly limit, used and remaining this month (from the ledger), the exact reset date, one plain sentence. The owner sees "billed to you"; a member never sees the owner's balance. |
| DELETE | /api/v1/projects/{pk}/purge.{format}/ | browser | Permanent delete the project:. |
| DELETE | /api/v1/projects/{pk}/purge/ | browser | Permanent delete the project:. |
| GET | /api/v1/projects/{pk}/readers/assignments/mine/ | read | My seats in this project — what the 'you have reading to do' strip asks. |
| POST | /api/v1/projects/{pk}/readers/assignments/{aid}/done/ | write | {image_id, done: true\|false} — my progress tick. A picture with no finding is still finishable. |
| GET | /api/v1/projects/{pk}/readers/sets/ | read | GET: this project's reader sets. POST: create one (owner / admin). |
| POST | /api/v1/projects/{pk}/readers/sets/ | write | GET: this project's reader sets. POST: create one (owner / admin). |
| GET | /api/v1/projects/{pk}/readers/sets/{sid}/ | read | One reader set whole: its state, seats with progress, and — once closed — what the report needs. |
| POST | /api/v1/projects/{pk}/readers/sets/{sid}/adjudicate/ | write | Resolve one picture: {image_id, from_reader: <position>} copies that reader's labels as the picture's. |
| POST | /api/v1/projects/{pk}/readers/sets/{sid}/close/ | write | End the blind phase. After this: labels frozen (`set_closed` on every write), report readable. |
| GET | /api/v1/projects/{pk}/readers/sets/{sid}/image/{iid}/ | read | One picture of a CLOSED set, every reader's boxes side by side — what the adjudication page draws. |
| POST | /api/v1/projects/{pk}/readers/sets/{sid}/open/ | write | My way into the studio: a fresh saved-list token for the set's pictures + my assignment id. |
| POST | /api/v1/projects/{pk}/readers/sets/{sid}/promote-test/ | write | Move the set's pictures (now carrying gold labels) into another dataset — the test-split candidate. |
| GET | /api/v1/projects/{pk}/readers/sets/{sid}/report/ | read | The agreement report. 409 `set_still_open` while readers are still blind. `?as=csv` downloads. |
| GET | /api/v1/projects/{pk}/review/ | read | The review queue of a project (default: needs_review, in id order, paged with `after`) and the progress. |
| POST | /api/v1/projects/{pk}/review/status/ | write | Set the label status of many pictures of this project at once — a list of ids (at most 5 000) or a whole. |
| GET | /api/v1/projects/{pk}/runs-on/ | read | GET: where this project's GPU work runs, with the owner's machines as one sentence. POST (owner only): pin it to your own workers, or back to the platform fleet. |
| POST | /api/v1/projects/{pk}/runs-on/ | write | GET: where this project's GPU work runs, with the owner's machines as one sentence. POST (owner only): pin it to your own workers, or back to the platform fleet. |
| GET | /api/v1/projects/{pk}/scope-preview.{format}/ | browser | How many images a bulk run would cover, and what it would cost. |
| POST | /api/v1/projects/{pk}/scope-preview.{format}/ | browser | How many images a bulk run would cover, and what it would cost. |
| GET | /api/v1/projects/{pk}/scope-preview/ | read | How many images a bulk run would cover, and what it would cost. |
| POST | /api/v1/projects/{pk}/scope-preview/ | read | How many images a bulk run would cover, and what it would cost. |
| POST | /api/v1/projects/{pk}/set-active-model/ | write | Pick which trained model is this project's default (or clear with null). |
| GET | /api/v1/projects/{pk}/sharing/ | read | The sharing switches (all off by default): members may start paid runs (billed to the owner; owner only) and. |
| PATCH | /api/v1/projects/{pk}/sharing/ | write | The sharing switches (all off by default): members may start paid runs (billed to the owner; owner only) and. |
| GET | /api/v1/projects/{pk}/sources/ | read | GET: this project's connected data sources. POST: connect one (credentials sealed at rest). |
| POST | /api/v1/projects/{pk}/sources/ | write | GET: this project's connected data sources. POST: connect one (credentials sealed at rest). |
| GET | /api/v1/projects/{pk}/sources/{sid}/browse/ | read | What the source holds: a bucket's objects under the prefix, or a PACS's studies / one study's series. |
| POST | /api/v1/projects/{pk}/sources/{sid}/import/ | write | Fetch a selection from the source and hand it to the existing importer, as a job with steps. |
| POST | /api/v1/projects/{pk}/sources/{sid}/recheck/ | read | What is NEW since the last look — and this look is remembered. Checking runs on demand. |
| POST | /api/v1/projects/{pk}/sources/{sid}/revoke/ | write | Cut a source off. The row and the imports it produced stay explainable; only use stops. |
| POST | /api/v1/projects/{pk}/sources/{sid}/test/ | read | One real read-only call: can Trainox see the bucket / the PACS, and what did it find?. |
| GET | /api/v1/projects/{pk}/spending-requests/ | read | GET: spending requests of this project (the owner and admins see all; a member their own). POST {kind: access\|cap, requested_cap, message}: ask the owner for spending access or a higher monthly limit — one open request per member; the owner is notified. Honours Idempotency-Key. |
| POST | /api/v1/projects/{pk}/spending-requests/ | write | GET: spending requests of this project (the owner and admins see all; a member their own). POST {kind: access\|cap, requested_cap, message}: ask the owner for spending access or a higher monthly limit — one open request per member; the owner is notified. Honours Idempotency-Key. |
| POST | /api/v1/projects/{pk}/spending-requests/{rid}/approve/ | browser | approve {monthly_cap, note} / decline {note} (owner only; audited; the member is told) · withdraw (the member who asked). |
| POST | /api/v1/projects/{pk}/spending-requests/{rid}/decline/ | write | approve {monthly_cap, note} / decline {note} (owner only; audited; the member is told) · withdraw (the member who asked). |
| POST | /api/v1/projects/{pk}/spending-requests/{rid}/withdraw/ | write | approve {monthly_cap, note} / decline {note} (owner only; audited; the member is told) · withdraw (the member who asked). |
| GET | /api/v1/projects/{pk}/split/ | read | The project's split right now (pictures per split), the last automatic splits and whether one can be undone. |
| POST | /api/v1/projects/{pk}/split/apply/ | write | Apply a previewed split: moves pictures between the project's split datasets (rows only, no file is copied); needs the preview's token. Honours Idempotency-Key. |
| POST | /api/v1/projects/{pk}/split/preview/ | read | Plan a seeded train / valid / test split (groups kept together, classes balanced) without changing anything; returns the plan and its token. |
| POST | /api/v1/projects/{pk}/split/undo/ | write | Undo an automatic split (the latest, or run_id) within its undo window: the pictures it moved and that are still where it put them go back. |
| GET | /api/v1/projects/{pk}/terms/ | read | Medical projects: each member accepts the research-use-only terms for themselves (GET: the text and whether. |
| POST | /api/v1/projects/{pk}/terms/ | write | Medical projects: each member accepts the research-use-only terms for themselves (GET: the text and whether. |
| POST | /api/v1/projects/{pk}/train/ | run |  |
| GET | /api/v1/projects/{pk}/train/estimate/ | read | Everything the train page needs to render honestly: dataset readiness,. |
| GET | /api/v1/projects/{pk}/versions/ | read | GET: the project's dataset versions, newest first. POST: freeze the current labeled pictures and their labels as a new version (or return the latest identical one, deduplicated=true). Honours Idempotency-Key. |
| POST | /api/v1/projects/{pk}/versions/ | write | GET: the project's dataset versions, newest first. POST: freeze the current labeled pictures and their labels as a new version (or return the latest identical one, deduplicated=true). Honours Idempotency-Key. |
| GET | /api/v1/projects/{pk}/versions/{vid}/ | read | One dataset version: pictures and instances per split and class, the class list, how many pictures are no longer available, and the difference from the previous version. |
| GET | /api/v1/projects/{pk}/versions/{vid}/compare/ | read | The difference between two dataset versions of the project: pictures added / removed, classes added / removed, instances by class. |
| GET | /api/v1/projects/{pk}/versions/{vid}/datasheet/ | read | The datasheet of one dataset version: counts, classes, splits, picture sizes, where the pictures came from,. |
| POST | /api/v1/projects/{pk}/versions/{vid}/provenance/ | write | POST the owner-entered datasheet fields (source, licence, consent basis, …). Unknown keys and a licence link. |

## Datasets

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/datasets/ | read | Datasets are scoped via project.owner. |
| POST | /api/v1/datasets/ | write | Datasets are scoped via project.owner. |
| DELETE | /api/v1/datasets/{pk}.{format}/ | browser | V101.1 G2 — deleting a dataset row cascades to every picture row in it (and leaves their files behind), so. |
| GET | /api/v1/datasets/{pk}.{format}/ | browser | Datasets are scoped via project.owner. |
| PATCH | /api/v1/datasets/{pk}.{format}/ | browser | Datasets are scoped via project.owner. |
| PUT | /api/v1/datasets/{pk}.{format}/ | browser | Datasets are scoped via project.owner. |
| DELETE | /api/v1/datasets/{pk}/ | write | V101.1 G2 — deleting a dataset row cascades to every picture row in it (and leaves their files behind), so. |
| GET | /api/v1/datasets/{pk}/ | read | Datasets are scoped via project.owner. |
| PATCH | /api/v1/datasets/{pk}/ | write | Datasets are scoped via project.owner. |
| PUT | /api/v1/datasets/{pk}/ | write | Datasets are scoped via project.owner. |
| POST | /api/v1/datasets/{pk}/clear-images.{format}/ | browser | Archive all images in this dataset (soft). No S3 delete. |
| POST | /api/v1/datasets/{pk}/clear-images/ | write | Archive all images in this dataset (soft). No S3 delete. |
| GET | /api/v1/datasets/{pk}/download-images/ | run |  |
| POST | /api/v1/datasets/{pk}/import-images/ | write | Take a zip of pictures and queue it into dataset <pk>. |

## Images

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/images/ | read | DRF's own list, plus V114's class summary for the page's pictures: ONE extra query per page, whatever the. |
| POST | /api/v1/images/ | write | v95 P4 (M1) — a DICOM upload is converted to PNG BEFORE the serializer. |
| POST | /api/v1/images/bulk-delete.{format}/ | browser | Bulk delete |
| POST | /api/v1/images/bulk-delete/ | write | Bulk delete |
| POST | /api/v1/images/bulk-move.{format}/ | browser | Bulk move |
| POST | /api/v1/images/bulk-move/ | write | Bulk move |
| POST | /api/v1/images/bulk-purge.{format}/ | browser | Bulk purge |
| POST | /api/v1/images/bulk-purge/ | browser | Bulk purge |
| GET | /api/v1/images/counts.{format}/ | browser | V102 P1 (S3) — GET /images/counts/?project=&dataset=&filter=&label_status=…: the numbers behind the gallery's. |
| GET | /api/v1/images/counts/ | read | V102 P1 (S3) — GET /images/counts/?project=&dataset=&filter=&label_status=…: the numbers behind the gallery's. |
| GET | /api/v1/images/locate/ | read | Where does one image sit in the list the caller is already looking at?. |
| DELETE | /api/v1/images/{pk}.{format}/ | browser | Destroy |
| GET | /api/v1/images/{pk}.{format}/ | browser | Retrieve |
| PATCH | /api/v1/images/{pk}.{format}/ | browser | Partial update |
| PUT | /api/v1/images/{pk}.{format}/ | browser | Update |
| DELETE | /api/v1/images/{pk}/ | write | Destroy |
| GET | /api/v1/images/{pk}/ | read | Retrieve |
| PATCH | /api/v1/images/{pk}/ | write | Partial update |
| PUT | /api/v1/images/{pk}/ | write | Update |
| POST | /api/v1/images/{pk}/class-label/ | write | Set or clear the picture's one class. Writing labels is `label` (owner / admin / editor). |
| GET | /api/v1/images/{pk}/download-url.{format}/ | browser | Return a short-lived storage URL for direct browser download. |
| GET | /api/v1/images/{pk}/download-url/ | read | Return a short-lived storage URL for direct browser download. |
| DELETE | /api/v1/images/{pk}/purge.{format}/ | browser | Purge |
| DELETE | /api/v1/images/{pk}/purge/ | browser | Purge |
| PATCH | /api/v1/images/{pk}/status/ | write | Set one picture's label status: needs_review, approved, rejected (with a one-line comment) or labeled (clears. |
| PUT | /api/v1/images/{pk}/status/ | write | Set one picture's label status: needs_review, approved, rejected (with a one-line comment) or labeled (clears. |
| GET | /api/v1/images/{pk}/status/history/ | read | The label-status history of one picture: who, when, from → to, the comment (newest first). |

## Labels

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/labels/ | read | List |
| POST | /api/v1/labels/ | write | Create |
| POST | /api/v1/labels/bulk-by-images.{format}/ | browser | Bulk by images |
| POST | /api/v1/labels/bulk-by-images/ | read | Bulk by images |
| POST | /api/v1/labels/bulk-create.{format}/ | browser | Create many labels on one image in a single insert. |
| POST | /api/v1/labels/bulk-create/ | write | Create many labels on one image in a single insert. |
| POST | /api/v1/labels/bulk-relabel.{format}/ | browser | Move labels from one class to another, in one UPDATE. |
| POST | /api/v1/labels/bulk-relabel/ | write | Move labels from one class to another, in one UPDATE. |
| POST | /api/v1/labels/bulk.{format}/ | browser | Bulk |
| POST | /api/v1/labels/bulk/ | read | Bulk |
| DELETE | /api/v1/labels/{pk}.{format}/ | browser | Destroy |
| GET | /api/v1/labels/{pk}.{format}/ | browser | Retrieve |
| PATCH | /api/v1/labels/{pk}.{format}/ | browser | Partial update |
| PUT | /api/v1/labels/{pk}.{format}/ | browser | Update |
| DELETE | /api/v1/labels/{pk}/ | write | Destroy |
| GET | /api/v1/labels/{pk}/ | read | Retrieve |
| PATCH | /api/v1/labels/{pk}/ | write | Partial update |
| PUT | /api/v1/labels/{pk}/ | write | Update |

## Classes

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/class-labels/ | read | List |
| POST | /api/v1/class-labels/ | write | Create |
| POST | /api/v1/class-labels/bulk-delete.{format}/ | browser | Delete several classes in one request. |
| POST | /api/v1/class-labels/bulk-delete/ | write | Delete several classes in one request. |
| GET | /api/v1/class-labels/counts.{format}/ | browser | Total label count per class for a project. |
| GET | /api/v1/class-labels/counts/ | read | Total label count per class for a project. |
| DELETE | /api/v1/class-labels/{pk}.{format}/ | browser | Destroy |
| GET | /api/v1/class-labels/{pk}.{format}/ | browser | Retrieve |
| PATCH | /api/v1/class-labels/{pk}.{format}/ | browser | Partial update |
| PUT | /api/v1/class-labels/{pk}.{format}/ | browser | Update |
| DELETE | /api/v1/class-labels/{pk}/ | write | Destroy |
| GET | /api/v1/class-labels/{pk}/ | read | Retrieve |
| PATCH | /api/v1/class-labels/{pk}/ | write | Partial update |
| PUT | /api/v1/class-labels/{pk}/ | write | Update |

## Trained models

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/trained-models/ | read | Real registry list. `?project=ID` scopes to one project (recommended). |
| GET | /api/v1/trained-models/exports/formats/ | read | Every deployment format, whether THIS platform offers it (and if not, why and what to do instead), what it. |
| POST | /api/v1/trained-models/{pk}/errors/open/ | read | {"class": name, "kind": "fp"\|"fn"\|"loc"} → a saved-list token + the gallery link for those pictures. |
| GET | /api/v1/trained-models/{pk}/exports/ | read | GET: the exports of this model, each with its live state, plus what this person has left. POST {format, imgsz,. |
| POST | /api/v1/trained-models/{pk}/exports/ | run | GET: the exports of this model, each with its live state, plus what this person has left. POST {format, imgsz,. |
| GET | /api/v1/trained-models/{pk}/pack/ | read | The reproducibility pack of one trained model: the dataset version and its hashes, the split and its. |
| GET | /api/v1/trained-models/{pk}/pack/verify/ | read | Does this pack still match the server? GET recomputes from the stored state and compares it with itself. |
| POST | /api/v1/trained-models/{pk}/pack/verify/ | read | Does this pack still match the server? GET recomputes from the stored state and compares it with itself. |
| GET | /api/v1/trained-models/{pk}/rights/ | read | Return the truthful rights record, deterministic LICENSE_NOTICE.txt, verbatim third-party. |
| GET | /api/v1/trained-models/{pk}/thresholds/ | read | GET: what the picker renders. POST: store / clear the per-class thresholds Predict applies. |
| POST | /api/v1/trained-models/{pk}/thresholds/ | write | GET: what the picker renders. POST: store / clear the per-class thresholds Predict applies. |

## Model zoo

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/model-zoo/ | read | Returns available pipelines/components for Combo UI. |

## Try a model on one picture (instant, free)

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/model-try/ | run | POST to run a model on one image; GET to poll it. |
| GET | /api/v1/model-try/{pk}.{format}/ | browser | POST to run a model on one image; GET to poll it. |
| GET | /api/v1/model-try/{pk}/ | read | POST to run a model on one image; GET to poll it. |
| POST | /api/v1/model-try/{pk}/cancel.{format}/ | browser | POST to run a model on one image; GET to poll it. |
| POST | /api/v1/model-try/{pk}/cancel/ | run | POST to run a model on one image; GET to poll it. |

## Prediction inputs — pictures, zips and videos uploaded for a run

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/infer-inputs/ | write |  |
| POST | /api/v1/infer-inputs/presign/ | write | A presigned PUT for a large input. Nothing is believed until finalize. |
| DELETE | /api/v1/infer-inputs/{pk}/ | write |  |
| GET | /api/v1/infer-inputs/{pk}/ | read |  |
| POST | /api/v1/infer-inputs/{pk}/finalize/ | write |  |

## Auto-label review queue

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/auto-label-suggestions/ | read | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/approve-all.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/approve-all/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/approve-image.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/approve-image/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/approve-images.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/approve-images/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| GET | /api/v1/auto-label-suggestions/pending-images.{format}/ | browser | Return images that have at least one pending suggestion. |
| GET | /api/v1/auto-label-suggestions/pending-images/ | read | Return images that have at least one pending suggestion. |
| GET | /api/v1/auto-label-suggestions/pending-summary.{format}/ | browser | Lightweight summary for the Auto-label Review card. |
| GET | /api/v1/auto-label-suggestions/pending-summary/ | read | Lightweight summary for the Auto-label Review card. |
| POST | /api/v1/auto-label-suggestions/reject-all.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/reject-all/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/reject-image.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/reject-image/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/reject-images.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions/reject-images/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| DELETE | /api/v1/auto-label-suggestions/{pk}.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| GET | /api/v1/auto-label-suggestions/{pk}.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| PATCH | /api/v1/auto-label-suggestions/{pk}.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| PUT | /api/v1/auto-label-suggestions/{pk}.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| DELETE | /api/v1/auto-label-suggestions/{pk}/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| GET | /api/v1/auto-label-suggestions/{pk}/ | read | CRUD + approve/reject helpers for auto-label suggestions. |
| PATCH | /api/v1/auto-label-suggestions/{pk}/ | write | CRUD + approve/reject helpers for auto-label suggestions. |
| PUT | /api/v1/auto-label-suggestions/{pk}/ | write | CRUD + approve/reject helpers for auto-label suggestions. |

## Auto-segmentation review queue

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/auto-seg-suggestions/ | read | List |
| POST | /api/v1/auto-seg-suggestions/ | browser | Create |
| POST | /api/v1/auto-seg-suggestions/approve-bulk.{format}/ | browser | Approve pending segmentation suggestions for the given project/dataset (optionally narrowed to `ids`). |
| POST | /api/v1/auto-seg-suggestions/approve-bulk/ | write | Approve pending segmentation suggestions for the given project/dataset (optionally narrowed to `ids`). |
| POST | /api/v1/auto-seg-suggestions/approve-image.{format}/ | browser | Approve all pending segmentation suggestions for a single image. |
| POST | /api/v1/auto-seg-suggestions/approve-image/ | write | Approve all pending segmentation suggestions for a single image. |
| POST | /api/v1/auto-seg-suggestions/approve-images.{format}/ | browser | Approve images |
| POST | /api/v1/auto-seg-suggestions/approve-images/ | write | Approve images |
| GET | /api/v1/auto-seg-suggestions/pending-images.{format}/ | browser | Return images that have at least one pending segmentation suggestion. |
| GET | /api/v1/auto-seg-suggestions/pending-images/ | read | Return images that have at least one pending segmentation suggestion. |
| GET | /api/v1/auto-seg-suggestions/pending-summary.{format}/ | browser | Lightweight summary for the Auto-segmentation review card. |
| GET | /api/v1/auto-seg-suggestions/pending-summary/ | read | Lightweight summary for the Auto-segmentation review card. |
| POST | /api/v1/auto-seg-suggestions/reject-all-pending.{format}/ | browser | Reject all pending segmentation suggestions for a project (and optional dataset). |
| POST | /api/v1/auto-seg-suggestions/reject-all-pending/ | write | Reject all pending segmentation suggestions for a project (and optional dataset). |
| POST | /api/v1/auto-seg-suggestions/reject-all.{format}/ | browser | Reject all |
| POST | /api/v1/auto-seg-suggestions/reject-all/ | write | Reject all |
| POST | /api/v1/auto-seg-suggestions/reject-image.{format}/ | browser | Reject image |
| POST | /api/v1/auto-seg-suggestions/reject-image/ | write | Reject image |
| POST | /api/v1/auto-seg-suggestions/reject-images.{format}/ | browser | Reject images |
| POST | /api/v1/auto-seg-suggestions/reject-images/ | write | Reject images |
| DELETE | /api/v1/auto-seg-suggestions/{pk}.{format}/ | browser | Destroy |
| GET | /api/v1/auto-seg-suggestions/{pk}.{format}/ | browser | Retrieve |
| PATCH | /api/v1/auto-seg-suggestions/{pk}.{format}/ | browser | Partial update |
| PUT | /api/v1/auto-seg-suggestions/{pk}.{format}/ | browser | Update |
| DELETE | /api/v1/auto-seg-suggestions/{pk}/ | write | Destroy |
| GET | /api/v1/auto-seg-suggestions/{pk}/ | read | Retrieve |
| PATCH | /api/v1/auto-seg-suggestions/{pk}/ | write | Partial update |
| PUT | /api/v1/auto-seg-suggestions/{pk}/ | write | Update |

## Interactive segmentation — Smart Select (SAM 2.1, Apache-2.0)

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/interactive-seg-requests/ | run | Create a SAM 2.1 Smart Select draft preview or stateful refinement (Scope.RUN; never writes Label rows). |
| GET | /api/v1/interactive-seg-requests/{pk}.{format}/ | browser | Read a Smart Select request's status, mask polygons, cleanup diagnostics, provenance, and limits (Scope.READ). |
| GET | /api/v1/interactive-seg-requests/{pk}/ | read | Read a Smart Select request's status, mask polygons, cleanup diagnostics, provenance, and limits (Scope.READ). |
| POST | /api/v1/interactive-seg-requests/{pk}/assign-label.{format}/ | browser | Commit a succeeded Smart Select draft to ground-truth Label rows on the image (Scope.WRITE; never auto-approves). |
| POST | /api/v1/interactive-seg-requests/{pk}/assign-label/ | write | Commit a succeeded Smart Select draft to ground-truth Label rows on the image (Scope.WRITE; never auto-approves). |
| POST | /api/v1/interactive-seg-requests/{pk}/cancel.{format}/ | browser | Cancel an active Smart Select request (browser session). |
| POST | /api/v1/interactive-seg-requests/{pk}/cancel/ | browser | Cancel an active Smart Select request (browser session). |
| POST | /api/v1/interactive-seg-requests/{pk}/discard.{format}/ | browser | Cancel an active request or discard an uncommitted Smart Select draft (Scope.WRITE; never deletes committed labels). |
| POST | /api/v1/interactive-seg-requests/{pk}/discard/ | write | Cancel an active request or discard an uncommitted Smart Select draft (Scope.WRITE; never deletes committed labels). |
| POST | /api/v1/interactive-seg-requests/{pk}/undo.{format}/ | browser | Reject still-pending review suggestions produced by a succeeded request (browser session). |
| POST | /api/v1/interactive-seg-requests/{pk}/undo/ | browser | Reject still-pending review suggestions produced by a succeeded request (browser session). |

## Resumable image imports

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/image-imports/resumable/ | write | Uploads that stopped on a quota and still have their archive on disk. |
| POST | /api/v1/image-imports/{job_id}/continue/ | write | Re-queue a quota-stopped import (the dataset page's original route). |
| DELETE | /api/v1/image-imports/{job_id}/discard/ | browser | Throw away the kept archive — the user decided not to continue. |
| POST | /api/v1/image-imports/{job_id}/discard/ | write | Throw away the kept archive — the user decided not to continue. |

## Archive — soft delete and restore

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/archive/images/ | read | GET /api/v1/archive/images/. |
| POST | /api/v1/archive/images/bulk-purge/ | browser | POST /api/v1/archive/images/bulk-purge/. |
| POST | /api/v1/archive/images/bulk-restore/ | write | POST /api/v1/archive/images/bulk-restore/. |
| POST | /api/v1/archive/images/purge-all/ | browser | POST /api/v1/archive/images/purge-all/. |
| POST | /api/v1/archive/images/restore-all/ | write | POST /api/v1/archive/images/restore-all/. |
| GET | /api/v1/archive/images/scope/ | read | GET /api/v1/archive/images/scope/?project=&dataset=. |
| DELETE | /api/v1/archive/images/{pk}/purge/ | browser | DELETE /api/v1/archive/images/<pk>/purge/. |
| POST | /api/v1/archive/images/{pk}/restore/ | write | POST /api/v1/archive/images/<pk>/restore/. |
| GET | /api/v1/archive/jobs/ | read |  |
| GET | /api/v1/archive/projects/ | read | GET /api/v1/archive/projects/. |
| POST | /api/v1/archive/projects/bulk-purge/ | browser | POST /api/v1/archive/projects/bulk-purge/. |
| POST | /api/v1/archive/projects/bulk-restore/ | write | POST /api/v1/archive/projects/bulk-restore/. |
| POST | /api/v1/archive/projects/purge-all/ | browser | POST /api/v1/archive/projects/purge-all/. |
| POST | /api/v1/archive/projects/restore-all/ | write | POST /api/v1/archive/projects/restore-all/. |
| DELETE | /api/v1/archive/projects/{pk}/purge/ | browser | DELETE /api/v1/archive/projects/<pk>/purge/. |
| POST | /api/v1/archive/projects/{pk}/restore/ | write | POST /api/v1/archive/projects/<pk>/restore/. |
| GET | /api/v1/archive/summary/ | read | GET /api/v1/archive/summary/. |

## Credits, statements and model files

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/billing/artifacts/{job_id}/download/ | read | Return a short-lived presigned URL to download a trained model. |
| GET | /api/v1/billing/credit-requests/ | read | List my credit requests or submit an invoice or research grant for staff review. |
| POST | /api/v1/billing/credit-requests/ | browser | List my credit requests or submit an invoice or research grant for staff review. |
| POST | /api/v1/billing/credit-requests/{pk}/cancel/ | browser | Withdraw one of my open invoice / purchase-order requests. A decided request cannot be cancelled (409). |
| GET | /api/v1/billing/deposits/ | read | Your on-chain deposits, newest first — EVERY transfer to your deposit addresses that the scanner. |
| GET | /api/v1/billing/keep-alive/{token}/ | browser | One-click magic link from the lifecycle emails. No login required. |
| GET | /api/v1/billing/me/ | read | Everything the Topbar and the top-up panel need, in one call. |
| GET | /api/v1/billing/models/upload-limits/ | read | GET /api/v1/billing/models/upload-limits/. |
| POST | /api/v1/billing/models/upload/ | write | POST /api/v1/billing/models/upload/. |
| DELETE | /api/v1/billing/models/{pk}/ | browser | DELETE /api/v1/billing/models/<id>/. |
| GET | /api/v1/billing/models/{pk}/download/ | read | GET /api/v1/billing/models/<id>/download/. |
| GET | /api/v1/billing/statement/ | read | The statement a human can actually read. |
| GET | /api/v1/billing/storage/ | read | GET the metered-storage state; POST {"enabled": true\|false} to toggle. |
| POST | /api/v1/billing/storage/ | run | GET the metered-storage state; POST {"enabled": true\|false} to toggle. |
| GET | /api/v1/billing/transactions/ | read | Credit statement. Reads straight off the ledger — the denormalized. |

## API keys (session only — a key cannot mint or revoke keys)

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/api-keys/ | browser |  |
| POST | /api/v1/api-keys/ | browser |  |
| GET | /api/v1/api-keys/self/ | read | What is the key making THIS request allowed to do?. |
| DELETE | /api/v1/api-keys/{pk}/ | browser | Revoke. The row survives so the audit log still resolves to a name. |

## Account

| method | path | scope | what it does |
|---|---|---|---|
| DELETE | /api/v1/auth/account/deletion/ | browser | Account deletion as a REQUEST: what would happen (GET), ask for it with the typed phrase (POST), cancel it. |
| GET | /api/v1/auth/account/deletion/ | browser | Account deletion as a REQUEST: what would happen (GET), ask for it with the typed phrase (POST), cancel it. |
| POST | /api/v1/auth/account/deletion/ | browser | Account deletion as a REQUEST: what would happen (GET), ask for it with the typed phrase (POST), cancel it. |
| GET | /api/v1/auth/account/export/ | read | Download my data: the newest export (GET) or start one (POST) — one JSON of metadata, no pictures, keys or. |
| POST | /api/v1/auth/account/export/ | write | Download my data: the newest export (GET) or start one (POST) — one JSON of metadata, no pictures, keys or. |
| GET | /api/v1/auth/account/export/{export_id}/ | read | One "download my data" export of this account, with a fresh short-lived `download_url` when it succeeded. |
| DELETE | /api/v1/auth/avatar/ | write | Upload a profile picture (POST multipart `avatar`: a still PNG / JPEG / WebP; stored as a clean 256 px PNG. |
| POST | /api/v1/auth/avatar/ | write | Upload a profile picture (POST multipart `avatar`: a still PNG / JPEG / WebP; stored as a clean 256 px PNG. |
| GET | /api/v1/auth/config/ | browser |  |
| POST | /api/v1/auth/early-access/ | browser |  |
| POST | /api/v1/auth/email/change/request/ | browser | Send a code to the NEW sign-in address (browser session only). |
| GET | /api/v1/auth/email/change/undo/ | browser | V120 (F-V103-30) — the link in the notice to the OLD address. GET shows a button (a mail scanner that opens. |
| POST | /api/v1/auth/email/change/undo/ | browser | V120 (F-V103-30) — the link in the notice to the OLD address. GET shows a button (a mail scanner that opens. |
| POST | /api/v1/auth/email/change/verify/ | browser | Confirm the new sign-in address with its code; the old address gets a notice (browser session only). |
| POST | /api/v1/auth/email/request/ | browser |  |
| POST | /api/v1/auth/email/resend/ | browser |  |
| POST | /api/v1/auth/email/verify/ | browser |  |
| POST | /api/v1/auth/github-simple/ | browser |  |
| POST | /api/v1/auth/google-simple-login/ | browser |  |
| POST | /api/v1/auth/jwt/create/ | browser | POST email + password → access + refresh. 10 attempts a minute per address, then 429 + Retry-After. |
| POST | /api/v1/auth/jwt/refresh/ | browser | Takes a refresh type JSON web token and returns an access type JSON web. |
| POST | /api/v1/auth/logout/ | browser | v97 (B2.2) — POST {"refresh": "<token>"} blacklists that refresh token: it can never mint an access token again. With a valid access token and {"all": true}, every outstanding refresh token of the account is blacklisted (log out everywhere). Idempotent: a token already blacklisted answers 200. A token that is not a refresh token of this server is 400 `bad_refresh`. Not reachable with an API key. |
| GET | /api/v1/auth/me/ | read |  |
| PATCH | /api/v1/auth/onboarding/ | browser | The first-run screen. Also the profile editor — same fields, and there. |
| POST | /api/v1/auth/onboarding/ | browser | The first-run screen. Also the profile editor — same fields, and there. |
| PUT | /api/v1/auth/onboarding/ | browser | The first-run screen. Also the profile editor — same fields, and there. |
| GET | /api/v1/auth/prefs/ | browser |  |
| PATCH | /api/v1/auth/prefs/ | browser |  |
| PUT | /api/v1/auth/prefs/ | browser |  |
| GET | /api/v1/auth/profile/ | read | Your profile: name, company, role, use case and timezone (GET); change any of them (PATCH, all-or-nothing;. |
| PATCH | /api/v1/auth/profile/ | write | Your profile: name, company, role, use case and timezone (GET); change any of them (PATCH, all-or-nothing;. |
| PUT | /api/v1/auth/profile/ | write | Your profile: name, company, role, use case and timezone (GET); change any of them (PATCH, all-or-nothing;. |
| GET | /api/v1/auth/referrals/ | browser |  |

## Wallet (session only)

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/wallet/me/ | browser |  |

## auto-label-suggestions.{format}

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/auto-label-suggestions.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |
| POST | /api/v1/auto-label-suggestions.{format}/ | browser | CRUD + approve/reject helpers for auto-label suggestions. |

## auto-seg-suggestions.{format}

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/auto-seg-suggestions.{format}/ | browser | List |
| POST | /api/v1/auto-seg-suggestions.{format}/ | browser | Create |

## catalog

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/catalog/datasets/ | read | Public datasets you can try: a short curated list with license, source and which importer takes the file. |

## class-labels.{format}

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/class-labels.{format}/ | browser | List |
| POST | /api/v1/class-labels.{format}/ | browser | Create |

## datasets.{format}

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/datasets.{format}/ | browser | Datasets are scoped via project.owner. |
| POST | /api/v1/datasets.{format}/ | browser | Datasets are scoped via project.owner. |

## embedding-models

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/embedding-models/ | read | Which embedding model this server uses, what it costs to store, and whose licence it is under. |

## health

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/health/ | read | Is the server up? Public, no authentication, no database: {ok, service, time, cli_version, support_contact}. The frontend probes it only after a request failed; the CLI's `status` reads it. |

## image-filters

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/image-filters/{token}/ | read | What a saved-list token stands for: label, source, scope (one dataset or the whole project), the picture. |

## images.{format}

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/images.{format}/ | browser | DRF's own list, plus V114's class summary for the page's pictures: ONE extra query per page, whatever the. |
| POST | /api/v1/images.{format}/ | browser | v95 P4 (M1) — a DICOM upload is converted to PNG BEFORE the serializer. |

## interactive-seg-requests.{format}

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/interactive-seg-requests.{format}/ | browser | Create a SAM 2.1 Smart Select draft preview or stateful refinement (Scope.RUN; never writes Label rows). |

## invites

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/invites/ | read | Open invitations sent to your own address. |
| GET | /api/v1/invites/{token}/ | read | What accepting this invitation means — only for the address it was sent to (otherwise 404). |
| POST | /api/v1/invites/{token}/accept/ | write | Accept an invitation (or an ownership transfer) while signed in as the invited address. Single use. |
| POST | /api/v1/invites/{token}/decline/ | browser | Decline an invitation sent to your address: the link stops working and the project's log says you declined. |

## labels.{format}

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/labels.{format}/ | browser | List |
| POST | /api/v1/labels.{format}/ | browser | Create |

## model-try.{format}

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/model-try.{format}/ | browser | POST to run a model on one image; GET to poll it. |

## models

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/models/capabilities/ | read | List approved 100% permissive model families, size tiers, licenses, pretraining posture,. |

## notifications

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/notifications/ | read | The bell: your notifications, newest first (`?unread=1`, `?limit=` 1–200), with the unread count. |
| GET | /api/v1/notifications/prefs/ | read | Which events are e-mailed (GET); turn events on / off with {event: true\|false} (PATCH). The storage. |
| PATCH | /api/v1/notifications/prefs/ | write | Which events are e-mailed (GET); turn events on / off with {event: true\|false} (PATCH). The storage. |
| PUT | /api/v1/notifications/prefs/ | write | Which events are e-mailed (GET); turn events on / off with {event: true\|false} (PATCH). The storage. |
| POST | /api/v1/notifications/read/ | write | Mark notifications read: {"ids": [..]} (your own; others match nothing) or {"all": true}. |
| GET | /api/v1/notifications/unsubscribe/ | browser | The signed one-click unsubscribe link from a notification mail: GET shows the button, POST turns that one. |
| POST | /api/v1/notifications/unsubscribe/ | browser | The signed one-click unsubscribe link from a notification mail: GET shows the button, POST turns that one. |

## onboarding

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/onboarding/ | read | The getting-started & guided-continuation state, computed live from the project and task. |
| PATCH | /api/v1/onboarding/ | write | The getting-started & guided-continuation state, computed live from the project and task. |

## predict-runs

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/predict-runs/ | read | Your predict runs and those of projects you are a member of, newest first — filter with ?project=,. |
| GET | /api/v1/predict-runs/{pk}/ | read | One predict run in the list's shape (the starter's, or one of a project you are a member of). |

## projects.{format}

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/projects.{format}/ | browser | Projects are always scoped to current user. |
| POST | /api/v1/projects.{format}/ | browser | Projects are always scoped to current user. |

## reader-labels

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/reader-labels/ | read | GET ?assignment=&image= → my labels (the studios' list shape). POST → create one (my seat only). |
| POST | /api/v1/reader-labels/ | write | GET ?assignment=&image= → my labels (the studios' list shape). POST → create one (my seat only). |
| POST | /api/v1/reader-labels/bulk-create/ | write | {assignment, image, labels: [...]} — the seg studio's one-insert-per-click, my seat only. |
| POST | /api/v1/reader-labels/bulk-relabel/ | write | {assignment, label_ids, to_class} — the studios' one-request class rename, my seat only. |
| POST | /api/v1/reader-labels/bulk/ | read | {assignment, image_ids} → {"results": {"<image id>": [...]}} — the gallery's bulk read, my seat only. |
| DELETE | /api/v1/reader-labels/{lid}/ | write | Change (PATCH: box, class) or remove (DELETE) one of YOUR OWN blind reader labels; nobody can reach another reader's row — it answers 404 exactly like a missing one. |
| PATCH | /api/v1/reader-labels/{lid}/ | write | Change (PATCH: box, class) or remove (DELETE) one of YOUR OWN blind reader labels; nobody can reach another reader's row — it answers 404 exactly like a missing one. |

## roles

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/roles/ | read | What each role allows, in plain words — the same text the grant dialog, the invitation page and the guide show. |

## sample-projects

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/sample-projects/ | write | Create a sample project drawn from a fixed seed — synthetic, already labeled and split. No credits; the. |

## uploads

| method | path | scope | what it does |
|---|---|---|---|
| POST | /api/v1/uploads/ | write | POST: start a resumable chunked upload session for a dataset, images ZIP, or medical import. |
| DELETE | /api/v1/uploads/{upload_id}/ | write | GET: inspect a chunked upload session status and uploaded chunks; DELETE: abort and remove staging files. |
| GET | /api/v1/uploads/{upload_id}/ | read | GET: inspect a chunked upload session status and uploaded chunks; DELETE: abort and remove staging files. |
| PUT | /api/v1/uploads/{upload_id}/chunks/{index}/ | write | PUT: upload one numbered byte chunk for an open chunked upload session. |
| POST | /api/v1/uploads/{upload_id}/complete/ | write | POST: finalize all chunks of an upload session and queue the import job. |

## worker-tokens

| method | path | scope | what it does |
|---|---|---|---|
| GET | /api/v1/worker-tokens/ | browser | GET: the list, with each worker's state in words (staff: `?all=1` for every account). |
| POST | /api/v1/worker-tokens/ | browser | GET: the list, with each worker's state in words (staff: `?all=1` for every account). |
| POST | /api/v1/worker-tokens/{pk}/revoke/ | browser | Stop this token now. A worker holding it is refused on its next frame. |
