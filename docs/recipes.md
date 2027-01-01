# Recipes for agents

Each one is also an MCP prompt, and each one is run by a test.

16 sequences that do a whole job, each one a numbered list of commands. Every recipe is also an MCP prompt of the same name (`prompts/get`), and every one is run by a test or a walkthrough — named under each recipe — so a recipe that stops working fails the build instead of misleading an agent.

The tool names are the MCP names; on the command line the same step is `trainox <noun> <verb>` with the same arguments (https://trainox.ai/guide/cli/ has the table). A step that starts a job is followed by `trainox_wait`, and anything that creates or spends takes an `idempotency_key`.

## Upload a labelled dataset and train the first model

project → pictures → classes → labels → estimate → train (D-FINE Apache-2.0 fast|balanced|accurate) → wait → download (.safetensors). Nothing is spent before `trainox_estimate` says what it costs.

MCP prompt: first_model · arguments: project, epochs (optional) · proved by: cli/test_product_cli_v101.py

```
1. trainox_doctor — the server, the key and the versions, before anything else
2. trainox_project_create {name: $project} — or trainox_projects to find it
3. trainox_images_upload {files: [...], project: $project, dataset: 'train'}
4. trainox_classes_add {project: $project, name: '<class>'} for each class
5. trainox_labels_add_box {image_id: <id>, class_id: <id>, xywh: [0.5, 0.5, 0.2, 0.3]} per object
6. trainox_estimate {project: $project, epochs: $epochs, variant: 'fast'} — free; read credits and ready
7. trainox_train {project: $project, epochs: $epochs, model: 'fast', yes: true, no_wait: true, idempotency_key: '<your run id>'} → a job id
8. trainox_wait {job: <id>} — one progress notification per step; exit 3 failed, 4 cancelled
9. trainox_download {project: $project, out: './models'} — the weights are yours
```

## Check a dataset before spending anything on it

the health report, then the pictures behind one finding, then the fix, then the re-check. A finding counts its own unit (boxes, masks, pictures) and carries a saved list you can open.

MCP prompt: check_the_data · arguments: project · proved by: test_health_gallery_v1013.py

```
1. trainox_health_refresh {project: $project} — a job; the report comes back with findings by severity
2. read finding.unit, finding.images and finding.filter_token — the button counts PICTURES
3. trainox_images_filter_show {token: <filter_token>} — what the saved list holds, per split, and whether it is stale
4. trainox_images {project: $project, filter: <filter_token>} — exactly those pictures, in the list's order
5. fix them (trainox_labels_delete, trainox_labels_add_box, trainox_images_move, trainox_images_delete)
6. trainox_images_filter_show again — stale: true means the check is older than the data
7. trainox_health_refresh {project: $project} — the finding is gone, with its button and its list
```

## Auto-label the unlabelled pictures, then approve the confident ones

auto-labelling writes SUGGESTIONS, never labels: nothing is a label until `trainox_approve` accepts it.

MCP prompt: auto_label_and_review · arguments: project, threshold (optional) · proved by: scripts/agent_walkthrough_v101.py, cli/test_review_v82.py

```
1. trainox_models {project: $project} — pick a model, or 'latest'
2. trainox_autolabel {project: $project, model: 'latest', threshold: $threshold, scope: 'unlabeled', yes: true, no_wait: true}
3. trainox_wait {job: <id>}
4. trainox_review_summary {project: $project} — what is waiting, per dataset and class
5. trainox_review_pending_images {project: $project} — the pictures to look at
6. trainox_approve {project: $project, kind: 'label', above: 0.8, yes: true} — only the confident ones
7. trainox_review_reject_all {project: $project, yes: true} — or clear the rest
```

## Describe what to find in words, read the plan, then run it

the plan is a free dry run (OWLv2 Apache-2.0 open-vocabulary + SAM 2.1): the objects, the attributes, the relations it can check by position, and the words it cannot check at all. Read it before spending.

MCP prompt: describe_and_find · arguments: project, prompt · proved by: test_prompt_api_v102.py

```
1. trainox_autolabel {project: $project, prompt: $prompt, plan_only: true} — no job, no credits
2. read unsupported and warnings: a pose, an action or 'behind' is NOT checked, and both objects are still found
3. trainox_autolabel {project: $project, prompt: $prompt, model: 'words', yes: true, no_wait: true}
4. trainox_wait {job: <id>} then trainox_review_pending_images {project: $project}
5. each suggestion carries extra.rule (kept by position) and attribute_notes (colour, relative size)
```

## Freeze a comparable test split and a dataset version

scores measured on different test pictures cannot be compared, so the split is frozen and the version is a byte-reproducible snapshot with a fingerprint.

MCP prompt: split_and_version · arguments: project, ratio (optional) · proved by: test_versions_v101.py

```
1. trainox_split_state {project: $project} — what the splits hold now
2. trainox_split_preview {project: $project, ratio: $ratio, seed: 7} — changes nothing
3. trainox_split_apply {project: $project, ratio: $ratio, seed: 7, keep_test: true, yes: true} — keep_test protects a frozen test split; without it a refusal (test_split_frozen) says so
4. trainox_version_create {project: $project, name: '<name>', idempotency_key: '<id>'} — the snapshot and its label hash
5. trainox_version_show {version_id: <id>} — counts, class order, the fingerprint recorded at training time
```

## Run a trained model over new pictures and fetch the results

a folder, a zip or a video is a job; the results stay on the server for a while and `trainox_results` says until when.

MCP prompt: predict_and_fetch · arguments: project, source · proved by: cli/test_predict_batch_v94.py, test_public_api_v94.py

```
1. trainox_predict {project: $project, folder: $source, yes: true, no_wait: true} — or image / zip / video / dataset
2. trainox_wait {job: <id>}
3. trainox_results {job: <id>, out: './out'} — results.json, the annotated pictures or video, the CSV
4. trainox_runs {project: $project} — every run, so a finished one can always be found again
```

## Export the dataset and download the archive

free, and a job: the archive is built on the server and kept for a while.

MCP prompt: export_the_dataset · arguments: project, format (optional) · proved by: cli/test_product_cli_v101.py, test_examples_v75.py

```
1. trainox_export {project: $project, format: $format, no_wait: true, idempotency_key: '<id>'} — a job id (an identical export already on its way is reused)
2. trainox_wait {job: <id>}
3. trainox_export {project: $project, format: $format, out: './export'} — the same command with -o downloads the finished archive
4. trainox_medical_export_coco {project: $project, out: 'labels.json'} — COCO with provenance, for a medical project
```

## Share a project: roles, spending, and who did what

a role decides what a member may do; spending is per person, with a monthly cap; every change to the project is in the activity log.

MCP prompt: share_a_project · arguments: project, email, role (optional) · proved by: test_team_audit_v1011.py

```
1. trainox_members_invite {project: $project, email: $email, role: $role} — the address comes back masked
2. they accept: trainox_invites_list then trainox_invites_accept {token: <id>}
3. trainox_members_list {project: $project} — your_role and what each person may do
4. trainox_members_spending {project: $project, user_id: <id>, on: true, monthly_cap: 500} — only the owner
5. trainox_members_role {project: $project, user_id: <id>, role: 'admin', confirm_admin: true} — only the owner grants admin
6. trainox_audit_list {project: $project} — who changed what, append-only
```

## Import de-identified medical images (research use only)

a medical project de-identifies DICOM headers by whitelist on the server, reports what it dropped, and keeps the original out of storage. Research use only, no clinical claim.

MCP prompt: medical_import · arguments: project, archive · proved by: test_medical_dicom_v96.py, cli/test_docs_v83.py

```
1. trainox_project_modality {project: $project, modality: 'xray'} — or ct, mri, ultrasound, pathology
2. trainox_medical_terms {verb: 'accept', project: $project, yes: true} — the research-use terms, once per project
3. trainox_medical_import {kind: 'dicom', source: $archive, project: $project, confirm_deidentified: true, idempotency_key: '<id>'}
4. trainox_import_status {id: 'medical-<n>'} — queued → running → done | partial, with the step list
5. trainox_medical_imports {verb: 'report', id: <n>, project: $project} — what was dropped, hashed UIDs, counts
6. trainox_medical_imports {verb: 'release', id: <n>, project: $project} — the pictures join the dataset
```

## Label a CT volume: three planes, one drawn mask, measurements in millimetres

A volume is a stack of stored slices. Look at it in three planes, draw one mask, carry it along the stack, confirm what is right, and read the volume in mm³ — or export the masks as NIfTI / DICOM-SEG.

MCP prompt: label_a_ct_volume · arguments: project, series · proved by: test_series_3d_v102.py, test_propagate_v102.py, test_export_masks_v102.py

```
1. trainox_series_view {series_id: $series, project: $project} — the geometry, the three planes, what is measurable
2. trainox_series_plane {series_id: $series, project: $project, plane: 'coronal', index: <n>, out: 'cut.png'} — a cut across the stack
3. draw one mask on the slice you choose (the segmentation studio, or Smart Select) — that is the seed
4. trainox_masks_propagate {series_id: $series, project: $project, image: <seed picture id>, cls: '<class>', slices: 8} — a job, no credits
5. trainox_wait {job: <id>} — one line per slice, with the overlap that decided whether to go on
6. trainox_review_summary {project: $project, kind: 'segment'} then trainox_approve {project: $project, kind: 'segment', above: 0.5, yes: true} — every propagated mask waits for a person
7. trainox_series_measure {series_id: $series, project: $project} — area per class and volume in mm³; an unconfirmed mask is not counted
8. trainox_series_finding {series_id: $series, project: $project, cls: '<class>', value: 'yes'} and trainox_series_review {series_id: $series, project: $project, status: 'approved'}
9. trainox_export {project: $project, format: 'nifti_masks'} — one NIfTI per class per series, with the import's own affine (or dicom_seg)
```

## Write the Methods section: a pack a reviewer can check

One document per trained model with the dataset version and its hashes, the split fingerprint, the training configuration, the metrics, a Methods paragraph and a BibTeX entry — plus a datasheet for the data itself. Byte-stable, and verifiable later.

MCP prompt: write_the_methods_section · arguments: project, model · proved by: test_pack_v102.py

```
1. trainox_datasheet_set {version_ref: <version id>, project: $project, set: ['licence=CC-BY-4.0', 'source=...']} — only the owner knows these; what is not typed prints as "not stated"
2. trainox_datasheet_show {version_ref: <version id>, project: $project, markdown: true} — the data's own page: counts, classes, splits, schema_version (v2 frozen targets vs legacy_exploratory v1), de-identification, limitations
3. trainox_pack_show {model_id: $model} — read `methods` (including validation-locked threshold provenance, evaluation coverage, flip_policy, runtime_versions) and `citation.bibtex`
4. trainox_pack_download {model_id: $model, out: 'pack.zip'} — pack.json, methods.md, citation.bib, datasheet.md
5. trainox_pack_verify {model_id: $model, file: 'pack.json'} — before you submit, and again after review: `self_hash` catches an edited file, `recomputed.label_hash` catches a box/mask/class/confirmed-empty edit after the version was frozen
```

## Two radiologists, one gold standard

The same pictures, read blind by 2-5 members; the disagreement measured (kappa, IoU, Dice), the resolution written as ordinary gold labels, the gold set promoted as the test-split candidate. Blindness is the server's: nobody can read another seat's labels while the set is open.

MCP prompt: reader_agreement_gold · arguments: project, set (optional) · proved by: test_readers_v102.py

```
1. trainox_readers_create {project: $project, name: '…', dataset: 'train', reader: [<user id>, <user id>]} — 2-5 members, any role; the picture list freezes here
2. each reader: trainox_readers_open {set_id: $set, project: $project} — THEIR assignment id and studio link; on a medical project trainox_readers_consent {assignment_id: <id>, project: $project} first
3. each reader: trainox_readers_mark {assignment_id: <id>, project: $project, image: <id>, cls: '<class>', box: '0.4,0.5,0.2,0.3'} and trainox_readers_done per finished picture — a picture with no finding is still finishable
4. trainox_readers_show {set_id: $set, project: $project} — progress per reader, counts only, never labels
5. trainox_readers_close {set_id: $set, project: $project} — labels freeze; before this, the report answers set_still_open
6. trainox_readers_report {set_id: $set, project: $project} — kappa with its plain words (null = no variance, never 1.0), per-pair F1/IoU/Dice, reader bias, the disagreement ranking
7. per disagreement: trainox_readers_image {set_id: $set, project: $project, image: <id>} — every reader's boxes side by side — then trainox_readers_adjudicate {set_id: $set, project: $project, image: <id>, from_reader: <position>} (or waive: true)
8. trainox_readers_promote_test {set_id: $set, project: $project, dataset: 'test', confirm: true} — the gold pictures become the test-split candidate (the held-out confirm applies)
```

## Something failed — find out what, in order

the order of checks when a call fails: reachability, the key, the job, the code.

MCP prompt: troubleshoot · arguments: none · proved by: cli/test_discipline_v102.py

```
1. trainox_doctor — exit 7 the server cannot be reached (retry later; running jobs survive), 6 the key, role or terms, 1 the key was refused
2. trainox_status {job: <id>} — the job's status, progress, message, error and steps
3. read trainox://guide/errors for the code the error carried: meaning, cause, fix, next_action, retry
4. retry with the SAME idempotency_key after a timeout: you get the first answer back, never a second charge
5. trainox_cancel {job_id: <id>, yes: true} — a job that should not finish
```

## Connect your PACS and import a series, de-identified

A DICOMweb server (Orthanc, dcm4chee) connected read-only; one series fetched and pushed through the SAME medical import an upload gets — whitelist de-identification, the report, your release. The secret lives in your environment, is sealed at rest, and is never answered back.

MCP prompt: connect_your_pacs · arguments: project, pacs_url · proved by: test_sources_v102.py

```
1. trainox_source_add {name: 'the PACS', project: $project, kind: 'dicomweb', url: $pacs_url} — the address must be public: private and metadata ranges are refused (host_not_allowed)
2. trainox_source_test {source_id: <id>, project: $project} — one real read-only call, answered in words
3. trainox_source_browse {source_id: <id>, project: $project} — the studies, by de-identified criteria only
4. trainox_source_browse {source_id: <id>, project: $project, study: <study_uid>} — that study's series
5. trainox_source_import {source_id: <id>, project: $project, dataset: 'slices', study: <study_uid>, series: <series_uid>, confirm_deidentified: true, idempotency_key: '<your run id>'} — a fetch job with steps
6. trainox_status {job: <fetch job id>} until it names the medical import it created
7. trainox_medical_imports {project: $project} — the import's progress and its de-identification report
8. read the report, then release the pictures into the dataset (the same two-step every upload follows)
9. trainox_source_recheck {source_id: <id>, project: $project} — later: what is NEW on the PACS since this look
```

## Check permissive model capabilities and download a model's LICENSE_NOTICE.txt

Inspect the approved 100% permissive catalog (Apache-2.0 / BSD-3-Clause / MIT, zero Objects365) and verify an individual trained model's commercial, RUO, phone-demo, and attribution rights before embedding or publishing.

MCP prompt: check_model_rights · arguments: project, model · proved by: test_v130a_permissive_foundation.py

```
1. trainox_models_capabilities {task: 'detect'} — inspect approved permissive families, tiers, licenses, and action matrix
2. trainox_models {project: $project} — list trained models in the project and check weights_format
3. trainox_models_rights {model_id: $model, notice: true} — retrieve truthful rights, LICENSE_NOTICE.txt, and sidecar license metadata
```

## Interactive SAM 2.1 Smart Select mask preview, refinement, and explicit commit

Drive the same warm Apache-2.0 SAM 2.1 Smart Select lane as Seg Studio: preview and refine stay strictly draft-only (zero Label writes), and explicit commit writes ground-truth polygon labels without ever auto-approving.

MCP prompt: smart_select_mask · arguments: project, image_id, cls · proved by: test_smart_select_mcp_g28.py

```
1. trainox_seg_preview {image_id: $image_id, project: $project, point: ['0.5,0.5:pos'], idempotency_key: '<preview-key>'} — creates a draft SAM 2.1 request (Scope.RUN) and waits for masks; writes zero labels
2. trainox_seg_status {request_id: <id>} — inspect polygons, tight bbox, cleanup.remove_not_taken, model_provenance, and next_actions (Scope.READ)
3. trainox_seg_refine {request_id: <id>, point: ['0.2,0.2:neg']} — append a negative refinement click (or trainox_seg_discard {request_id: <id>} to abandon the draft cleanly)
4. trainox_seg_assign {request_id: <refined_id>, project: $project, cls: $cls, idempotency_key: '<assign-key>'} — explicitly commits ground-truth polygon Label row(s) (Scope.WRITE); increments labels_version and never auto-approves
5. trainox_labels_list {image_id: $image_id} — verify the committed polygon mask alongside any pre-existing labels
```
