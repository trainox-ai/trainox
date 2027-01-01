# Python library

One file, requests only, every method one REST call — generated from the source.

One file, `cli/trainox.py`, with no dependency beyond `requests`. Every method is one or two REST calls; the CLI is a thin layer over it, so anything the CLI does a script can do in three lines.

```
from trainox import Trainox

tx = Trainox("tx_live_…")                 # or TRAINOX_API_KEY; base_url="https://trainox.ai/api/v1"
project = tx.create_project("helmets")
tx.upload_folder("./photos", project="helmets", dataset="train")
helmet = tx.create_class(project["id"], "helmet")
tx.add_box(image_id=501, class_id=helmet["id"], x=0.5, y=0.5, w=0.2, h=0.3)
job = tx.train(project["id"], epochs=50)        # spends credits — see estimate() first
tx.wait_for(job["id"])
tx.download_model(tx.latest_model(project["id"])["id"], ".")  # preserves server .safetensors filename
```

## class Trainox — 317 methods

Everything you can do with a Trainox API key.

| method | what it does |
|---|---|
| dataset_health(project_id: int, dataset_id: Optional[int]=None) -> dict | The latest health report of a project (or one dataset): `state` (none \| queued \| running \| succeeded \| failed), `stale`, `summary`, `findings` (each with `filter_token` / `images_path` for "show these images") and `next_actions`. Reads only — never computes. |
| dataset_health_refresh(project_id: int, dataset_id: Optional[int]=None, *, wait: bool=True, timeout: float=600.0, idempotency_key: Optional[str]=None) -> dict | Compute the health report again. Small scopes answer at once; a large one runs on the server (202) and, with wait=True, this polls until it is finished. Free (no credits). |
| split_state(project_id: int) -> dict | Pictures per split now, the last automatic splits, whether one can be undone. |
| split_preview(project_id: int, ratio: str='70/20/10', seed: Optional[int]=None, include_negatives: bool=False, keep_test: bool=False) -> dict | Plan a split without changing anything: counts, the class table, warnings and the `token` apply needs. |
| split_apply(project_id: int, token: str, ratio: str='70/20/10', seed: Optional[int]=None, include_negatives: bool=False, keep_test: bool=False, confirm_replace_test: bool=False, idempotency_key: Optional[str]=None) -> dict | Apply exactly the previewed plan (same settings + its token). Moves rows only; undo within the window. |
| split_undo(project_id: int, run_id: Optional[int]=None) -> dict | Undo the latest automatic split (or run_id) while its undo window is open. |
| versions(project_id: int) -> List[dict] | The project's dataset versions, newest first. |
| version(project_id: int, version_id: int) -> dict | One version: split table, classes, missing pictures, the difference from the previous version. |
| create_version(project_id: int, name: str='', note: str='', idempotency_key: Optional[str]=None, include_rejected: bool=False) -> dict | Freeze the current labeled pictures and their labels as a new version (or get the latest identical one back with deduplicated=True). |
| compare_versions(project_id: int, version_id: int, other_id: int) -> dict | Pictures / classes added and removed, instances by class, between two versions. |
| resolve_version(project_id: int, ref) -> dict | Resolve a dataset version by database id ('9', '#9'), sequence number ('v1', '1'), or 'latest'. |
| augmentation_preview(project_id: int, image_ids: List[int], augment: str='standard', augment_custom: Optional[Dict[str, float]]=None, allow_flips: bool=False, seed: int=0, allow_anatomical_flips: bool=False) -> dict | Up to six of the project's pictures with an augmentation preset applied and their boxes moved with them (drawn on the server, nothing stored): {examples: [{image_id, data_url, transform, boxes}], note, truncated}. |
| active_estimate(project_id: int, model_id: int, kind: str='next', splits: Optional[List[str]]=None) -> dict | What a "label next" (kind next) or "label mistakes" (kind mistakes) check would cost (nothing starts). |
| active_start(project_id: int, model_id: int, kind: str='next', limit: int=50, splits: Optional[List[str]]=None, idempotency_key: Optional[str]=None) -> dict | Start a check (SPENDS CREDITS like a prediction). An identical one on unchanged data is returned instead (deduplicated=True). The run follows the job: queued → running → succeeded (then `items`) \| failed \| canceled. |
| active_run(project_id: int, run_id: int) -> dict | One check: status, then the ranked `items` with reasons, `images_path` (the gallery filter), `stale`. |
| active_wait(project_id: int, run_id: int, timeout: float=3600.0) -> dict |  |
| active_dismiss(project_id: int, run_id: int, image_id: int, kind: str, label_id: Optional[int]=None) -> dict | Keep my label: hide one suggestion of a check (labels are not touched). |
| compare_models(project_id: int, model_ids: List[int]) -> dict | Two to five models side by side: provenance, val + test scores, per-class table, time, credits, size; `comparable`, the red `banner` when they are not, and `best` (with the rule text) only when they are. |
| compare_models_csv(project_id: int, model_ids: List[int]) -> str | The same comparison as CSV (one row per model; a medical project ends with the research-use-only line). |
| account() -> dict | The profile: email, display_name, company, role, use_case, timezone, avatar_url / avatar_source and the field limits. A `read` key may call it. |
| account_update(**fields) -> dict | Change display_name, company, role, use_case and/or timezone (all-or-nothing; too long is refused, never cut; there is no language setting — Trainox is English only). Returns {changed, profile}. Needs a `write` key. The sign-in address cannot be changed with a key. |
| account_avatar(path: str) -> dict | Upload a profile picture (still PNG / JPEG / WebP). The server keeps only a re-encoded 256 px PNG. |
| account_avatar_remove() -> dict | Remove the uploaded picture (back to the sign-in provider's picture or the initial). |
| account_export(*, wait: bool=True, timeout: float=300.0, idempotency_key: Optional[str]=None) -> dict | Start "download my data" (metadata only: no pictures, no keys, no wallet addresses). With wait=True, polls until it is finished; the answer's `download_url` is short-lived — ask again for a fresh one. |
| account_export_status(export_id: Optional[int]=None) -> dict | The newest export (or one by id), with a fresh `download_url` when it succeeded. |
| account_export_download(export: dict, dest: str) -> str | Save a finished export's JSON to `dest`. The link may be a storage link or a path on this server. |
| notifications(*, unread: bool=False, limit: int=50) -> dict | {unread, results: [{id, event, title, detail, link, created_at, read, email}]} — newest first. |
| notifications_read(ids: Optional[List[int]]=None, *, all: bool=False) -> dict | Mark some (ids) or all notifications read. Returns {marked, unread}. Needs a `write` key. |
| notification_prefs() -> dict | Per event: label, whether it is e-mailed, its default, and whether it can be turned off. |
| notification_prefs_set(**events: bool) -> dict | Turn the e-mail of events on / off, e.g. notification_prefs_set(predict_finished=True). `write` key. |
| label_review_queue(project_id: int, *, status: str='needs_review', limit: int=50, after: int=0) -> dict | The pictures with this label status (needs_review by default), in id order, and the progress text "N of M reviewed". Page with `after` = the answer's next_after. |
| set_label_status(project_id: int, image_ids: List[int], status: str, *, comment: str='', series_id: Optional[int]=None, idempotency_key: Optional[str]=None) -> dict | Set needs_review / approved / rejected (a one-line comment is required) / labeled (clears it) for up to 5 000 pictures of one project — or every slice of `series_id`. Needs a `write` key. |
| set_image_status(image_id: int, status: str, *, comment: str='') -> dict | One picture's label status (PATCH /images/<id>/status/): needs_review / approved / rejected (comment required) / labeled. Needs a `write` key. |
| label_status_history(image_id: int) -> dict | Who changed a picture's label status, when, from → to, with the comment (newest first). |
| members(project_id: int) -> dict | Who is in the project and in which role (owner / admin / editor / viewer), your own role, the sharing switches; open invitations and full addresses only when you are owner or admin. |
| invite_member(project_id: int, email: str, role: str='', *, can_spend: bool=False, monthly_cap: int=0, confirm_admin: bool=False, idempotency_key: Optional[str]=None) -> dict | Invite an address as admin / editor / viewer (medical projects default to viewer). The answer carries the one-time `accept_url` (PUBLIC_BASE_URL + /invite/…, 7 days, that address only). Owner or admin; `write` key. Only the owner invites an admin, and only with confirm_admin=True (read roles() first); only the owner sets can_spend / monthly_cap. A retry with the same idempotency_key sends no second invitation. |
| set_member_role(project_id: int, user_id: int, role: str, *, confirm_admin: bool=False) -> dict | Make a member admin / editor / viewer (never the owner; nobody changes their own role). Granting or taking away admin is the owner's, with confirm_admin=True (V101.1). |
| set_member_spending(project_id: int, user_id: int, *, can_spend: Optional[bool]=None, monthly_cap: Optional[int]=None) -> dict | Owner only: may this member start paid work billed to you, and their monthly limit (0 = none). |
| allowance(project_id: int) -> dict | What the project owner allows YOU here: role, can_spend, cap_credits_per_period, used_in_period, remaining, resets_at / resets_on, owner_has_set_cap, pending_request, message — from the ledger. The owner sees "billed to you"; a member never sees the owner's balance. |
| spending_requests(project_id: int) -> list | The owner / admins: every spending request of the project; a member: their own. |
| request_spending(project_id: int, *, kind: str='access', requested_cap: int=0, message: str='', idempotency_key: Optional[str]=None) -> dict | Ask the owner for spending access (kind "access") or a higher monthly limit (kind "cap", requested_cap). One open request per member; the owner is notified. Needs a `write` key. |
| approve_spending_request(project_id: int, request_id: int, *, monthly_cap: Optional[int]=None, note: str='') -> dict | Owner only: switch spending on for the asker with `monthly_cap` (the asked-for one when None; 0 = none). |
| decline_spending_request(project_id: int, request_id: int, *, note: str='') -> dict | Owner only: decline, with a note the member reads. |
| withdraw_spending_request(project_id: int, request_id: int) -> dict | Take back your own open request. |
| roles() -> dict | What each role allows, in plain words (the same text the app's grant dialog shows). |
| remove_member(project_id: int, user_id: int) -> dict | Remove a member; it takes effect on their next request. |
| leave_project(project_id: int) -> dict | Leave a project you are a member of (the owner transfers it first). |
| transfer_project(project_id: int, user_id: int) -> dict | Offer ownership to an admin; it moves when they accept the returned `accept_path`. Owner only. |
| revoke_invite(project_id: int, invite_id: int) -> dict | Revoke an open invitation (its link stops working). |
| project_sharing(project_id: int) -> dict | {viewer_can_export, members_who_can_spend, billed_to}; spending is per member (set_member_spending). |
| set_project_sharing(project_id: int, **switches: bool) -> dict | e.g. set_project_sharing(7, viewer_can_export=True). |
| project_audit(project_id: int, *, actor: Optional[int]=None, group: Optional[str]=None, since: Optional[str]=None, until: Optional[str]=None, before: Optional[int]=None, limit: Optional[int]=None) -> dict | The project's activity log, newest first (owner / admin: everyone's; editor / viewer: their own). group: member \| data \| jobs \| models \| settings \| refused; since / until: YYYY-MM-DD; page with before=<id>. |
| audit_trace(project_id: int, event_id: int) -> dict | The chain of grants behind one event (who gave its actor their role, and so on up to the owner). |
| my_invites() -> dict | Open invitations sent to your own address. |
| invite_info(token: str) -> dict | What accepting an invitation means (project, role, medical terms) — only for the invited address. |
| decline_invite(token: str) -> dict | Decline an invitation sent to your address (the link stops working). |
| accept_invite(token: str, *, accept_terms: bool=False) -> dict | Accept an invitation (or an ownership transfer) while signed in as the invited address. A medical project also needs accept_terms=True (research use only). |
| onboarding(project_id: Optional[int]=None, task: Optional[str]=None) -> dict | The getting-started & guided-continuation state, computed live from the project and task. |
| onboarding_set_dismissed(dismissed: bool) -> dict | Hide (True) or show again (False) the checklist in the app. Needs a `write` key. |
| finetune_check(project_id: int, base_artifact_id: int, *, task: str='', epochs: Optional[int]=None, imgsz: Optional[int]=None, variant: str='', lr0: Optional[float]=None, augment: str='', preprocess: Optional[Any]=None, acknowledged: Optional[List[str]]=None) -> dict | V102.14.22 — what you should be told before continuing from a model. |
| sample_create(*, medical: bool=False, kind: str='', idempotency_key: Optional[str]=None, wait: bool=True, on_step: Optional[Callable[['Job'], None]]=None, poll_seconds: float=2.0, timeout_seconds: int=1800) -> dict | Create a sample project drawn from a fixed seed, labeled and split. No credits; the pictures count toward the picture allowance. |
| dataset_catalog() -> dict | Public datasets you can try: license, source and which importer takes each (nothing is downloaded). |
| whoami() -> Account | The account, the key, its scope and the balance. Costs nothing. |
| usage(window_days: int=30) -> Usage | Where the credits went, and what is left. Free, `read` is enough. |
| statement(*, member: Any=None, scope: Optional[str]=None, flow: str='all', limit: int=20, offset: int=0) -> dict | The credit statement as the app shows it: one entry per run with `started_by`, plus `members_this_month`. member="me" \| <user id> filters this account's runs by who started them; scope="started_by_me" lists the runs YOU started in other owners' projects (billed to them; their balance is never shown). |
| transactions(limit: int=20) -> List[dict] | The raw ledger, newest first. Each row carries the balance AFTER it, so a disputed charge can be traced without replaying the whole list. |
| deposits(limit: int=20, status: str='') -> dict | V104.5 — your on-chain deposits, newest first: EVERY transfer to your deposit addresses, credited or not. Each row: status (credited \| dust_zero \| failed_sanity), email (sent \| silent \| none), the credits it made and one plain `sentence`; `rules.email_min_usdt` is the e-mail floor (an exact Decimal string): a credited deposit at or above it sends ONE e-mail, a smaller one is credited silently. There is no minimum and no maximum: anything that makes one credit is credited. |
| projects() -> List[dict] | Every project you own. |
| project(project_id: int) -> dict | One project, with its image and label counts. |
| update_project(project_id: int, **fields) -> dict | Change a project's own fields (PATCH /projects/<id>/): `name`, `description`, `modality`, `is_public`. |
| set_modality(project_id: int, modality: str) -> dict | `update_project(project_id, modality=…)` — the kind of pictures (general, radiology, pathology, …). |
| find_project(name: str) -> Optional[dict] | A project by exact name, or None. |
| resolve_project(name_or_id, *, allow_numeric_name_fallback: bool=True) -> dict | Turn what a person typed into one active project, or say why it did not. |
| resolve_archived_project(name_or_id) -> dict | Turn what a person typed into one archived project, using canonical ID-first precedence. |
| create_project(name: str, task_type: str=TASK_DETECTION, description: str='') -> dict | Make a project. |
| archive_project(project_id: int) -> None | Archive a project: it leaves the list, and its images go with it. |
| active_work(project_id: int) -> dict | What is still running on a project, and whether it can be archived. |
| restore_project(project_id: int) -> dict | Bring an archived project, and its images, back. |
| archived_projects() -> List[dict] | Projects in the archive. They do not appear in projects(). |
| purge_project(project_id: int) -> None | Permanently destroy a project. NOT AVAILABLE TO API KEYS. |
| datasets(project_id: Optional[int]=None) -> List[dict] |  |
| create_dataset(project_id: int, name: str, split: str='') -> dict | Make a dataset (a split) inside a project. |
| resolve_class(project_id: int, name_or_id) -> dict | One class of a project, by id or by name (exact first, then the only partial match). V102 P4. |
| classes(project_id: int) -> List[dict] |  |
| create_class(project_id: int, name: str, color: str='#22c55e') -> dict | Also an upsert, and case-insensitive: "Dog" and "dog" are one class. |
| rename_class(class_id: int, new_name: str, color: str='') -> dict | Give a class a different name. Every label keeps pointing at it. |
| delete_class(class_id: int, i_understand: bool=False, project_id: Optional[int]=None) -> None | Remove a class **and every label that uses it**. Destructive. |
| class_counts(project_id: int) -> Dict[str, int] | How many labels each class has. Useful before deleting one. |
| images(project_id: int, page: int=1, page_size: int=100, *, dataset_id: Optional[int]=None, filter: Optional[str]=None, has: Optional[str]=None, **filters) -> dict | One page: {"count", "next", "previous", "results"}; every row carries `label_count`, `box_count`, `mask_count` (V102 P1) and `class_ids` / `class_ids_more` (V114: the picture's distinct class ids, ascending, at most 12, and how many more). `filter` = a saved-list token (a health finding's `filter_token`, `image_filter()`), listed in the list's own order; `has` = boxes \| masks \| both \| neither \| empty. |
| image_counts(project_id: int, *, dataset_id: Optional[int]=None, filter: Optional[str]=None, **filters) -> dict | V102 P1 — {"all", "boxes", "masks", "both", "neither", "empty"} over the same list `images()` shows. |
| image_filter(token: str) -> dict | V102 P1 — what a saved-list token stands for: label, source, scope, `images`, `by_dataset` (one row per split with its own `app_link`), `expires_at`, `stale` (pictures or labels changed since the check). |
| create_image_filter(project_id: int, *, image_ids: Optional[List[int]]=None, status: Optional[str]=None, series_id: Optional[int]=None, dataset_id: Optional[int]=None, label: str='') -> dict | V102 P1 — mint a saved-list token from ids (in order, ≤ 5 000), a review status (needs_review …) or a series; the answer is `image_filter()`'s plus `app_link`. READ scope: a list is a view bookmark. |
| all_images(project_id: int, page_size: int=200, **filters) -> Iterator[dict] | Every image, page by page, as a generator. |
| count_images(project_id: int, **filters) -> int |  |
| upload_image(dataset_id: int, path: str) -> dict | One image file. jpg/png/webp, up to 15 MB. |
| image_url(image_id: int) -> str | A URL you can download this image from. |
| add_box(image_id: int, class_id: int, x: float, y: float, w: float, h: float, extra: Optional[dict]=None) -> dict | One YOLO-normalised box. |
| labels_of(project_id: int, dataset_id: int, image_ids: List[int]) -> Dict[str, List[dict]] | Labels for many images in one request, grouped by image id. |
| model_zoo(task: str='both') -> List[dict] | Built-in models available for auto-labelling. |
| trained_models(project_id: Optional[int]=None) -> List[dict] | Models you have trained. Pass a project id to narrow it. |
| latest_model(project_id: int) -> dict | The newest model of a project that can still be downloaded. |
| resolve_model(project_id: int, name_or_id) -> dict | Turn what a person typed into one trained model of this project. |
| model_download_url(artifact_id: int) -> dict | A short-lived link to one model's weights file (.safetensors, legacy .pt, or exported .onnx). |
| download_model(artifact_id: int, save_to: str, on_progress: Optional[Callable[[int, int], None]]=None) -> str | Save a trained model to disk. Returns the path actually written. |
| download_model_sidecar(artifact_id: int, save_to: str) -> str | V104.10 — save an EXPORTED model's sidecar JSON (class order, picture size, thresholds, the check against the original) next to the file. Returns the path written. Raises TrainoxError(code="no_sidecar") for a model that has none — a trained .safetensors checkpoint, which carries its own manifest and class names. |
| estimate(project_id: int, epochs: Optional[int]=None, variant: str='fast', task: str='detect', imgsz: Optional[int]=None, arch: str='', lr0: Optional[float]=None, allow_anatomical_flips: bool=False, **extra) -> Estimate | What a training run would cost, and whether you can afford it. |
| upload_predict_input(project_id: int, path: str, on_progress: Optional[Callable[[int, int], None]]=None) -> PredictInput | Upload one image, a .zip of images, or a VIDEO to predict over. `write`. |
| predict_input(input_id: int) -> PredictInput |  |
| delete_predict_input(input_id: int) -> None |  |
| predict_estimate(project_id: int, artifact_id: int, *, dataset_id: int=0, input_id: int=0, whole_project: bool=False, images: int=0, video_seconds: float=0, fps: float=0, conf: float=0.25, iou: float=0.45, imgsz: int=640, classes: Optional[List[str]]=None, frame_stride: int=1, outputs: Optional[List[str]]=None) -> PredictEstimate | What a prediction run would HOLD, and whether it can start. Free. |
| predict_batch(project_id: int, artifact_id: int, *, dataset_id: int=0, input_id: int=0, whole_project: bool=False, conf: float=0.25, iou: float=0.45, imgsz: int=640, max_det: int=300, classes: Optional[List[str]]=None, outputs: Optional[List[str]]=None, frame_stride: int=1, run_again: bool=False, idempotency_key: str='') -> Job | Run one of your models over a dataset, the whole project, or an upload (images, a zip, or a video). SPENDS CREDITS (held now, settled by real GPU seconds). `run`. |
| predict_runs(project_id: int=0, artifact_id: int=0, *, limit: int=50) -> List[dict] | Your predict runs, newest first (optionally one project / one model). `read`. |
| detect(project_id: int, image: str='', *, image_url: str='', artifact_id: int=0, conf: float=0.25, iou: float=0.45, imgsz: Optional[int]=None, max_det: int=300, classes: Optional[List[str]]=None, annotated: bool=False, idempotency_key: Optional[str]=None) -> Job | The PUBLIC API: one picture (a path, or a public `image_url`), priced FLAT per image, answered as a job. `run`, API keys only. |
| detections(job_id: int) -> dict | V101 F10 — a finished public detect job's detections, inline: {model_id, image: {w, h}, detections: [{class, class_id, confidence, box: {x, y, w, h} px, polygon?}]}. Raises NOT_FINISHED while it runs. |
| detect_info() -> dict | What one detect call costs and allows: credits per picture / per call, rate, byte cap, results retention. |
| predict_results(job_id: int) -> PredictResults | The summary and fresh download links of a finished predict job. |
| download_predict_outputs(job_id: int, folder: str, kinds: Optional[List[str]]=None, on_progress: Optional[Callable[[int, int], None]]=None) -> List[str] | Save a finished run's files into `folder`. Returns the paths. |
| predict_and_wait(project_id: int, artifact_id: int, *, save_to: str='', max_credits: Optional[int]=None, poll_seconds: int=5, timeout_seconds: int=6 * 3600, on_progress: Optional[Callable[[Job], None]]=None, **source_and_params) -> PredictResults | Estimate, refuse if over `max_credits`, start, wait, fetch results, and save the files when `save_to` is given. The whole task in one call. |
| medical_config() -> dict | What this server offers for medical imaging: modalities, installed import kinds, caps, the terms text. |
| medical_terms(project_id: int) -> dict | The de-identification terms and whether you accepted them for this project. |
| medical_terms_accept(project_id: int) -> dict | Record that the pictures of this project are de-identified and yours to use (once per project). |
| medical_estimate(project_id: int, *, kind: str='dicom', size_bytes: int=0, source_items: int=0, window: str='') -> dict |  |
| medical_import(project_id: int, path: str, *, kind: str='dicom', dataset_id: Optional[int]=None, window: str='', windows: Optional[List[str]]=None, axis: str='', labels_path: str='', class_map: Optional[Dict[str, str]]=None, stride_s: Optional[float]=None, every_n_frames: Optional[int]=None, max_frames: Optional[int]=None, auto_release: bool=False, source_items: int=0, idempotency_key: Optional[str]=None, confirm_deidentified: bool=False, input_key: Optional[str]=None) -> 'MedicalImport' | Upload an archive and start its conversion. |
| medical_imports(project_id: int, *, status: str='', kind: str='', page: int=1, page_size: int=25) -> List['MedicalImport'] |  |
| medical_import_detail(project_id: int, import_id: int) -> 'MedicalImport' |  |
| wait_for_medical_import(project_id: int, import_id: int, *, poll_seconds: int=3, timeout_seconds: int=6 * 3600, on_progress: Optional[Callable[['MedicalImport'], None]]=None) -> 'MedicalImport' |  |
| cancel_medical_import(project_id: int, import_id: int) -> 'MedicalImport' |  |
| release_medical_import(project_id: int, import_id: int, *, include_flagged: bool=False, idempotency_key: Optional[str]=None) -> dict | Move the converted pictures into the dataset (series order). Idempotent. |
| medical_import_report(project_id: int, import_id: int) -> dict | The de-identification report: profile, dropped-tag counts by group, rejects by masked name and code. |
| series(project_id: int, *, kind: str='') -> List[dict] |  |
| series_detail(project_id: int, series_id: int, *, page: int=1, page_size: int=100) -> dict |  |
| rename_series(project_id: int, series_id: int, label: str) -> dict |  |
| move_series(project_id: int, series_id: int, dataset_id: int) -> dict |  |
| delete_series(project_id: int, series_id: int) -> dict | Purge the series and every picture in it. Irreversible. |
| series_planes(project_id: int, series_id: int, force: bool=False) -> dict | What the three-plane view can show. `force=True` also offers the reformatted planes when the quality rule says they are unreliable (V102.4.17); the verdict in `reformat` is unchanged and `reformat.forced` says they are only there because you asked. |
| series_plane(project_id: int, series_id: int, plane: str, index: int, save_to: str='', *, window: str='', level: Optional[float]=None, width: Optional[float]=None, scale: bool=True, force: bool=False) -> dict | One cut of one plane as a PNG. With `save_to` the bytes are written there; the answer always carries the plane, the index, the pixel size and the millimetres per pixel (from the response headers). |
| series_crosshair(project_id: int, series_id: int, plane: str, index: int, x: int, y: int) -> dict | Where one point of one plane is in the other two, and which stored picture it belongs to. |
| series_measurements(project_id: int, series_id: int, *, class_filter: str='') -> dict | Every label of the series in millimetres: area per slice and volume per class. Where the spacing is unknown the numbers are null and `missing` says what is not available — nothing is guessed. |
| series_findings(project_id: int, series_id: int) -> dict | The series-level labels ("this series contains a lesion") and the series' own review state. |
| set_series_finding(project_id: int, series_id: int, class_id: int, value=True, *, note: str='') -> dict | One answer for one class on the whole series; `value=None` removes it. |
| set_series_review(project_id: int, series_id: int, status: str, *, comment: str='') -> dict | The series' own review state: needs_review, approved, rejected, or "" to clear it. |
| propagate_masks(project_id: int, series_id: int, *, image_id: int, class_id: int, direction: str='both', slices: Optional[int]=None, stop_iou: Optional[float]=None, idempotency_key: Optional[str]=None) -> dict | V102 P4.2 — carry the mask on one slice to the adjacent ones (a job; costs no credits). |
| tracks(project_id: int, series_id: int) -> dict | Every track in one clip: which box is which object on which frame, and which were never drawn. |
| draw_keyframe(project_id: int, series_id: int, *, frame: Optional[int]=None, image_id: Optional[int]=None, cls: str='', box: Optional[Dict[str, float]]=None, track_id: Optional[int]=None) -> dict | Draw one object on one frame. Leave `track_id` out for a new object; pass it to say "this is the same one". Drawing again on a frame MOVES that object rather than adding a second copy. |
| fill_track(project_id: int, series_id: int, track_id: int) -> dict | Fill the frames between this track's keyframes with the straight line between them. |
| clear_track(project_id: int, series_id: int, track_id: int, *, guesses_only: bool=False) -> dict | Remove a track, or only the boxes nobody drew. |
| predicted_tracks(job_id: int, *, iou: Optional[float]=None, skip: Optional[int]=None) -> dict | What a finished VIDEO prediction saw: objects followed across frames, and a count per frame. |
| download_tracks(project_id: int, series_id: int, save_to: str, *, guesses: bool=True) -> dict | The clip as per-frame YOLO plus the tracks JSON, in a zip. |
| set_image_class(image_id: int, class_id=None) -> dict | Set (or clear, with None) the ONE class a picture carries for a classification run. |
| reader_sets(project_id: int) -> dict | This project's reader sets, each with its readers and their progress. |
| create_reader_set(project_id: int, name: str, dataset, readers, *, image_ids=None, count: Optional[int]=None) -> dict | Create one: 2-5 member user ids read the SAME pictures of one dataset without seeing each other. |
| reader_set(project_id: int, set_id: int) -> dict | One set: status, per-reader progress, and (when you hold a seat) your assignment and its terms. |
| open_reader_set(project_id: int, set_id: int) -> dict | Your way in: a fresh saved-list token, your assignment id and the studio link. |
| close_reader_set(project_id: int, set_id: int) -> dict | End the blind phase: labels freeze, the report becomes readable. |
| reader_report(project_id: int, set_id: int) -> dict | The agreement report: kappa with its plain words, per-pair box/mask stats, reader bias, and the disagreement ranking adjudication starts from. 409 `set_still_open` until the set is closed. |
| reader_report_csv(project_id: int, set_id: int, save_to: str) -> dict | The disagreement ranking as CSV (comment lines name the formulas, and RUO where it applies). |
| my_reader_assignments(project_id: int) -> dict | Your seats in this project — where you still have reading to do. |
| reader_consent(project_id: int, assignment_id: int) -> dict | Accept the research-use terms for YOUR seat (a medical project gates labelling on this). |
| reader_done(project_id: int, assignment_id: int, image_id: int, *, done: bool=True) -> dict | Tick (or untick) one picture as finished on YOUR seat. A picture with no finding is finishable. |
| reader_labels(assignment_id: int, *, image_id: Optional[int]=None) -> list | YOUR blind labels on one seat (optionally one picture) — the same shape /labels/ answers. |
| add_reader_label(assignment_id: int, image_id: int, class_id: int, x_center: float, y_center: float, width: float, height: float, *, extra: Optional[dict]=None) -> dict | One blind box on YOUR seat. It lives in its own table: training and export never see it. |
| delete_reader_label(label_id: int) -> dict | Remove one of YOUR blind boxes (another reader's id answers like a missing one). |
| update_reader_label(label_id: int, **fields) -> dict | Move or re-class one of YOUR blind boxes (`label`, `x_center`, `y_center`, `width`, `height`). |
| reader_labels_bulk(assignment_id: int, image_ids) -> dict | YOUR labels of many pictures in one request: {"results": {"<image id>": [...]}}. |
| add_reader_labels(assignment_id: int, image_id: int, labels) -> dict | Many blind labels of ONE picture in one request (each: label, x_center, y_center, width, height, extra?). |
| relabel_reader_labels(assignment_id: int, label_ids, to_class: int) -> dict | Rename the class of many of YOUR blind labels in one request. |
| reader_set_image(project_id: int, set_id: int, image_id: int) -> dict | One picture of a CLOSED set, every reader's boxes side by side — what adjudication looks at. |
| reader_adjudicate(project_id: int, set_id: int, image_id: int, *, from_reader: Optional[int]=None, waive: bool=False) -> dict | Resolve one picture: copy reader N's labels as the picture's gold labels, or waive it. |
| reader_promote_test(project_id: int, set_id: int, dataset, *, confirm: bool=False) -> dict | Move the set's (now gold) pictures into a split — with the same held-out confirm a bulk move has. |
| worker_tokens() -> dict | Your worker tokens, with what each machine is doing. Never the secrets — there are none stored. |
| create_worker_token(name: str, *, worker_id: str='', tier: str='', for_user: Any='') -> dict | Mint one — STAFF ONLY since V120 (a plain account is refused with `worker_token_staff_only`). The secret is in `token` of THIS answer and is never obtainable again. `for_user` (an account id or e-mail) and `worker_id` are required. |
| revoke_worker_token(token_id: int) -> dict | Stop it now. A worker holding it is refused on its next frame. |
| embedding_models() -> dict | The embedding model this server uses, what a vector costs to store, and whose licence it is under. |
| embeddings(project_id: int, *, dataset: Optional[int]=None) -> dict | How much of a project is embedded, and the job doing it if one is running. |
| embed_project(project_id: int, *, dataset: Optional[int]=None, idempotency_key: Optional[str]=None) -> dict | Compute a vector for every picture that has none (a job; costs no credits). |
| search_images(project_id: int, *, text: str='', like: Optional[int]=None, limit: int=50, relative: Optional[float]=None, dataset: Optional[int]=None) -> dict | Find pictures like a description, or like another picture. |
| duplicate_images(project_id: int, *, threshold: Optional[float]=None, dataset: Optional[int]=None) -> dict | Groups of pictures the model cannot tell apart — what to look at before splitting. |
| diverse_images(project_id: int, *, n: int=50, unlabeled: bool=False, dataset: Optional[int]=None) -> dict | The n pictures least like each other: the ones to label first. |
| model_capabilities(task: Optional[str]=None) -> dict | Approved 100% permissive model families, tiers, licenses, pretraining posture, and rights matrix. |
| model_rights(model_id: int, *, include_ort_web: bool=False) -> dict | Truthful rights record, deterministic LICENSE_NOTICE.txt, third-party SPDX texts, and export license block for one trained model artifact. |
| export_formats() -> dict | Every deployment format this server offers, what each one needs installed on a worker, the licence of each runtime, and the warnings that belong to it (a TensorRT engine is built for ONE card). |
| model_exports(artifact_id: int) -> dict | The exports of one trained model: their jobs, their sanity numbers, and the file each one produced. |
| export_model(artifact_id: int, *, fmt: str='onnx', imgsz: Optional[int]=None, half: bool=False, opset: Optional[int]=None, profile: str='standard_onnx', idempotency_key: Optional[str]=None) -> dict | Convert a trained permissive .safetensors model (all 4 tasks: detect, segment, classification, segmentation-medical RUO) to ONNX (a job; costs no credits). |
| model_pack(artifact_id: int) -> dict | The reproducibility pack of a trained model: the dataset version and its hashes, the split and its fingerprint, the training config and why it ended, the metrics, a Methods paragraph, a citation, and a content hash over all of it. The same model always gives the same document. |
| download_model_pack(artifact_id: int, save_to: str) -> dict | The pack as a zip (pack.json, methods.md, citation.bib, README.md, and the version's datasheet). |
| verify_model_pack(artifact_id: int, pack: Optional[Dict[str, Any]]=None) -> dict | Does a pack still match the server? Without a document it recomputes from the stored state (a changed label shows up as a recomputed-hash mismatch); with one it compares that document field by field. |
| datasheet(project_id: int, version_id: int, *, fmt: str='json') | The datasheet of a dataset version: json (dict) or md (text). |
| set_version_provenance(project_id: int, version_id: int, **fields) -> dict | The owner-entered datasheet fields: source, source_url, licence, licence_url, collected, consent_basis, contact, intended_use, not_for, citation. What is not sent stays; "" clears a field. |
| export_coco(project_id: int, split: str='all', *, out_path: Optional[str]=None) -> dict | The inline COCO export with provenance (GET …/export-coco/?split=). |
| import_coco(project_id: int, document: dict, *, mode: str='merge') -> dict | Put a COCO document's annotations back onto this project's pictures (merge \| replace). |
| evaluation(artifact_id: int, *, fmt: str='json') | The held-out evaluation report of a trained model: fmt json (dict) \| csv \| citation (text). Research use only. |
| model_thresholds(artifact_id: int) -> dict | V102 P8 — the per-class prediction thresholds of a trained model: stored, suggested (F1-optimal from the measured test curves), the rule sentence and the class list. |
| set_model_thresholds(artifact_id: int, thresholds: Optional[Dict[str, float]]=None, *, apply_suggested: bool=False, clear: bool=False) -> dict | V102 P8 — store per-class thresholds on the model (Predict and the public detect apply them), apply the F1-optimal suggestions in one move, or clear what is stored. |
| open_model_errors(artifact_id: int, class_name: str, kind: str) -> dict | V102 P8 — the pictures a model got wrong on the test split, as a saved list: kind fp (false alarm) \| fn (miss) \| loc (loose match). Returns the filter token and the gallery link. |
| data_sources(project_id: int) -> dict | The project's connected data sources — hints only, never a secret in any shape. |
| create_data_source(project_id: int, *, kind: str, name: str, config: Dict[str, Any], credentials: Dict[str, str]) -> dict | Connect a source (kind s3 \| dicomweb). The credentials are sealed at rest server-side and are never answered back; pass them from an environment variable, never from a command line. |
| test_data_source(project_id: int, source_id: int) -> dict | One real read-only call: can Trainox see the bucket / the PACS? |
| browse_data_source(project_id: int, source_id: int, **params) -> dict | s3: objects under the prefix (under=, after=, limit=); dicomweb: study= for its series, else studies. |
| recheck_data_source(project_id: int, source_id: int) -> dict | What is NEW since the last look (and this look is remembered). |
| import_from_source(project_id: int, source_id: int, *, dataset_id: Optional[int]=None, keys: Optional[List[str]]=None, study_uid: str='', series_uid: str='', import_as: str='auto', auto_release: bool=False, confirm_deidentified: bool=False, idempotency_key: Optional[str]=None) -> dict | Fetch a selection (bucket keys, or one PACS series) and hand it to the existing importer. |
| revoke_data_source(project_id: int, source_id: int) -> dict | Cut a source off; the row and its import history stay. |
| runs_on(project_id: int) -> dict | V102 P12.2 — where this project's GPU work runs, with the owner's machines as one sentence. |
| set_runs_on(project_id: int, runs_on: str) -> dict | Pin the project's GPU work to the owner's own workers ("own_worker") or back to the platform fleet ("platform"). Owner only; binds at lease time. |
| train(project_id: int, epochs: Optional[int]=None, variant: str='fast', task: str='detect', imgsz: Optional[int]=None, arch: str='', lr0: Optional[float]=None, base_artifact_id: int=0, acknowledged_warnings: Optional[List[str]]=None, idempotency_key: Optional[str]=None, allow_anatomical_flips: bool=False, **extra) -> Job | Start a training run. SPENDS CREDITS. Needs a `run` key. |
| scope_preview(project_id: int, kind: str='auto_label', scope: str='unlabeled', splits=None, pipeline: str='', dataset_id: int=0, prompt: str='', artifact_id: Optional[int]=None, model: str='') -> dict | How many images a run WOULD cover, and roughly what it would cost. |
| auto_label(project_id: int, threshold: float=0.35, scope: str='unlabeled', pipeline: str='', prompt: str='', dataset_id: int=0, splits=None, idempotency_key: Optional[str]=None, **extra) -> Job | Have a model draw boxes. SPENDS CREDITS. Needs a `run` key. |
| plan_prompt(project_id: int, prompt: str, kind: str='label') -> dict | V102 P2 — what a "Describe what to find" description will do, as a DRY RUN (no job, no credits): {"vocabulary", "detector_phrases", "relations" (each with `support` geometric \| unsupported), "attributes", "unsupported", "summary", "warnings", "predicates"}. `kind` = "label" (boxes) or "segment" (outlines). Refusals: prompt_empty (400), prompt_unsupported (422, with the words). READ scope. |
| auto_segment(project_id: int, threshold: float=0.35, scope: str='unlabeled', pipeline: str='', prompt: str='', dataset_id: int=0, splits=None, idempotency_key: Optional[str]=None, **extra) -> Job | Same as auto_label but produces outlines (e.g. pipeline="builtin:pipeline:prompt_seg_owlv2_sam21" for OWLv2 + SAM 2.1). SPENDS CREDITS. |
| suggestion(suggestion_id: int, kind: str='label') -> dict | One auto-label / auto-segment suggestion (`kind` label \| segment). |
| replace_suggestion(suggestion_id: int, fields: dict, kind: str='label') -> dict | PUT: the whole suggestion (label, box, status) — update_suggestion() is the PATCH form. |
| delete_suggestion(suggestion_id: int, kind: str='label') -> None |  |
| pending_images(project_id: int, kind: str='label', **params) -> dict | Pictures with pending suggestions (`kind` label \| segment); paged like /images/. |
| pending_summary(project_id: int, kind: str='label', **params) -> dict | Counts of pending suggestions per dataset / class. |
| approve_all_suggestions(project_id: int, *, kind: str='label', **body) -> dict | Approve every pending suggestion of the project (train split; held-out splits need per-image review). |
| approve_bulk_suggestions(project_id: int, suggestion_ids: List[int], *, kind: str='segment', **body) -> dict | Approve the listed pending suggestions (`kind='segment'` default). |
| reject_all_suggestions(project_id: int, kind: str='label', **body) -> dict |  |
| reject_all_pending_suggestions(project_id: int, **body) -> dict | Auto-segment: reject every PENDING suggestion (approved ones stay). |
| delete_dataset(dataset_id: int) -> None | Delete an EMPTY dataset (409 dataset_not_empty otherwise — move or trash its pictures first). |
| update_dataset(dataset_id: int, fields: dict, replace: bool=False) -> dict |  |
| download_dataset_images(dataset_id: int, out_path: str) -> str | The dataset's pictures as one zip, streamed to `out_path` (SPENDS: a `run` key). |
| update_image(image_id: int, fields: dict, replace: bool=False) -> dict |  |
| locate_image(project_id: int, image_id: int, **filters) -> dict | Which page of the filtered list a picture sits on ({"index", "page", "count"}; 404 = not in that list). |
| replace_image_status(image_id: int, status: str, *, comment: str='') -> dict | PUT form of the label status (set_image_status() is the PATCH form). |
| label(label_id: int) -> dict |  |
| replace_label(label_id: int, fields: dict) -> dict | PUT: the whole label (class + box / polygons) — update_label() is the PATCH form. |
| labels_by_images(project_id: int, dataset_id: int, image_ids: List[int]) | The labels of many pictures in one call (query + body params for cross-version server compatibility). |
| class_label(class_id: int) -> dict |  |
| replace_class(class_id: int, fields: dict) -> dict | PUT: the whole class (name, color) — rename_class() is the PATCH form. |
| replace_project(project_id: int, fields: dict) -> dict | PUT: the whole project row — update_project() is the PATCH form. |
| project_terms(project_id: int) -> dict | The research-use terms a medical project asks for and whether this account accepted them. |
| accept_project_terms(project_id: int, **body) -> dict |  |
| heldout_integrity(project_id: int) -> dict | Were val / test pictures ever bulk-labelled? The held-out guard's own report. |
| scope_preview_get(project_id: int, **params) -> dict | GET form of the scope preview (scope_preview() posts a body). |
| active_runs(project_id: int, **params) -> dict | The active-learning runs of a project (label next / label mistakes). |
| archive_summary() -> dict |  |
| archive_jobs() -> dict |  |
| archive_images_scope(**params) -> dict | What a restore-all would touch (counts per project). |
| restore_all_images(**body) -> dict |  |
| restore_all_projects(**body) -> dict |  |
| replace_profile(fields: dict) -> dict | PUT: the whole profile (display_name, …) — update_profile() is the PATCH form. |
| replace_notification_prefs(fields: dict) -> dict | PUT: every notification preference at once. |
| credit_requests() -> dict | This account's pay-by-invoice requests. |
| model_upload_limits() -> dict |  |
| artifact_download_url(artifact_id: Optional[int]=None, *, job_id: Optional[int]=None) -> dict | A short-lived link to a model's weights. |
| cancel_preview(job_id: int) -> dict | What a cancel would cost / refund, before cancelling. |
| results_preview(job_id: int, *, kind: str='', out_path: Optional[str]=None) -> dict | Read a prediction's preview through the server (handles JSON and binary ZIP/CSV/media cleanly). |
| medical_import_job(n: int) -> dict | A medical import as it appears in Activity (jobs/medical-<n>/). |
| predict_run(run_id: int) -> dict |  |
| resumable_imports() -> dict | Picture imports that stopped and can be continued. |
| storage_status(**target) -> dict |  |
| upload_status(upload_id: str) -> dict |  |
| abort_upload(upload_id: str) -> dict |  |
| import_dataset_multipart(path, project_id) |  |
| import_images_multipart(path, dataset_id) |  |
| enable_storage() -> dict |  |
| continue_import(job_id: int) -> dict |  |
| import_images_zip(dataset_id: int, path: str, idempotency_key: Optional[str]=None, chunk_mb: int=0, parallel: int=1, on_progress=None) -> dict | A zip of pictures straight into one dataset, sent in resumable parts. |
| cancel_model_try(request_id: int) -> dict |  |
| medical_import_presign(project_id: int, *, kind: str, filename: str, size_bytes: int, content_type: str='application/octet-stream') -> dict | A presigned PUT for a large medical file: {url, key, headers}; upload the bytes there, then medical_import(..., input_key=key). |
| predict(image_path: str, project_id: int, artifact_id: int, confidence: float=0.25, poll_seconds: int=2, timeout_seconds: int=300, idempotency_key: Optional[str]=None) -> dict | Run one of your trained models over ONE image from your disk. |
| export_dataset(project_id: int, fmt: str='yolo', include_images: bool=True, boxes_as_polygons: bool=False, dataset_version_id: Optional[int]=None, idempotency_key: Optional[str]=None, include_rejected: bool=False) -> Job | Queue a dataset export on the server. Free — nothing is charged. |
| export_download_url(job_id: int) -> dict | A fresh, short-lived link to a finished export: {url, file_name}. |
| download_export(job_id: int, save_to: str, on_progress: Optional[Callable[[int, int], None]]=None) -> str | Save a finished export, straight from storage. |
| jobs(status: str='', kind: str='', project_id: int=0, limit: int=50) -> List[Job] | Your jobs. status can be "active" or a specific status. |
| job(job_id) -> Job |  |
| delete_image(image_id: int, *, confirm_heldout: bool=False) -> None | Delete one picture (and its labels). A val/test picture needs confirm_heldout=True — the held-out guard refuses otherwise, so a score stays comparable. |
| delete_images(image_ids: List[int], *, dataset_id: int=0, project_id: int=0) -> dict | Move many pictures to the project owner's trash at once (restorable from the archive; the activity log records one row with the count). Deleting for good happens in the trash (the owner). |
| move_images(image_ids: List[int], dataset_id: int, *, confirm: bool=False) -> dict | Move pictures to another dataset of the same project. Crossing a held-out split needs confirm=True. |
| clear_dataset(dataset_id: int) -> dict | Remove every picture from a dataset (the dataset stays). |
| labels(image_id: int) -> List[dict] | The labels of one picture: boxes (x_center, y_center, width, height, all 0–1) and polygons (`extra.polygons`). |
| add_labels(image_id: int, labels: List[dict]) -> dict | Several labels for one picture in one call. Each item: {label: class_id, x_center, y_center, width, height} in 0–1 coordinates, plus `extra: {"polygons": [[[x, y], …], …]}` for a mask outline. |
| add_polygon(image_id: int, class_id: int, points: List[List[float]]) -> dict | One outline (a polygon of [x, y] points in 0–1 coordinates) as a segmentation label. The box fields are the polygon's bounds, the way the Seg studio writes them. |
| update_label(label_id: int, **fields) -> dict | Change a label's class (`label=`) or geometry (`x_center=`, `y_center=`, `width=`, `height=`, `extra=`). |
| delete_label(label_id: int) -> None |  |
| relabel(*, to_class: int, from_class: int=0, dataset_id: int=0, image_ids: Optional[List[int]]=None, label_ids: Optional[List[int]]=None) -> dict | Change the class of many labels at once: every label of `from_class` in a dataset, or the labels of given pictures, or given label ids → `to_class`. |
| delete_classes(class_ids: List[int], project_id: Optional[int]=None) -> dict | Delete several classes at once (their labels go with them). |
| set_active_model(project_id: int, artifact_id: Optional[int]) -> dict | Make a trained model the project default for Auto-Label, Auto-Seg, and /detect/ (None clears it). |
| set_default_model(project_id: int, artifact_id: Optional[int]) -> dict | Make a trained model the project default for Auto-Label, Auto-Seg, and /detect/ (None clears it). |
| upload_model(path: str, *, project_id: int=0) -> dict | Upload your own permissive .safetensors weights as a model of a project (billed against storage). |
| restore_image(image_id: int) -> dict |  |
| restore_images(image_ids: List[int]) -> dict |  |
| restore_projects(project_ids: List[int]) -> dict |  |
| archived_images(project_id: int=0) -> List[dict] |  |
| discard_image_import(job_id: int) -> dict | Throw away the kept archive of a stopped zip import. |
| reject_image(image_id: int, kind: str='label') -> dict | Throw away every pending suggestion on ONE picture. |
| update_suggestion(suggestion_id: int, kind: str='label', **fields) -> dict | Edit a pending suggestion before approving it (geometry or class), as the review page does. |
| image(image_id: int) -> dict | One picture's row: dataset, project, file name, size, labels count. |
| studio_url(image_id: int, studio: str='label', app_base: str='') -> str | The exact studio page for one picture — the only thing that needs a browser. `studio` is "label" (boxes) or "seg" (masks); `app_base` is the web app's origin (default: canonical SPA origin). |
| wait_for_seg_request(request_id: int, *, timeout: float=45.0, poll_initial: float=0.35, poll_max: float=1.5) -> Dict[str, Any] | Poll GET /interactive-seg-requests/<id>/ with exponential backoff until terminal or timeout. |
| seg_preview(image_id: int, *, points: Optional[List[Dict[str, Any]]]=None, box: Any=None, project_id: Optional[int]=None, dataset_id: Optional[int]=None, model_key: str='sam2.1_hiera_small', prompt_type: Optional[str]=None, wait: bool=True, timeout: float=45.0, idempotency_key: str='') -> Dict[str, Any] | Create a SAM 2.1 Smart Select draft preview (Scope.RUN; never writes Label rows). |
| seg_status(request_id: int, *, project_id: Optional[int]=None, dataset_id: Optional[int]=None, image_id: Optional[int]=None, wait: bool=False, timeout: float=45.0) -> Dict[str, Any] | Fetch status, polygons, bbox, cleanup diagnostics, and provenance of a Smart Select request (Scope.READ). |
| seg_refine(request_id: int, *, points: Optional[List[Dict[str, Any]]]=None, box: Any=None, replace_points: bool=False, project_id: Optional[int]=None, dataset_id: Optional[int]=None, image_id: Optional[int]=None, wait: bool=True, timeout: float=45.0, idempotency_key: str='') -> Dict[str, Any] | Refine an existing Smart Select draft with additional positive/negative points or a new box (Scope.RUN). |
| seg_assign(request_id: int, *, class_id: Optional[int]=None, class_name: str='', project_id: Optional[int]=None, dataset_id: Optional[int]=None, image_id: Optional[int]=None, create_class: bool=False, expected_labels_version: Optional[int]=None, idempotency_key: str='') -> Dict[str, Any] | Explicitly commit a succeeded Smart Select draft to ground-truth Label rows (Scope.WRITE). |
| seg_discard(request_id: int, *, project_id: Optional[int]=None, dataset_id: Optional[int]=None, image_id: Optional[int]=None) -> Dict[str, Any] | Cancel an active request or discard an uncommitted Smart Select draft (Scope.WRITE). |
| health(timeout: float=3.0) -> dict |  |
| import_status(import_id) -> dict |  |
| wait_for_import(import_id, *, poll_seconds: int=2, timeout_seconds: int=6 * 3600, on_progress: Optional[Callable[[dict], None]]=None) -> dict | Poll an import until it is finished. Returns the last status dict. |
| cancel_job(job_id) -> Job | Ask a job (or medical-<n> import) to stop. Held credits come back when it actually stops; GPU time already used is still charged. |
| wait_for(job_id: int, poll_seconds: int=10, timeout_seconds: int=6 * 3600, on_progress: Optional[Callable[[Job], None]]=None, max_transient_errors: int=4) -> Job | Block until a job stops, then return it. |
| download_job(job_id: int, save_to: str) -> str | Save a finished job's output file (trained weights, an export zip). |
| review_queue(project_id: int, kind: str='label') -> ReviewQueue | Suggestions waiting for a human. kind is "label" or "segment". |
| queue_counts(project_id: int) -> Dict[str, int] | How many suggestions are pending in EACH queue. |
| approve_image(image_id: int, kind: str='label', mode: str='merge', reviewed_one_by_one: bool=True) -> dict | Approve EVERY pending suggestion on one image, writing real labels. |
| approve_images(image_ids: List[int], kind: str='label', mode: str='merge') -> dict | Approve many images in ONE request. Always counts as a bulk review. |
| approve(suggestion_id: int, kind: str='label') -> None | Deprecated: approval cannot be done one suggestion at a time. |
| reject(suggestion_id: int, kind: str='label') -> None | Throw one suggestion away. This one really is per suggestion. |
| reject_images(image_ids: List[int], kind: str='label') -> dict | Throw away every pending suggestion on these images, in one call. |
| heldout_splits(project_id: int) -> Dict[int, str] | {dataset_id: "train"\|"val"\|"test"} for one project. |
| approve_above(project_id: int, confidence: float, kind: str='label', mode: str='merge', include_heldout: bool=False) -> dict | Take the confident work; leave the rest for a person. |
| detect_dataset(path: str) -> 'Layout' | Work out what is in a folder, without asking the user. |
| import_dataset(project_id: int, folder: str, split: str='', layout: Optional['Layout']=None, on_progress=None, chunk_mb: int=0, parallel: int=1) -> List[Job] | Send a folder to the server's importer: images AND annotations. |
| upload_folder(folder: str, project: str, dataset: str='train', split: str='', on_progress=None) -> UploadResult | Upload a folder of images. Finds or creates the project. Needs `write`. |
| import_label_rows(rows: List[dict], project_id: int, *, dataset_id: int=0) -> dict | Bulk-import JSON label rows (boxes and/or polygons) strictly scoped to `project_id` (and optional `dataset_id`). |
| import_labels(path, project_id: int, images_folder: str='', class_names: Optional[List[str]]=None, allow_duplicates: bool=False, on_progress=None, dataset_id: int=0) | Import labels from YOLO .txt files, a CSV, a JSON file, or a list of JSON label rows. Needs a `write` key. |
| import_labels_csv(csv_path: str, project_id: int, images_folder: str='', allow_duplicates: bool=False, on_progress=None) -> ImportResult | Import boxes from a CSV. Needs a `write` key. |
| train_and_wait(project_id: int, epochs: int=50, variant: str='n', task: str='detect', imgsz: int=640, save_weights_to: str='', max_credits: int=0, on_progress=None, **extra) -> Job | Quote, start, wait, and optionally save the weights. SPENDS CREDITS. |
| backup_project(project_id: int, folder: str, with_images: bool=True, on_progress=None) -> BackupResult | Download a whole project in YOLO layout. Needs only a `read` key. |

## Errors

Every failure is a TrainoxError with `message` (one sentence), `hint` (what to do), `code` (a stable tag, the same the server sends), `status` (HTTP, 0 when the server was never reached) and `detail` (the raw body). The codes are in the error catalog.

| Code.<NAME> | value |
|---|---|
| NO_KEY | no_key |
| BAD_KEY | bad_key |
| NEEDS_BIGGER_SCOPE | needs_bigger_scope |
| NOT_FOR_KEYS | not_available_to_keys |
| NOT_FOUND | not_found |
| NOT_READY | project_not_ready |
| NO_OUTLINES | no_outlines |
| NOTHING_TO_DO | nothing_to_do |
| NO_CREDITS | insufficient_credits |
| KEY_CEILING | api_key_limit_reached |
| ALREADY_RUNNING | already_running |
| ALREADY_PREDICTED | already_predicted |
| PROJECT_BUSY | project_busy |
| MODEL_UNAVAILABLE | trained_model_unavailable |
| MODEL_EXPIRED | artifact_expired |
| NO_MODEL_YET | no_model_yet |
| NO_CLASS_NAMES | no_class_names |
| TASK_MISMATCH | task_mismatch |
| AMBIGUOUS | ambiguous_name |
| NOT_JSON | not_json |
| STORAGE_FULL | storage_quota_exceeded |
| IMAGE_LIMIT | image_limit_reached |
| BAD_REQUEST | bad_request |
| BAD_LR0 | bad_lr0 |
| NOT_AVAILABLE_YET | not_available_yet |
| RATE_LIMITED | rate_limited |
| SERVER_ERROR | server_error |
| UNREACHABLE | unreachable |
| JOB_FAILED | job_failed |
| TIMED_OUT | timed_out |
| LOCAL | local_problem |
| DEID_ATTESTATION_REQUIRED | deid_attestation_required |
| CONSENT_REQUIRED | consent_required |
| DICOM_REQUIRES_MEDICAL | dicom_requires_medical_project |
| MEDICAL_VAL_SERIES_MISSING | medical_val_series_missing |
| DEPENDENCY_MISSING | dependency_missing |
| WSI_NOT_ENABLED | wsi_not_enabled |
| NOT_ACTIVE | not_active |
| INPUT_NOT_READY | input_not_ready |
| INPUT_EXPIRED | input_expired |
| NOTHING_TO_PREDICT | nothing_to_predict |
| SOURCE_REQUIRED | source_required |
| NOT_FINISHED | not_finished |
| VIDEO_NOT_YET | video_not_supported_yet |

## Result types

### MedicalImport

One medical import (v96): queued → running → done | partial | failed | cancelled, then released.

| field | type |
|---|---|
| id | int |
| project_id | int |
| kind | str |
| status | str |
| released | bool |
| progress | Dict[str, Any] |
| staged_count | int |
| flagged_count | int |
| series | List[Dict[str, Any]] |
| report_summary | Dict[str, Any] |
| error_code | Optional[str] |
| error_message | Optional[str] |
| next_actions | List[Dict[str, str]] |
| credits | Dict[str, int] |
| estimate | Dict[str, Any] |
| raw | Dict[str, Any] |

### Account

| field | type |
|---|---|
| email | str |
| username | str |
| key_name | str |
| key_masked | str |
| scope | str |
| can_read | bool |
| can_write | bool |
| can_run | bool |
| credits_available | int |
| credits_held | int |
| images_used | int |
| image_limit | int |
| storage_gb | float |
| key_limit | int |
| key_spent | int |
| expires_at | str |

### UploadResult

| field | type |
|---|---|
| project_id | int |
| dataset_id | int |
| uploaded | int |
| skipped | int |
| too_big | int |
| failed | int |
| total_in_project | int |
| stopped_early | str |

### ImportResult

| field | type |
|---|---|
| added | int |
| duplicates | int |
| no_such_image | int |
| bad_numbers | int |
| refused | int |
| classes_created | List[str] |
| boxes | int |
| polygons | int |
| source | str |
| class_names_from | str |
| files_read | int |
| empty_files | int |
| unreadable_files | int |

### BackupResult

| field | type |
|---|---|
| folder | str |
| images | int |
| boxes | int |
| classes | List[str] |
| downloaded | int |
| already_had | int |
| failed | int |

### Estimate

| field | type |
|---|---|
| project_id | int |
| project_name | str |
| ready | bool |
| reasons | List[str] |
| credits | int |
| gpu_minutes | float |
| images_total | int |
| images_labeled | int |
| classes | int |
| can_afford | bool |
| credits_available | int |
| active_job_id | int |
| billed_to | str |
| allowance | Optional[Dict[str, Any]] |
| raw | Dict[str, Any] |

### PredictInput

An image, a zip of images, or a video you uploaded for a prediction run.

| field | type |
|---|---|
| id | int |
| kind | str |
| status | str |
| filename | str |
| size_bytes | int |
| image_count | int |
| error | str |
| expires_at | str |
| raw | Dict[str, Any] |

### PredictEstimate

| field | type |
|---|---|
| project_id | int |
| ready | bool |
| reasons | List[str] |
| images | int |
| credits | int |
| gpu_seconds | int |
| can_afford | bool |
| credits_available | int |
| model_name | str |
| model_task | str |
| source | str |
| active_job_id | int |
| previous_run | Dict[str, Any] |
| raw | Dict[str, Any] |

### PredictOutput

| field | type |
|---|---|
| kind | str |
| filename | str |
| size_bytes | int |
| url | str |
| status | str |
| expires_at | str |

### PredictResults

| field | type |
|---|---|
| job_id | int |
| status | str |
| images | int |
| detections | int |
| per_class | Dict[str, int] |
| outputs | List[PredictOutput] |
| gpu_seconds | float |
| expired | bool |
| next_action | str |
| research_use_only | bool |
| video | Dict[str, Any] |
| raw | Dict[str, Any] |

### Layout

What a folder turned out to contain. The answer to "do I have labels?"
so nobody has to ask the user.

| field | type |
|---|---|
| root | str |
| images | int |
| labeled | int |
| annotations | str |
| splits | Dict[str, int] |
| class_names_file | str |
| total_bytes | int |

### Spend

One line of "where did the credits go", from /billing/statement/.

| field | type |
|---|---|
| key | str |
| label | str |
| credits | int |
| runs | int |
| share | float |

### Usage

The answer to "what am I spending, and on what".

| field | type |
|---|---|
| available_credits | int |
| held_credits | int |
| lifetime_spent | int |
| lifetime_purchased | int |
| lifetime_granted | int |
| window_days | int |
| spent | int |
| added | int |
| returned | int |
| reserved | int |
| breakdown | List['Spend'] |
| images_used | int |
| image_limit | int |
| storage_bytes_used | int |
| storage_bytes_limit | int |
| storage_per_month_credits | float |
| next_charge_credits | int |
| next_charge_in_days | int |
| estimate_accuracy | float |

### Job

| field | type |
|---|---|
| id | int |
| kind | str |
| title | str |
| status | str |
| progress | int |
| message | str |
| error | str |
| project_id | Optional[int] |
| can_download | bool |
| created_at | str |
| finished_at | str |
| raw | Dict[str, Any] |
| summary | Dict[str, Any] |

### Suggestion

| field | type |
|---|---|
| id | int |
| confidence | float |
| image_id | int |
| dataset_id | int |
| raw | Dict[str, Any] |

### ReviewQueue

| field | type |
|---|---|
| project_id | int |
| total | int |
| suggestions | List[Suggestion] |
