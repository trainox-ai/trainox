# Limits and retention

Read from the running server's settings, not from a copy.

Read from the running server's settings when this page is built — the numbers below are the ones in force, not a copy. A hostile or over-sized upload is refused with the code in the last column; a window is the time a file is kept before the deletion thread removes it (all deletions go through one queue, in bulk, with retries).

## Upload caps and quotas

| what | limit | setting | when it is exceeded |
|---|---|---|---|
| free tier: pictures | 2000 | BILLING_FREE_IMAGE_LIMIT | uploads are refused above it (storage_quota_exceeded) |
| free tier: bytes | 1 GiB | BILLING_FREE_STORAGE_MB | same |
| paid storage | 15 credits per GB-month | BILLING_STORAGE_CREDITS_PER_GB_MONTH | accrued daily, charged when a whole credit is owed |
| public detect | 0.05 credits per picture | — | POST /api/v1/detect/, API keys only |
| deposit minimum / maximum | none — anything that makes one credit (0.005 USDT or more) is credited | — | 0 credits (incl. a zero-value transfer) = dust_zero: recorded, never credited, never e-mailed |
| preprocessing version | 1 for a model or dataset version made before 2026-11-08, 2 since, 3 when Auto contrast is "luminance" | — | version 2 is ONE pipeline for training, every prediction and the training page's preview (the same input gives the same pixels everywhere); version 3 = version 2 plus Auto contrast "luminance" (brightness only, colours kept) and nothing else; a model always predicts with its own version, and an unknown version is refused (code preprocess_version_unknown), never run as another; shown as preprocess_version on every model and dataset version |
| Auto contrast | off (default) · channel · luminance | — | channel stretches each colour channel to its own 2-98 % range and can change colours; luminance stretches only the brightness by the same rule and keeps the colours (preprocessing version 3); the old true / false are still accepted as channel / off, and answers show the three names |
| reliable curves | at least 30 test pictures | TRAINOX_EVAL_MIN_TEST_PICTURES | below it a model's curves and suggested thresholds carry the warning "Too few test pictures — these numbers are not reliable."; a class with no test objects has no suggested threshold |
| integrity v2 controls | on | TRAINOX_INTEGRITY_V2 | when on: validation-locked F1 thresholds, complete DatasetVersion schema_version=2 freezing (boxes, masks, classes, confirmed-empty, series geometry), anatomical flip lock, and strict medical val-series enforcement (see /guide/integrity-changelog/) |
| evaluation pass full cap | up to 2000 test images | TRAINOX_EVAL_MAX_IMAGES | full test evaluation up to this cap; above it, deterministic seeded class- and series-stratified sampling records sampling_mode and sampling_seed in curves_meta |
| guided continuation onboarding | on | TRAINOX_GUIDED_CONTINUATION | when on: project- & task-scoped GET /api/v1/onboarding/?project_id=&task= and unified 'Continue this project' panel with 4 permissive task cards; set to 0 to fall back to legacy checklist |
| deposit e-mail | one per deposit of 1 USDT or more | DEPOSIT_EMAIL_MIN_USDT | smaller deposits are credited too, without an e-mail; your deposit history shows every one; the receipt repeats this rule |
| deposit confirmations | ETH finalized block + 12 · TRON solidified + 20 | ETH_CONFIRMATIONS · TRON_CONFIRMATIONS | a credit lands only after the chain agrees twice (the sanity check); a TRON deposit is credited about 2–3 minutes after its block (the scanner waits until the block is TRON_CONFIRMATIONS behind the solidified tip, about 60 seconds more than before V104.9) |
| deposit not final yet | asked again every tick, at most 60 minutes | WALLET_DEFER_MAX_MINUTES | a transfer the chain cannot confirm YET is not refused: it waits; after this long it is kept as "not credited yet" and the operator's re-check can still credit it |
| large-deposit owner alert | off | WALLET_LARGE_DEPOSIT_ALERT_USD | information only; never blocks a credit |
| dataset zip | 10000 MB | DATASET_IMPORT_MAX_ZIP_MB | zip_too_large |
| dataset zip, uncompressed | 16384 MB | DATASET_IMPORT_MAX_UNCOMPRESSED_MB | read through bounded streams |
| one file inside a zip | 60 MB | DATASET_IMPORT_MAX_FILE_MB |  |
| one picture (images zip) | 60 MB | IMAGES_IMPORT_MAX_FILE_MB |  |
| unfinished imports per account | 10 | — | the gate before a new zip import |
| predict input: picture | 20 MiB | INFER_INPUT_MAX_IMAGE_MB | input_too_large |
| predict input: zip | 2 GiB | INFER_INPUT_MAX_ZIP_MB |  |
| health: small class | under 20 examples | TRAINOX_HEALTH_SMALL_CLASS | class.small (the per-class metrics table warns at the same number) |
| health: tiny box | under 0.001 of the picture | TRAINOX_HEALTH_TINY_BOX | box.tiny |
| health: computed inline | up to 5000 pictures | TRAINOX_HEALTH_INLINE_MAX_IMAGES | above it the refresh answers 202 and runs on the server |
| health: pictures read per report | 200000 | TRAINOX_HEALTH_MAX_IMAGES | scope.truncated says how many were not read |
| health: labels read per report | 1000000 | TRAINOX_HEALTH_MAX_LABELS | same |
| dataset versions per project | 50 | TRAINOX_DATASET_VERSIONS_MAX | version_limit_reached (a train call that names no version still runs, untied) |
| training patience | 0–300 epochs (default 30; 0 = never stop early) | — | bad_patience (refused, never clamped) |
| augmentation preview | up to 6 pictures, ≤ 320 px, 8 s | THROTTLE_AUGMENT_PREVIEW (20/min) | nothing is stored |
| active learning thresholds | confident ≥ 0.7, same object at overlap ≥ 0.5, borderline 0.2–0.5 | — | the predict pass keeps detections from 0.1; billed as predict |
| active learning list | 1–500 pictures (default 50) | — | bad_limit |
| split: undo window | 7 days | TRAINOX_SPLIT_UNDO_DAYS | an automatic split can be undone this long |
| "show these images" links | kept 14 days | TRAINOX_IMAGE_FILTER_TTL_DAYS | an expired link answers 400 on /images/?filter= |
| Idempotency-Key answers | kept 24 hours | IDEMPOTENCY_TTL_HOURS | a retry with the same key gets the first answer |
| profile picture | stored as 256 px PNG; link valid 6 h | AVATAR_SIZE / AVATAR_URL_TTL_SECONDS | re-encoded; never the uploaded bytes |
| "download my data" file | kept 24 h; link valid 10 min | ACCOUNT_EXPORT_KEEP_HOURS / ACCOUNT_EXPORT_URL_TTL_SECONDS | then it goes through the deletion queue |
| account deletion: grace | 30 days; purge off | TRAINOX_ACCOUNT_DELETION_GRACE_DAYS / TRAINOX_ACCOUNT_PURGE_ENABLED | cancel any time before |
| notification e-mails | at most 12 per hour | NOTIFY_MAX_EMAILS_PER_HOUR | the bell still records every event |
| "import finished" notice | for imports longer than 10 min | NOTIFY_IMPORT_MIN_MINUTES |  |
| unsubscribe link | valid 60 days | NOTIFY_UNSUBSCRIBE_MAX_AGE_DAYS |  |
| "credits low" notice | below 32 credits (the hold of a small run unless set) | TRAINOX_CREDITS_LOW_THRESHOLD | once per crossing |
| project invitation | valid 7 days, single use | TRAINOX_INVITE_DAYS | invite_not_found after that |
| open invitations per project | 20 | TRAINOX_INVITE_MAX_PENDING | too_many_invites (429) |
| people per project | no cap | TRAINOX_PROJECT_MAX_MEMBERS | member_limit (409) |
| signup terms consent | optional (version 2026-12-17) | TRAINOX_TERMS_CONSENT_REQUIRED / TRAINOX_TERMS_VERSION | terms_consent_required (400) |
| Content-Security-Policy | on | TRAINOX_CSP_ENABLED / TRAINOX_CSP_POLICY | strict zero-JS CSP on SSR pages |
| institutional email-OTP signup bonus | on | TRAINOX_INSTITUTIONAL_OTP_BONUS / TRAINOX_INSTITUTIONAL_EMAIL_DOMAINS | BlockedEmailMXHost still enforced |
| staff grant ceiling | 100000 per grant · 500000 per operator / 24h | TRAINOX_STAFF_GRANT_MAX / TRAINOX_STAFF_GRANT_DAILY_MAX | staff_grant_ceiling_exceeded (400) / daily (429) |
| permissive detection engine (D-FINE) | on | TRAINOX_PERMISSIVE_DETECT | defaults on after V131A cutover; Apache-2.0 .safetensors + NMS-free ONNX |
| permissive ML engine cutover | on | TRAINOX_PERMISSIVE_ENGINE | read-only /models/capabilities/ and /trained-models/<id>/rights/ always active |
| project activity log | kept while the project exists; 400 days after it is deleted for good | TRAINOX_AUDIT_RETENTION_DAYS | append-only: nobody edits or deletes a row |
| refused attempts written to the log | 10 per person, code and hour; then one summary row | TRAINOX_AUDIT_REFUSED_PER_HOUR | the refusal itself still answers every time |
| a member's spending | off until the owner switches it on for that person; optional monthly limit (credits per calendar month) | per member (members spending / PATCH members/<id>/) | spending_not_allowed (403) / credit_cap_reached (402), nothing held |
| what a member sees of their allowance | GET /api/v1/projects/<id>/my-allowance/: cap, used and remaining this calendar month FROM THE LEDGER (a released hold frees the month), the exact reset date; every estimate carries `allowance` for a member | — | credit_cap_reached names the numbers; owner_balance_insufficient never names the owner's balance |
| spending requests | one open request per member and project; the owner approves with a monthly limit or declines | POST …/spending-requests/ · …/<id>/approve\|decline\|withdraw/ | spending_request_open (409) |
| sample projects being made at once | 1 per account | TRAINOX_SAMPLE_PER_USER | too_many_sample_jobs (409); a second call for the SAME kind returns the running job |
| steps kept on a job | 200 (older finished steps are folded into a count) | TRAINOX_JOB_STEPS_MAX | GET /api/v1/jobs/<id>/ → steps[], step, steps_collapsed |
| uploaded model | 500 MiB | TRAINOX_UPLOADED_MODEL_MAX_MB | model_rejected / too large |
| medical archive | 2 GiB | TRAINOX_IMPORT_MAX_ZIP_BYTES | zip_bomb / zip_too_large_uncompressed also apply |
| medical: files per archive | 20000 | TRAINOX_MEDICAL_ZIP_MAX_ENTRIES | zip_too_many_files |
| medical: DICOM objects per import | 5000 | TRAINOX_DICOM_MAX_INSTANCES | the import ends partial |
| medical: slices per volume | 1024 | TRAINOX_NIFTI_MAX_SLICES |  |
| medical: pixels in one slice | 50000000 | TRAINOX_NIFTI_MAX_SLICE_PIXELS | nifti_too_large, vetted from the header |
| medical: frames per video | 2000 | TRAINOX_VIDEO_MAX_FRAMES | sampled, not refused |
| medical: wall clock per import | 3600 s | TRAINOX_MEDICAL_IMPORT_TIMEOUT_S | the import ends partial |
| any request body | 5 GiB | TRAINOX_MAX_REQUEST_BODY_MB | request_too_large, enforced while streaming |

## Rate limits

| bucket | rate | counts |
|---|---|---|
| anon | 60/min | per address, signed out |
| user | 600/min | per account |
| login | 10/min | per address on the sign-in code |
| enqueue | 30/min | per account on every job-creating POST |
| upload_chunk | 12000/hour |  |
| detect | 10/min | per API key on /detect/ |
| augment_preview | 20/min |  |
| profile_write | 60/min |  |
| avatar | 20/hour |  |
| account_export | 10/hour |  |
| account_change | 10/hour |  |

## Pools, queues and buckets

| what | value | setting | behaviour |
|---|---|---|---|
| import pool ceiling | 64 | TRAINOX_IMPORT_POOL_CEILING | threads across all imports; 0 when idle |
| imports per account at once | 3 | TRAINOX_IMPORT_PER_USER_CAP | the rest wait in order; queue_position / eta_seconds on the row |
| idle keep-alive | 60 s | TRAINOX_IMPORT_POOL_IDLE_S |  |
| free disk needed to admit an import | 1 GiB | TRAINOX_IMPORT_MIN_FREE_MB |  |
| objects per bucket | 20,000,000 | STORAGE_DEFAULT_MAX_OBJECTS | a new bucket is created at the threshold |
| bucket rollover threshold | 75 % | STORAGE_ROLLOVER_THRESHOLD_PCT | storage_pool_full (507) only at the hard cap with no way to grow |
| deletion queue retries | 8 | DELETION_MAX_ATTEMPTS | backoff 30 s doubling, at most 3600 s |

## Retention — what is deleted when

| file | kept for | setting | then |
|---|---|---|---|
| predict input (picture / zip / video you uploaded) | 24 h | INFER_INPUT_TTL_HOURS | then removed |
| predict outputs (annotated pictures / video, CSV, JSON) | 7 days | INFER_RESULTS_TTL_DAYS | the run shows "expired on <date>" |
| export zips (YOLO / COCO / backup) | 24 h | EXPORT_MAX_AGE_HOURS · EXPORT_KEEP_LATEST |  |
| old export zips beyond | 1 per project | EXPORT_KEEP_PER_PROJECT | the oldest go at once |
| zip waiting for quota (import temp) | 60 min | IMPORT_ZIP_KEEP_MINUTES | then removed |
| medical: converted pictures never released | 7 days | TRAINOX_MEDICAL_STAGED_TTL_DAYS | then removed, the hold returned |
| medical: the uploaded archive / volume / video | 24 h | TRAINOX_MEDICAL_INPUT_TTL_HOURS | the original is never stored after conversion |
| medical: de-identification report | 90 days | TRAINOX_MEDICAL_REPORT_KEEP_DAYS | then blanked |
| "try this model" picture | at the end of the run | MODEL_TRY_KEEP_IMAGE_HOURS |  |
| trained models | never by time | — | only your explicit delete |
| uploaded models (your own .pt) | idle 60 days → warning e-mail → 14 days → removed | TRAINOX_UPLOADED_MODEL_IDLE_DAYS · _GRACE_DAYS · TRAINOX_UPLOADED_MODEL_SWEEP | only when the sweep is switched on |
| account lifecycle | dormant 60 days or credits short → flagged → 7 days → archived → 30 days → deleted | STORAGE_FREE_INACTIVITY_DAYS · STORAGE_GRACE_DAYS · STORAGE_ARCHIVE_DAYS · LIFECYCLE_ENABLED | only when LIFECYCLE_ENABLED=1; a model you trained is kept when the account ever paid |

The dates are shown next to each retained file in the app ("Kept until <date> (in N days)") and in the API (`retention` on a job row).

## A series marked Rejected

A series' review state is a real filter since V102.14.8: pictures that belong to a series marked Rejected are left out of the dataset export and a version's export, the training build of every task, the auto-label and auto-segment "unlabelled" selection, the evaluation / test-split fingerprint, the reproducibility pack and datasheet counts, the "usable pictures" numbers and — since V102.14.9 — **every dataset health check**, whose findings therefore report on the pictures that would really be used (the report says how many were left out).  They are NOT deleted, NOT moved and NOT billed or counted as new storage, they stay visible in the gallery and the series viewer with a Rejected mark, and setting any other review state brings them straight back with no job to re-run. "Needs review", "Approved" and no-status change nothing. Every door that applies the rule says so first, in words and numbers (the notice code is excluded_rejected_series), and every door takes include_rejected (CLI: --include-rejected) for ONE run — recorded on the job, on the version and in the archive's rejected_series.json, so a reproducibility pack can say what was really in. There is no knob and no limit here: it is a per-series decision a person makes, and per-run consent to override it.

## Why a queued job is still queued

A job that cannot start is never silent (V102.14.11). After 25 seconds — long enough that an ordinary pickup never shows a warning — a queued GPU job carries queue.why on its row, with one of seven codes, the sentence and the one thing to do: queue_no_worker_online, queue_worker_not_polling, queue_kind_not_enabled, queue_worker_not_taking (a worker is online but says why it takes nothing, e.g. its disk is full), queue_pinned_to_own_worker, queue_waiting_for_credits, queue_waiting_its_turn. The Activity list, the upload dock, the job dialog, the train page, Jobs·Ops, trainox status and the MCP tool all quote that one answer. Nothing is charged while a job waits.

A worker is counted as online for 90 seconds after it last asked for work — it asks continuously, so silence is the signal, and the window is several times the longest gap between two asks. A worker only ever offers the kinds it was started with and the server never widens that list, so a kind left out of the start command is refused: the seven are auto_label, auto_segment, train, predict, mask_propagate, model_export and embed, and starting a worker with no list at all means every one of them.

## Volumes: re-slicing, propagation, mask exports

A volume is the slices that were stored at import, so nothing new is kept for the three-plane view: the two planes that were not stored are cut out of the stack when they are asked for. That has a ceiling instead of a price — TRAINOX_MPR_MAX_SLICES slices and TRAINOX_MPR_MAX_VOXELS voxels per cut, refused with volume_too_large. Propagating a mask along the slices is a job that borrows the GPU of the Smart Select lane, so it costs no credits and is capped by count: one run at a time per project, TRAINOX_PROPAGATE_MAX_SLICES slices per run, TRAINOX_PROPAGATE_DAILY_RUNS runs a day per account. Every propagated mask is a SUGGESTION marked propagated until a person accepts it, and an unconfirmed mask is left out of every volume in millimetres. A millimetre is only ever printed when the spacing it came from was stored at import; otherwise the answer says "not available".

| knob | what it limits | refusal |
|---|---|---|
| TRAINOX_MPR_MAX_SLICES | slices in one re-sliced volume | volume_too_large |
| TRAINOX_MPR_MAX_VOXELS | voxels decoded for one cut | volume_too_large |
| TRAINOX_PROPAGATE_MAX_SLICES | slices one propagation may touch | too_many_slices |
| TRAINOX_PROPAGATE_DAILY_RUNS | propagation runs per account per day | propagate_daily_limit |
| TRAINOX_PROPAGATE_STOP_IOU | the overlap below which a propagation stops | — |

## Connected data sources (a bucket, a PACS)

A data source is read-only by construction (the service only lists and gets), scoped to one project and one prefix, and its credentials are sealed at rest — no answer or log line ever carries them, and revoking stops all use while the import history stays. Every address is resolved and checked against private, link-local (the cloud metadata range), carrier-grade-NAT and reserved ranges BEFORE EVERY USE, the request connects to the checked address itself (DNS rebinding buys nothing), and redirects are never followed. There is no scheduled sync: re-check answers "what is new" when you ask. Azure Blob has no S3-compatible door on this deployment — connect it through an S3-compatible gateway; Google Cloud Storage connects through its S3-interoperability endpoint with an HMAC key.

| knob | what it limits | refusal |
|---|---|---|
| TRAINOX_SOURCES_MAX | connected sources per project | sources_limit |
| TRAINOX_SOURCE_MAX_OBJECTS | objects (or DICOM instances) one import may fetch | too_many_objects |
| TRAINOX_SOURCE_MAX_BYTES | bytes one import may fetch, in total | source_too_large |
| TRAINOX_SOURCE_FETCH_TIMEOUT_S | the connect/read timeout per request | source_unreachable |
| TRAINOX_SOURCE_ALLOW_PRIVATE | tests only: lets the SSRF gate accept a local stub — never set it in production | — |

## Deep evaluation: curves, thresholds, heat maps

Curves (per-class precision/recall, calibration, the F1-optimal threshold) are measured once, at training's test evaluation, from a raw low-confidence pass over at most 500 test pictures (the report says `capped` when the split is larger); the per-class error lists (fp / fn / loc) keep at most 100 picture ids each. Storing a threshold (POST /api/v1/trained-models/<id>/thresholds/) changes what Predict and the public /detect/ answer from then on — per class, with the request's conf as the floor for classes without one; both ends are refused (bad_threshold: 0 keeps everything, 1 keeps nothing). Heat maps are OPT-IN on a predict run (outputs: heatmaps; stills only, never video) and cost one extra model pass per picture, billed as GPU time like the rest of the run; they are indicative, not proof, and for detection models the map is class-agnostic.

## Labelling a clip

A video is sampled into frames at import — every Nth frame, or one every N seconds — and the frames become ordinary pictures tied to one clip. Any project may import a video and no consent step is asked for it; DICOM, NIfTI and whole-slide files carry patient data and still need a medical project. The frames are staged and enter the dataset when the import is released, which is the same two-step every import follows.

Inside a clip, the same object across frames is a TRACK: a number carried on each box. You draw the object on two frames and the ones between are filled with the straight line between them. Every filled box is marked as a guess, is never allowed to overwrite one you drew, and is recomputed from scratch if you move a keyframe. A single call fills at most 300 frames.

The answer says which gaps are worth checking, and the rule is measured rather than guessed: a gap where the object moved less than its own width between the two frames you drew needs no checking at all; one where it moved further MIGHT be exact (a straight move) or badly wrong (a curve), and only a person can tell. On a clip whose true path was known, every fill under that threshold scored 0.92 or better against the truth and the worst above it scored 0.20.

The export is per-frame YOLO text plus a tracks JSON. The YOLO line is `class cx cy w h` and carries no track number, because a trainer reading a sixth column either ignores it or refuses the file; which box is which object lives in the JSON beside it, where every box also says whether a person drew it. `?guesses=0` leaves the filled boxes out of the YOLO files and still lists them, marked, in the JSON.

A prediction over a video can be READ as tracks too, computed on the way out and never stored: two boxes of the same class that overlap enough on consecutive frames are the same object, and an object missed for more than a couple of frames gets a new number when it comes back. Both numbers are yours to move (`?iou=`, `?skip=`). Nothing there is a label — a prediction becomes a label through review, as everywhere else.

## Searching pictures by meaning

A vector is a picture turned into 512 numbers by CLIP ViT-B/32 (MIT), computed on a worker and stored next to the picture. It weighs 1 KB, so 100 000 pictures cost about 98 MB, and one search over that many is a single pass taking a few milliseconds — there is no vector database to keep in step with anything. A vector NEVER leaves your account: no route returns one, searching gives back picture ids and scores, and a vector is deleted by the database in the same statement that deletes its picture.

A score is only comparable with other scores from the SAME query: CLIP's text-to-picture numbers all sit between about 0.20 and 0.35, so an absolute floor alone would return every picture in the project. What a search shows is therefore what scored at least 0.85 of the best result — measured, and movable with ?relative= (0.75 for the long tail, 0 for the raw ranking). On a picture-to-picture search that cut rarely binds and the limit governs instead.

Computing them is a job and costs no credits, so it is capped by count: one run at a time per project and TRAINOX_EMBED_DAILY_RUNS runs a day. One run is normally all you need, because a run only ever reads the pictures that have no vector — running it again after an upload does the new pictures and nothing else. A description ("a ruler", "blurry") has to be turned into a vector by the same model, so the first time a phrase is used it needs a worker for about a second and every time after is instant for you.

Two pictures scoring 0.96 or more alike are ones the model cannot tell apart — a number measured against altered copies and against different scenes, not chosen by taste, and movable per request with ?threshold=. That includes consecutive frames of a video and two photographs taken from almost the same place, which is exactly what has to be kept together when the data is split — it is not a byte-for-byte copy. When every picture in a dataset shares a composition (shapes on a plain background, scanned pages, one fixed camera) almost everything groups, and the answer says so and offers the threshold rather than reporting a dataset full of duplicates.

| knob | what it limits | refusal |
|---|---|---|
| TRAINOX_EMBED_DAILY_RUNS | picture-reading runs per account per day, and separately new search sentences per account per day (V102.11.9: two counters, one number) | embed_daily_limit / embed_sentence_daily_limit |
| one run per project at a time | a second run while one is queued or running | embed_in_flight |
| (no setting) | searching a project with no vectors | not_embedded |

## Exporting a model to a deployment format

An export converts a model you trained here into a file somebody else's runtime loads: ONNX, a TensorRT engine, a Core ML package or a TensorFlow Lite file. It runs as a job on a worker, because the conversion needs the trainer's own libraries. It costs no credits, so like propagation it is capped by count, per person: MODEL_EXPORT_MAX_RUNNING_PER_USER running with MODEL_EXPORT_MAX_QUEUED_PER_USER waiting, and MODEL_EXPORT_MAX_NEW_PER_DAY new exports a day. Asking again for a file that exists (same model, format, size, half, opset and preprocessing, not expired) answers with that file, makes no job and counts for nothing; an export that failed does not count either. An exported file is kept for MODEL_EXPORT_FILE_TTL_HOURS, after which its download answers export_expired and exporting again is free. Only the formats in TRAINOX_EXPORT_FORMATS are offered (today: onnx); every other one is refused before any job with export_format_unavailable, the reason and the command to convert it yourself — a format is offered only when its runtime is on every export worker AND the platform can check the converted file, because installing somebody's proprietary runtime is the operator's decision and not ours. Nothing is installed while a job runs.

Before an exported file is stored, the worker runs both models on up to five of the model's own pictures (its test split first; synthetic ones only when the project has none), one picture at a time at the size the model was traced at, compares the raw head outputs element by element and matches every detection box for box (same class, overlap at least 0.9, confidence within 0.05). A running export heartbeats every few seconds with its step and the seconds it has taken; one silent for TRAINOX_EXPORT_NO_SIGNAL_SECONDS is reported as possibly stuck, with Cancel. Above TRAINOX_EXPORT_SANITY_TOLERANCE the export is thrown away and the job fails, so a stored export is one that was checked; the number it measured travels in the file's sidecar and in the job's result. Some formats cannot be loaded back on the worker that wrote them — a Core ML package on a Linux worker, an engine built for a different card — and that is not a failed conversion: the file is delivered with `checked: false` and the reason, and the app and the command line both say it has not been run by anyone yet. An exported file is not a model this platform can run: it cannot be fine-tuned and Predict will not load it (not_a_runnable_model), which is why it never appears in a model picker. It carries the licence of the weights it came from, and Trainox adds none of its own.

| knob | what it limits | refusal |
|---|---|---|
| MODEL_EXPORT_MAX_NEW_PER_DAY | new exports per person per day (default 3) | export_daily_limit |
| MODEL_EXPORT_MAX_RUNNING_PER_USER | exports of one person running at a time (default 1) | export_active_limit |
| MODEL_EXPORT_MAX_QUEUED_PER_USER | exports of one person waiting (default 2) | export_active_limit |
| MODEL_EXPORT_FILE_TTL_HOURS | how long an exported file is kept (default 48) | export_expired |
| MODEL_EXPORT_WORKDIR_GRACE_MINUTES | worker: a failed export's work folder stays this long (default 30) | — (a cleanup) |
| MODEL_EXPORT_UPLOAD_MAX_RETRIES | worker: uploads retried after a network error, a timeout or a 5xx (default 3) | the job fails: upload_failed |
| TRAINOX_EXPORT_SANITY_TOLERANCE | how far the converted model may drift | the job fails: sanity_failed |
| TRAINOX_EXPORT_FORMATS | which formats are offered (comma list; default onnx) | export_format_unavailable |
| TRAINOX_EXPORT_NO_SIGNAL_SECONDS | silence before a running export is called possibly stuck (default 45) | — (a warning with Cancel) |

## If the servers cannot be reached

An outage is a network error, a timeout or a 502 / 503 / 504 — never a refusal, which proves the server answered. Nothing is deleted while the servers are unreachable, a running job is not cancelled by one, and a retry of a creating or spending call with the same Idempotency-Key cannot charge you twice. The command line exits 7 and `trainox doctor` prints since when; the app shows the stages below.

| stage | window | setting | what you see |
|---|---|---|---|
| failures before the clock starts | 2 | FAILURES_TO_TRIGGER | one failed request never shows anything; a 401 / 403 / other 4xx proves the server answered and never counts |
| while under 15 minutes | 15 min | SOFT_OUTAGE_MS | a small "Reconnecting…" banner; the pages you already have stay usable |
| after 15 minutes | 15 min | SOFT_OUTAGE_MS | the calm status page, with what is and is not affected |
| after 24 hours | 24 h | LONG_OUTAGE_MS | the extended-interruption page, with what to do about running work |
| the probe while unreachable | every 15 s → 60 s | PROBE_MIN_MS · PROBE_MAX_MS | GET /api/v1/health/ (public, no database, no user data), backing off ×1.5, 8 s timeout |

## Fair use — free credits, model files, handing a project over

Every new account gets free credits once. The platform keeps them fair with a few rules, each one a setting the operator may turn on; the table shows what is in force now. Nothing here looks at who you are: a rule either applies to every account that has never bought credits, or to none. When a rule stops an action the answer names the rule and what unlocks it (buying credits, any amount, is always enough). What members of a shared project may spend is the owner's choice, per person, with a monthly limit they can see at any time.

| rule | in force | setting | when it stops you |
|---|---|---|---|
| weights download needs a purchase | off | TRAINOX_MODEL_DOWNLOAD_REQUIRES_PURCHASE | purchase_required (403) |
| model upload needs a purchase | off | TRAINOX_MODEL_UPLOAD_REQUIRES_PURCHASE | purchase_required (403) |
| model uploads per day, free account | no limit | TRAINOX_FREE_ACCOUNT_MODEL_UPLOADS_PER_DAY | free_upload_limit (429) |
| free credits only for a proven address | off | TRAINOX_SIGNUP_BONUS_REQUIRES_VERIFIED_EMAIL | the account is made, without free credits |
| free credits per address hash in a window | off | TRAINOX_SIGNUP_BONUS_PER_IP_HASH_PER_WINDOW · _IP_WINDOW_HOURS | the account is made, without free credits |
| free credits per address in 24 h (since v20) | 3 accounts | ACCOUNTS_MAX_SIGNUPS_PER_IP_DAY | the account is made, without free credits |
| free credits only for Google / GitHub sign-ins | on | ACCOUNTS_BONUS_REQUIRES_OAUTH | the account is made, without free credits |

Handing a project to another person: the receiver must have proven their e-mail address and have an account at least 7 days old, must accept the offer, and a project moves at most once in 30 days; every transfer is in the project's activity log and the previous owner is told. Operators see a read-only report of unusual patterns (several accounts from one address, a brand-new account made admin, a project that changed owner more than once, the same model file uploaded by several accounts); it blocks nothing, shows e-mail addresses masked and addresses only as a salted hash, and the addresses themselves are forgotten after 90 days.
