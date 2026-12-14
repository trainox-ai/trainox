# Recipes for agents

Each one is also an MCP prompt, and each one is run by a test.

14 sequences that do a whole job, each one a numbered list of commands. Every recipe is also an MCP prompt of the same name (`prompts/get`), and every one is run by a test or a walkthrough — named under each recipe — so a recipe that stops working fails the build instead of misleading an agent.

The tool names are the MCP names; on the command line the same step is `trainox <noun> <verb>` with the same arguments (https://trainox.ai/guide/cli/ has the table). A step that starts a job is followed by `trainox_wait`, and anything that creates or spends takes an `idempotency_key`.

## Upload a labelled dataset and train the first model

project → pictures → classes → labels → estimate → train → wait → download. Nothing is spent before `trainox_estimate` says what it costs.

MCP prompt: first_model · arguments: project, epochs (optional) · proved by: scripts/agent_walkthrough_mcp_v102.py, cli/test_product_cli_v101.py

```
1. trainox_doctor — the server, the key and the versions, before anything else
2. trainox_project_create {name: $project} — or trainox_projects to find it
3. trainox_images_upload {files: [...], project: $project, dataset: 'train'}
4. trainox_classes_add {project: $project, name: '<class>'} for each class
5. trainox_labels_add_box {image_id: <id>, class_id: <id>, xywh: [0.5, 0.5, 0.2, 0.3]} per object
6. trainox_estimate {project: $project, epochs: $epochs} — free; read credits and ready
7. trainox_train {project: $project, epochs: $epochs, yes: true, no_wait: true, idempotency_key: '<your run id>'} → a job id
8. trainox_wait {job: <id>} — one progress notification per step; exit 3 failed, 4 cancelled
9. trainox_download {project: $project, out: './models'} — the weights are yours
```

## Check a dataset before spending anything on it

the health report, then the pictures behind one finding, then the fix, then the re-check. A finding counts its own unit (boxes, masks, pictures) and carries a saved list you can open.

MCP prompt: check_the_data · arguments: project · proved by: scripts/agent_walkthrough_mcp_v102.py, test_health_gallery_v1013.py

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

the plan is a free dry run: the objects, the attributes, the relations it can check by position, and the words it cannot check at all. Read it before spending.

MCP prompt: describe_and_find · arguments: project, prompt · proved by: scripts/agent_walkthrough_mcp_v102.py, test_prompt_api_v102.py

```
1. trainox_autolabel {project: $project, prompt: $prompt, plan_only: true} — no job, no credits
2. read unsupported and warnings: a pose, an action or 'behind' is NOT checked, and both objects are still found
3. trainox_autolabel {project: $project, prompt: $prompt, model: 'words', yes: true, no_wait: true}
4. trainox_wait {job: <id>} then trainox_review_pending_images {project: $project}
5. each suggestion carries extra.rule (kept by position) and attribute_notes (colour, relative size)
```

## Freeze a comparable test split and a dataset version

scores measured on different test pictures cannot be compared, so the split is frozen and the version is a byte-reproducible snapshot with a fingerprint.

MCP prompt: split_and_version · arguments: project, ratio (optional) · proved by: scripts/agent_walkthrough_mcp_v102.py, test_versions_v101.py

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

MCP prompt: share_a_project · arguments: project, email, role (optional) · proved by: scripts/agent_walkthrough_mcp_v102.py, test_team_audit_v1011.py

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

V102 P4: a volume is a stack of stored slices. Look at it in three planes, draw one mask, carry it along the stack, confirm what is right, and read the volume in mm³ — or export the masks as NIfTI / DICOM-SEG.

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

V102 P6: one document per trained model with the dataset version and its hashes, the split fingerprint, the training configuration, the metrics, a Methods paragraph and a BibTeX entry — plus a datasheet for the data itself. Byte-stable, and verifiable later.

MCP prompt: write_the_methods_section · arguments: project, model · proved by: test_pack_v102.py

```
1. trainox_datasheet_set {version_ref: <version id>, project: $project, set: ['licence=CC-BY-4.0', 'source=...']} — only the owner knows these; what is not typed prints as "not stated"
2. trainox_datasheet_show {version_ref: <version id>, project: $project, markdown: true} — the data's own page: counts, classes, splits, de-identification, limitations
3. trainox_pack_show {model_id: $model} — read `methods` (a paragraph to paste) and `citation.bibtex`
4. trainox_pack_download {model_id: $model, out: 'pack.zip'} — pack.json, methods.md, citation.bib, datasheet.md
5. trainox_pack_verify {model_id: $model, file: 'pack.json'} — before you submit, and again after review: `self_hash` catches an edited file, `recomputed.label_hash` catches a label that moved after the version was frozen
```

## Two radiologists, one gold standard

V102 P5 — the same pictures, read blind by 2-5 members; the disagreement measured (kappa, IoU, Dice), the resolution written as ordinary gold labels, the gold set promoted as the test-split candidate. Blindness is the server's: nobody can read another seat's labels while the set is open.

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

MCP prompt: troubleshoot · arguments: none · proved by: cli/test_discipline_v102.py, cli/trainox_mcp/test_mcp_v102.py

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
