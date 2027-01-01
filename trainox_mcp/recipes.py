"""
Recipes for agents — ONE source for the MCP prompts (`prompts/list`, `prompts/get`) and the generated page
`/guide/recipes/`. Ten of them, each a numbered sequence of real tools, and each with a `proof`: the test or
walkthrough that runs that sequence, so a recipe cannot quietly stop working. `test_agent_docs_v102.py` checks that
every tool named here exists in the command table and that every `proof` file exists and mentions what it proves.
"""
from __future__ import annotations

from typing import Any, Dict, List

RECIPES: List[Dict[str, Any]] = [
    {
        "name": "first_model",
        "title": "Upload a labelled dataset and train the first model",
        "description": "project → pictures → classes → labels → estimate → train (D-FINE Apache-2.0 fast|balanced|accurate) → wait → download (.safetensors). Nothing is spent before `trainox_estimate` says what it costs.",
        "arguments": [{"name": "project", "description": "the project name to create or reuse", "required": True},
                      {"name": "epochs", "description": "training passes (default 20)", "required": False}],
        "steps": [
            "trainox_doctor — the server, the key and the versions, before anything else",
            "trainox_project_create {name: $project} — or trainox_projects to find it",
            "trainox_images_upload {files: [...], project: $project, dataset: 'train'}",
            "trainox_classes_add {project: $project, name: '<class>'} for each class",
            "trainox_labels_add_box {image_id: <id>, class_id: <id>, xywh: [0.5, 0.5, 0.2, 0.3]} per object",
            "trainox_estimate {project: $project, epochs: $epochs, variant: 'fast'} — free; read credits and ready",
            "trainox_train {project: $project, epochs: $epochs, model: 'fast', yes: true, no_wait: true, idempotency_key: '<your run id>'} → a job id",
            "trainox_wait {job: <id>} — one progress notification per step; exit 3 failed, 4 cancelled",
            "trainox_download {project: $project, out: './models'} — the weights are yours",
        ],
        "proof": ["cli/test_product_cli_v101.py"],
    },
    {
        "name": "check_the_data",
        "title": "Check a dataset before spending anything on it",
        "description": "the health report, then the pictures behind one finding, then the fix, then the re-check. A finding counts its own unit (boxes, masks, pictures) and carries a saved list you can open.",
        "arguments": [{"name": "project", "required": True, "description": "the project to check"}],
        "steps": [
            "trainox_health_refresh {project: $project} — a job; the report comes back with findings by severity",
            "read finding.unit, finding.images and finding.filter_token — the button counts PICTURES",
            "trainox_images_filter_show {token: <filter_token>} — what the saved list holds, per split, and whether it is stale",
            "trainox_images {project: $project, filter: <filter_token>} — exactly those pictures, in the list's order",
            "fix them (trainox_labels_delete, trainox_labels_add_box, trainox_images_move, trainox_images_delete)",
            "trainox_images_filter_show again — stale: true means the check is older than the data",
            "trainox_health_refresh {project: $project} — the finding is gone, with its button and its list",
        ],
        "proof": ["test_health_gallery_v1013.py"],
    },
    {
        "name": "auto_label_and_review",
        "title": "Auto-label the unlabelled pictures, then approve the confident ones",
        "description": "auto-labelling writes SUGGESTIONS, never labels: nothing is a label until `trainox_approve` accepts it.",
        "arguments": [{"name": "project", "required": True}, {"name": "threshold", "description": "confidence (default 0.5)", "required": False}],
        "steps": [
            "trainox_models {project: $project} — pick a model, or 'latest'",
            "trainox_autolabel {project: $project, model: 'latest', threshold: $threshold, scope: 'unlabeled', yes: true, no_wait: true}",
            "trainox_wait {job: <id>}",
            "trainox_review_summary {project: $project} — what is waiting, per dataset and class",
            "trainox_review_pending_images {project: $project} — the pictures to look at",
            "trainox_approve {project: $project, kind: 'label', above: 0.8, yes: true} — only the confident ones",
            "trainox_review_reject_all {project: $project, yes: true} — or clear the rest",
        ],
        "proof": ["scripts/agent_walkthrough_v101.py", "cli/test_review_v82.py"],
    },
    {
        "name": "describe_and_find",
        "title": "Describe what to find in words, read the plan, then run it",
        "description": "the plan is a free dry run (OWLv2 Apache-2.0 open-vocabulary + SAM 2.1): the objects, the attributes, the relations it can check by position, and the words it cannot check at all. Read it before spending.",
        "arguments": [{"name": "project", "required": True}, {"name": "prompt", "description": "e.g. 'the red cat on the car'", "required": True}],
        "steps": [
            "trainox_autolabel {project: $project, prompt: $prompt, plan_only: true} — no job, no credits",
            "read unsupported and warnings: a pose, an action or 'behind' is NOT checked, and both objects are still found",
            "trainox_autolabel {project: $project, prompt: $prompt, model: 'words', yes: true, no_wait: true}",
            "trainox_wait {job: <id>} then trainox_review_pending_images {project: $project}",
            "each suggestion carries extra.rule (kept by position) and attribute_notes (colour, relative size)",
        ],
        "proof": ["test_prompt_api_v102.py"],
    },
    {
        "name": "split_and_version",
        "title": "Freeze a comparable test split and a dataset version",
        "description": "scores measured on different test pictures cannot be compared, so the split is frozen and the version is a byte-reproducible snapshot with a fingerprint.",
        "arguments": [{"name": "project", "required": True}, {"name": "ratio", "description": "train/valid/test, default 70/20/10", "required": False}],
        "steps": [
            "trainox_split_state {project: $project} — what the splits hold now",
            "trainox_split_preview {project: $project, ratio: $ratio, seed: 7} — changes nothing",
            "trainox_split_apply {project: $project, ratio: $ratio, seed: 7, keep_test: true, yes: true} — keep_test protects a frozen test split; without it a refusal (test_split_frozen) says so",
            "trainox_version_create {project: $project, name: '<name>', idempotency_key: '<id>'} — the snapshot and its label hash",
            "trainox_version_show {version_id: <id>} — counts, class order, the fingerprint recorded at training time",
        ],
        "proof": ["test_versions_v101.py"],
    },
    {
        "name": "predict_and_fetch",
        "title": "Run a trained model over new pictures and fetch the results",
        "description": "a folder, a zip or a video is a job; the results stay on the server for a while and `trainox_results` says until when.",
        "arguments": [{"name": "project", "required": True}, {"name": "source", "description": "a folder, zip, picture or video path", "required": True}],
        "steps": [
            "trainox_predict {project: $project, folder: $source, yes: true, no_wait: true} — or image / zip / video / dataset",
            "trainox_wait {job: <id>}",
            "trainox_results {job: <id>, out: './out'} — results.json, the annotated pictures or video, the CSV",
            "trainox_runs {project: $project} — every run, so a finished one can always be found again",
        ],
        "proof": ["cli/test_predict_batch_v94.py", "test_public_api_v94.py"],
    },
    {
        "name": "export_the_dataset",
        "title": "Export the dataset and download the archive",
        "description": "free, and a job: the archive is built on the server and kept for a while.",
        "arguments": [{"name": "project", "required": True}, {"name": "format", "description": "yolo, coco, voc, csv … (default yolo)", "required": False}],
        "steps": [
            "trainox_export {project: $project, format: $format, no_wait: true, idempotency_key: '<id>'} — a job id (an identical export already on its way is reused)",
            "trainox_wait {job: <id>}",
            "trainox_export {project: $project, format: $format, out: './export'} — the same command with -o downloads the finished archive",
            "trainox_medical_export_coco {project: $project, out: 'labels.json'} — COCO with provenance, for a medical project",
        ],
        "proof": ["cli/test_product_cli_v101.py", "test_examples_v75.py"],
    },
    {
        "name": "share_a_project",
        "title": "Share a project: roles, spending, and who did what",
        "description": "a role decides what a member may do; spending is per person, with a monthly cap; every change to the project is in the activity log.",
        "arguments": [{"name": "project", "required": True}, {"name": "email", "description": "the person to invite", "required": True},
                      {"name": "role", "description": "admin, editor or viewer", "required": False}],
        "steps": [
            "trainox_members_invite {project: $project, email: $email, role: $role} — the address comes back masked",
            "they accept: trainox_invites_list then trainox_invites_accept {token: <id>}",
            "trainox_members_list {project: $project} — your_role and what each person may do",
            "trainox_members_spending {project: $project, user_id: <id>, on: true, monthly_cap: 500} — only the owner",
            "trainox_members_role {project: $project, user_id: <id>, role: 'admin', confirm_admin: true} — only the owner grants admin",
            "trainox_audit_list {project: $project} — who changed what, append-only",
        ],
        "proof": ["test_team_audit_v1011.py"],
    },
    {
        "name": "medical_import",
        "title": "Import de-identified medical images (research use only)",
        "description": "a medical project de-identifies DICOM headers by whitelist on the server, reports what it dropped, and keeps the original out of storage. Research use only, no clinical claim.",
        "arguments": [{"name": "project", "required": True}, {"name": "archive", "description": "a .zip of DICOM files", "required": True}],
        "steps": [
            "trainox_project_modality {project: $project, modality: 'xray'} — or ct, mri, ultrasound, pathology",
            "trainox_medical_terms {verb: 'accept', project: $project, yes: true} — the research-use terms, once per project",
            "trainox_medical_import {kind: 'dicom', source: $archive, project: $project, confirm_deidentified: true, idempotency_key: '<id>'}",
            "trainox_import_status {id: 'medical-<n>'} — queued → running → done | partial, with the step list",
            "trainox_medical_imports {verb: 'report', id: <n>, project: $project} — what was dropped, hashed UIDs, counts",
            "trainox_medical_imports {verb: 'release', id: <n>, project: $project} — the pictures join the dataset",
        ],
        "proof": ["test_medical_dicom_v96.py", "cli/test_docs_v83.py"],
    },
    {
        "name": "label_a_ct_volume",
        "title": "Label a CT volume: three planes, one drawn mask, measurements in millimetres",
        "description": "A volume is a stack of stored slices. Look at it in three planes, draw one mask, carry it along the stack, confirm what is right, and read the volume in mm³ — or export the masks as NIfTI / DICOM-SEG.",
        "arguments": [{"name": "project", "required": True}, {"name": "series", "description": "the series id", "required": True}],
        "steps": [
            "trainox_series_view {series_id: $series, project: $project} — the geometry, the three planes, what is measurable",
            "trainox_series_plane {series_id: $series, project: $project, plane: 'coronal', index: <n>, out: 'cut.png'} — a cut across the stack",
            "draw one mask on the slice you choose (the segmentation studio, or Smart Select) — that is the seed",
            "trainox_masks_propagate {series_id: $series, project: $project, image: <seed picture id>, cls: '<class>', slices: 8} — a job, no credits",
            "trainox_wait {job: <id>} — one line per slice, with the overlap that decided whether to go on",
            "trainox_review_summary {project: $project, kind: 'segment'} then trainox_approve {project: $project, kind: 'segment', above: 0.5, yes: true} — every propagated mask waits for a person",
            "trainox_series_measure {series_id: $series, project: $project} — area per class and volume in mm³; an unconfirmed mask is not counted",
            "trainox_series_finding {series_id: $series, project: $project, cls: '<class>', value: 'yes'} and trainox_series_review {series_id: $series, project: $project, status: 'approved'}",
            "trainox_export {project: $project, format: 'nifti_masks'} — one NIfTI per class per series, with the import's own affine (or dicom_seg)",
        ],
        "proof": ["test_series_3d_v102.py", "test_propagate_v102.py", "test_export_masks_v102.py"],
    },
    {
        "name": "write_the_methods_section",
        "title": "Write the Methods section: a pack a reviewer can check",
        "description": "One document per trained model with the dataset version and its hashes, the split fingerprint, the training configuration, the metrics, a Methods paragraph and a BibTeX entry — plus a datasheet for the data itself. Byte-stable, and verifiable later.",
        "arguments": [{"name": "project", "required": True}, {"name": "model", "description": "the trained model's id", "required": True}],
        "steps": [
            "trainox_datasheet_set {version_ref: <version id>, project: $project, set: ['licence=CC-BY-4.0', 'source=...']} — only the owner knows these; what is not typed prints as \"not stated\"",
            "trainox_datasheet_show {version_ref: <version id>, project: $project, markdown: true} — the data's own page: counts, classes, splits, schema_version (v2 frozen targets vs legacy_exploratory v1), de-identification, limitations",
            "trainox_pack_show {model_id: $model} — read `methods` (including validation-locked threshold provenance, evaluation coverage, flip_policy, runtime_versions) and `citation.bibtex`",
            "trainox_pack_download {model_id: $model, out: 'pack.zip'} — pack.json, methods.md, citation.bib, datasheet.md",
            "trainox_pack_verify {model_id: $model, file: 'pack.json'} — before you submit, and again after review: `self_hash` catches an edited file, `recomputed.label_hash` catches a box/mask/class/confirmed-empty edit after the version was frozen",
        ],
        "proof": ["test_pack_v102.py"],
    },
    {
        "name": "reader_agreement_gold",
        "title": "Two radiologists, one gold standard",
        "description": "The same pictures, read blind by 2-5 members; the disagreement measured "
                       "(kappa, IoU, Dice), the resolution written as ordinary gold labels, the gold set "
                       "promoted as the test-split candidate. Blindness is the server's: nobody can read "
                       "another seat's labels while the set is open.",
        "arguments": [{"name": "project", "required": True, "description": "the project (medical or not)"},
                      {"name": "set", "required": False, "description": "an existing set id, to resume"}],
        "steps": [
            "trainox_readers_create {project: $project, name: '…', dataset: 'train', reader: [<user id>, <user id>]} — 2-5 members, any role; the picture list freezes here",
            "each reader: trainox_readers_open {set_id: $set, project: $project} — THEIR assignment id and studio link; on a medical project trainox_readers_consent {assignment_id: <id>, project: $project} first",
            "each reader: trainox_readers_mark {assignment_id: <id>, project: $project, image: <id>, cls: '<class>', box: '0.4,0.5,0.2,0.3'} and trainox_readers_done per finished picture — a picture with no finding is still finishable",
            "trainox_readers_show {set_id: $set, project: $project} — progress per reader, counts only, never labels",
            "trainox_readers_close {set_id: $set, project: $project} — labels freeze; before this, the report answers set_still_open",
            "trainox_readers_report {set_id: $set, project: $project} — kappa with its plain words (null = no variance, never 1.0), per-pair F1/IoU/Dice, reader bias, the disagreement ranking",
            "per disagreement: trainox_readers_image {set_id: $set, project: $project, image: <id>} — every reader's boxes side by side — then trainox_readers_adjudicate {set_id: $set, project: $project, image: <id>, from_reader: <position>} (or waive: true)",
            "trainox_readers_promote_test {set_id: $set, project: $project, dataset: 'test', confirm: true} — the gold pictures become the test-split candidate (the held-out confirm applies)",
        ],
        "proof": ["test_readers_v102.py"],
    },
    {
        "name": "troubleshoot",
        "title": "Something failed — find out what, in order",
        "description": "the order of checks when a call fails: reachability, the key, the job, the code.",
        "arguments": [],
        "steps": [
            "trainox_doctor — exit 7 the server cannot be reached (retry later; running jobs survive), 6 the key, role or terms, 1 the key was refused",
            "trainox_status {job: <id>} — the job's status, progress, message, error and steps",
            "read trainox://guide/errors for the code the error carried: meaning, cause, fix, next_action, retry",
            "retry with the SAME idempotency_key after a timeout: you get the first answer back, never a second charge",
            "trainox_cancel {job_id: <id>, yes: true} — a job that should not finish",
        ],
        "proof": ["cli/test_discipline_v102.py"],
    },
    {
        "name": "connect_your_pacs",
        "title": "Connect your PACS and import a series, de-identified",
        "description": "A DICOMweb server (Orthanc, dcm4chee) connected read-only; one series fetched and "
                       "pushed through the SAME medical import an upload gets — whitelist de-identification, "
                       "the report, your release. The secret lives in your environment, is sealed at rest, "
                       "and is never answered back.",
        "arguments": [{"name": "project", "description": "a medical project (its modality is set)", "required": True},
                      {"name": "pacs_url", "description": "the DICOMweb root, e.g. https://pacs…/dicom-web", "required": True}],
        "steps": [
            "trainox_source_add {name: 'the PACS', project: $project, kind: 'dicomweb', url: $pacs_url} — "
            "the address must be public: private and metadata ranges are refused (host_not_allowed)",
            "trainox_source_test {source_id: <id>, project: $project} — one real read-only call, answered in words",
            "trainox_source_browse {source_id: <id>, project: $project} — the studies, by de-identified criteria only",
            "trainox_source_browse {source_id: <id>, project: $project, study: <study_uid>} — that study's series",
            "trainox_source_import {source_id: <id>, project: $project, dataset: 'slices', study: <study_uid>, "
            "series: <series_uid>, confirm_deidentified: true, idempotency_key: '<your run id>'} — a fetch job with steps",
            "trainox_status {job: <fetch job id>} until it names the medical import it created",
            "trainox_medical_imports {project: $project} — the import's progress and its de-identification report",
            "read the report, then release the pictures into the dataset (the same two-step every upload follows)",
            "trainox_source_recheck {source_id: <id>, project: $project} — later: what is NEW on the PACS since this look",
        ],
        "proof": ["test_sources_v102.py"],
    },
    {
        "name": "check_model_rights",
        "title": "Check permissive model capabilities and download a model's LICENSE_NOTICE.txt",
        "description": "Inspect the approved 100% permissive catalog (Apache-2.0 / BSD-3-Clause / MIT, zero Objects365) "
                       "and verify an individual trained model's commercial, RUO, phone-demo, and attribution rights "
                       "before embedding or publishing.",
        "arguments": [{"name": "project", "description": "the project owning the trained model", "required": True},
                      {"name": "model", "description": "trained model id to inspect", "required": True}],
        "steps": [
            "trainox_models_capabilities {task: 'detect'} — inspect approved permissive families, tiers, licenses, and action matrix",
            "trainox_models {project: $project} — list trained models in the project and check weights_format",
            "trainox_models_rights {model_id: $model, notice: true} — retrieve truthful rights, LICENSE_NOTICE.txt, and sidecar license metadata",
        ],
        "proof": ["test_v130a_permissive_foundation.py"],
    },
    {
        "name": "smart_select_mask",
        "title": "Interactive SAM 2.1 Smart Select mask preview, refinement, and explicit commit",
        "description": "Drive the same warm Apache-2.0 SAM 2.1 Smart Select lane as Seg Studio: preview and refine stay strictly draft-only (zero Label writes), and explicit commit writes ground-truth polygon labels without ever auto-approving.",
        "arguments": [
            {"name": "project", "description": "the project name or id", "required": True},
            {"name": "image_id", "description": "target picture id", "required": True},
            {"name": "cls", "description": "class name or id to assign", "required": True},
        ],
        "steps": [
            "trainox_seg_preview {image_id: $image_id, project: $project, point: ['0.5,0.5:pos'], idempotency_key: '<preview-key>'} — creates a draft SAM 2.1 request (Scope.RUN) and waits for masks; writes zero labels",
            "trainox_seg_status {request_id: <id>} — inspect polygons, tight bbox, cleanup.remove_not_taken, model_provenance, and next_actions (Scope.READ)",
            "trainox_seg_refine {request_id: <id>, point: ['0.2,0.2:neg']} — append a negative refinement click (or trainox_seg_discard {request_id: <id>} to abandon the draft cleanly)",
            "trainox_seg_assign {request_id: <refined_id>, project: $project, cls: $cls, idempotency_key: '<assign-key>'} — explicitly commits ground-truth polygon Label row(s) (Scope.WRITE); increments labels_version and never auto-approves",
            "trainox_labels_list {image_id: $image_id} — verify the committed polygon mask alongside any pre-existing labels",
        ],
        "proof": ["test_smart_select_mcp_g28.py"],
    },
]


def prompt_messages(recipe: Dict[str, Any], arguments: Dict[str, str]) -> List[Dict[str, str]]:
    text = [f"# {recipe['title']}", recipe["description"], ""]
    for i, step in enumerate(recipe["steps"], 1):
        line = step
        for k, v in (arguments or {}).items():
            line = line.replace(f"${k}", str(v))
        text.append(f"{i}. {line}")
    text += ["", "Every tool mirrors one CLI command (the same names, arguments and exit codes); read trainox://guide/cli "
                 "for the table and trainox://guide/errors for what a refusal means."]
    return [{"role": "user", "text": "\n".join(text)}]
