"""
Trainox — Python client library.

    pip install requests

    from trainox import Trainox

    tx = Trainox(api_key="tx_live_...", base_url="https://trainox.ai/api/v1")
    print(tx.whoami().email)

ONE FILE. Drop it next to your program and import it. Every method below is a
whole task, not an HTTP call: `tx.upload_folder(...)` finds or creates the
project, creates the dataset, skips what it already sent, obeys the server's
size and quota limits and hands you a summary. You never see a URL.

WHAT YOU GET BACK
=================
Results are small objects with named fields, not raw dicts, so your editor can
autocomplete them and a typo is an AttributeError instead of a silent None:

    r = tx.upload_folder("./photos", "My project")
    r.uploaded, r.skipped, r.failed, r.project_id, r.dataset_id

WHAT HAPPENS WHEN SOMETHING GOES WRONG
======================================
Every failure raises `TrainoxError`, and every one of them carries a sentence
you can show a user, plus a hint for what to do about it:

    try:
        tx.train(project_id=42)
    except TrainoxError as e:
        print(e.message)      # "Not enough credits to start this training."
        print(e.hint)         # "You need 20 credits and have 0. Top up..."
        print(e.code)         # "insufficient_credits"

Nothing raises a bare `requests` exception, a KeyError, or an HTTP status
number at you. The messages were written by triggering each failure against a
real server and reading what it actually said — not from guesswork.

LARGE DATASETS (1.3.0)
======================
`import_dataset()` and `import_images_zip()` send the archive in parts
(64 MiB unless the server or `chunk_mb=` says otherwise). Each part is its own
request, so a dataset of 10 GB never needs one 10 GB request, and a proxy with
a 100 MB body limit is no obstacle.

Retry rules, and why they differ:
  * a single-request upload (files=...) is NEVER retried by this library — it
    is not idempotent, and a retry can import the same archive twice;
  * a PART is idempotent — the server stores it at a fixed offset, so sending
    it twice leaves the same bytes. Parts are retried on 429, 5xx and dropped
    connections, honouring Retry-After;
  * if the program is killed, run it again: the server returns the same
    session for the same file and only the missing parts are sent.
"""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import zipfile
from uuid import uuid4
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

try:
    import requests
except ImportError:  # pragma: no cover
    raise SystemExit("This library needs `requests`.  pip install requests")

__version__ = "1.4.7"
__all__ = ["Trainox", "TrainoxError", "Account", "UploadResult",
           "ImportResult", "BackupResult", "Job", "Estimate", "ReviewQueue"]

# Sent on every request. Two reasons it is not left as the default:
#
#   1. `python-requests/2.31.0` is what a scraper looks like, and bot filters
#      (Cloudflare's among them) challenge it — with an HTML page, which is
#      not what a program asking for JSON can do anything with.
#   2. When something has to be allowed through a filter or found in a log,
#      there has to be a name to allow and to search for.
USER_AGENT = f"trainox-python/{__version__} (+https://trainox.ai)"


# Characters Windows refuses in a filename, plus the separators. The server
# builds download names from a project name, and a project called "dog/cat" or
# "v2: final" would otherwise produce a path that cannot be created on Windows
# and a path that means a subfolder on Linux — two different bugs from one
# name. Applied on every platform so the same run writes the same filename
# everywhere.
_BAD_IN_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _safe_filename(name: str, fallback: str = "model.safetensors") -> str:
    """Make one path segment that every desktop operating system accepts."""
    cleaned = _BAD_IN_FILENAME.sub("_", str(name or "")).strip(" .")
    # CON, PRN, AUX, NUL, COM1-9, LPT1-9 are reserved on Windows even with an
    # extension: a file called "aux.safetensors" cannot be created there at all.
    stem = cleaned.split(".")[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(COM|LPT)[1-9]", stem):
        cleaned = "_" + cleaned
    return cleaned[:150] or fallback


_DOWNLOAD_CTX = threading.local()


def _filename_from_content_disposition(header: str) -> str:
    """Extract a safe basename from an HTTP Content-Disposition header.

    Supports RFC 5987 (`filename*=UTF-8''...`) and quoted/unquoted `filename=...`.
    Returns "" when the header carries no usable filename.
    """
    raw = str(header or "").strip()
    if not raw:
        return ""
    m_ext = re.search(r"filename\*\s*=\s*(?:[^']*)'[^']*'([^;\r\n]+)", raw, re.I)
    if m_ext:
        candidate = unquote(m_ext.group(1).strip().strip('"'))
    else:
        m_q = re.search(r'filename\s*=\s*"([^"\r\n]+)"', raw, re.I)
        if m_q:
            candidate = m_q.group(1).strip()
        else:
            m_u = re.search(r"filename\s*=\s*([^;\r\n]+)", raw, re.I)
            candidate = m_u.group(1).strip().strip('"') if m_u else ""
    if not candidate:
        return ""
    # Strip any path prefix (POSIX or Windows) before sanitizing the basename.
    base = re.split(r"[/\\]", candidate)[-1]
    return _safe_filename(base, fallback="")


def _filename_from_url(url: str) -> str:
    """Infer a safe weights filename from a presigned URL's query or path."""
    if not url:
        return ""
    parts = urlsplit(str(url))
    qs = parse_qs(parts.query)
    for key in ("response-content-disposition", "content-disposition"):
        vals = qs.get(key)
        if vals:
            name = _filename_from_content_disposition(vals[0])
            if name:
                return name
    base = unquote(parts.path.rstrip("/").split("/")[-1]) if parts.path else ""
    if base and os.path.splitext(base)[1].lower() in _FILE_SUFFIXES:
        return _safe_filename(base, fallback="")
    return ""


def _is_explicit_file_target(save_to, *, exists=os.path.isdir, path=os.path) -> bool:
    """True iff `save_to` explicitly names a target file path rather than a folder."""
    raw = path.expanduser(str(save_to or "").strip().strip('"'))
    if not raw:
        return False
    ends_with_separator = raw.endswith(("/", "\\")) or (
        path.sep and raw.endswith(path.sep))
    is_file = (path.splitext(raw)[1].lower() in _FILE_SUFFIXES
               and not ends_with_separator)
    if is_file and exists(raw):
        return False
    return is_file


# Extensions that mean "this is the file to write", not "this is the folder to
# write into". Anything else on the end of --out is read as a folder name.
_FILE_SUFFIXES = (".safetensors", ".pt", ".onnx", ".zip", ".bin", ".pth", ".engine")

_TRY_AGAIN = ("The download link is short-lived, so this is usually just a "
              "slow or interrupted connection. Run the same command again — "
              "nothing was charged and nothing was left half-written.")


def _megabytes(n: int) -> str:
    return f"{(n or 0) / (1024 * 1024):.1f} MB"


def _stopped_early(counter: Dict[str, int]) -> str:
    """Report progress only when there is progress worth reporting.

    Bytes are counted per delivered chunk, so a transfer that dies inside the
    first chunk has counted none — and "got 0.0 MB" would be a lie about a
    connection that did carry data.
    """
    expected = _megabytes(counter["total"]) if counter["total"] else "the file"
    if counter["got"]:
        return (f"The download stopped before the end: got "
                f"{_megabytes(counter['got'])} of {expected}.")
    return f"The download stopped before the end (expected {expected})."


def _split_destination(save_to, server_name, *, exists=os.path.isdir,
                       path=os.path):
    """Decide whether --out named a FOLDER or a FILE. Returns (folder, name).

    Pure: it creates nothing and touches no disk except through `exists`. That
    is what lets the Windows rules be tested from Linux by passing ntpath —
    and Windows is where the interesting cases are:

        D:\\models          -> folder D:\\models,  server's filename
        D:\\models\\        -> the same
        D:\\models\\dog.pt  -> that exact file
        D:\\my.models       -> a FOLDER, because .models is not a weights
                               extension. A dot in a folder name is common
                               and must not turn the folder into a file.

    An existing directory always wins over the extension rule, so a real
    folder that happens to be called "backup.zip" is still a folder.
    """
    raw = path.expanduser(str(save_to or "").strip().strip('"'))
    if not raw:
        raw = "."

    ends_with_separator = raw.endswith(("/", "\\")) or (
        path.sep and raw.endswith(path.sep))

    is_file = (path.splitext(raw)[1].lower() in _FILE_SUFFIXES
               and not ends_with_separator)
    if is_file and exists(raw):
        is_file = False

    if is_file:
        return (path.dirname(raw) or ".", _safe_filename(path.basename(raw)))

    # Trailing separators are noise ("D:\models\" is "D:\models") EXCEPT when
    # stripping them changes what the path means: "/" would become "" and
    # "D:\" would become "D:", which on Windows is the current directory of
    # drive D rather than its root.
    folder = raw.rstrip("/\\")
    if not folder or folder.endswith(":"):
        folder = raw
    return (folder, _safe_filename(server_name))


# ===========================================================================
#  Errors
# ===========================================================================


#: V101 F12 — refusals about a person's role in a shared project; passed through with the server's code and text
TEAM_CODES = frozenset({
    "role_forbidden", "member_spend_cap", "terms_required", "invite_not_found", "too_many_invites", "member_limit",
    "bad_role", "own_role", "owner_untouchable", "use_leave", "owner_cannot_leave", "transfer_to_admin",
    "member_not_found", "already_owner", "bad_sharing", "owner_only", "bad_user",
    # V101.1 G2
    "spending_not_allowed", "credit_cap_reached", "admin_grant_owner_only", "confirmation_required",
    "use_member_spending", "bad_cap", "bad_spending", "bad_member_change", "bad_group", "event_not_found",
})


class _MultipartZip:
    """A length-known multipart body requests can stream without buffering the archive."""
    def __init__(self, path):
        self.path = path
        self.boundary = uuid4().hex
        name = re.sub(r"[^a-zA-Z0-9._-]", "_", os.path.basename(path))
        self.prefix = (f'--{self.boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                       'Content-Type: application/zip\r\n\r\n').encode("ascii")
        self.suffix = f"\r\n--{self.boundary}--\r\n".encode("ascii")

    def __len__(self):
        return len(self.prefix) + os.path.getsize(self.path) + len(self.suffix)

    def __iter__(self):
        yield self.prefix
        with open(self.path, "rb") as source:
            yield from iter(lambda: source.read(1024 * 1024), b"")
        yield self.suffix


class TrainoxError(Exception):
    """Something did not work, explained in words you can show a user.

    Fields
    ------
    message : str   one sentence saying what happened
    hint    : str   what to do about it ("" when there is nothing useful to say)
    code    : str   a stable machine-readable tag, e.g. "insufficient_credits"
    status  : int   the HTTP status, 0 if the server was never reached
    detail  : dict  the raw server body, for when you need more
    """

    def __init__(self, message: str, *, hint: str = "", code: str = "",
                 status: int = 0, detail: Any = None):
        self.message, self.hint = message, hint
        self.code, self.status, self.detail = code, status, detail
        super().__init__(f"{message}{('  ' + hint) if hint else ''}")


# Codes you can branch on. Every one was observed coming out of a real server.
class Code:
    NO_KEY = "no_key"                       # nothing was sent
    BAD_KEY = "bad_key"                     # wrong, revoked, expired, over limit
    NEEDS_BIGGER_SCOPE = "needs_bigger_scope"
    NOT_FOR_KEYS = "not_available_to_keys"  # browser-session-only endpoint
    NOT_FOUND = "not_found"
    NOT_READY = "project_not_ready"
    NO_OUTLINES = "no_outlines"
    NOTHING_TO_DO = "nothing_to_do"
    NO_CREDITS = "insufficient_credits"
    KEY_CEILING = "api_key_limit_reached"
    ALREADY_RUNNING = "already_running"
    ALREADY_PREDICTED = "already_predicted"  # v94 W5 — same content, model and knobs; results still there
    PROJECT_BUSY = "project_busy"           # cannot archive: work still running
    MODEL_UNAVAILABLE = "trained_model_unavailable"
    MODEL_EXPIRED = "artifact_expired"      # the row is there, the file is not
    NO_MODEL_YET = "no_model_yet"           # nothing trained in this project
    NO_CLASS_NAMES = "no_class_names"       # v90 — nothing could name a class
    TASK_MISMATCH = "task_mismatch"         # V131B-polish — task/studio incompatible with project task or modality
    AMBIGUOUS = "ambiguous_name"            # the name matched more than one
    NOT_JSON = "not_json"                   # a web page arrived instead of data
    STORAGE_FULL = "storage_quota_exceeded"
    IMAGE_LIMIT = "image_limit_reached"
    BAD_REQUEST = "bad_request"
    BAD_LR0 = "bad_lr0"
    NOT_AVAILABLE_YET = "not_available_yet"
    RATE_LIMITED = "rate_limited"
    SERVER_ERROR = "server_error"
    UNREACHABLE = "unreachable"
    JOB_FAILED = "job_failed"
    TIMED_OUT = "timed_out"
    LOCAL = "local_problem"
    # v96 — medical
    DEID_ATTESTATION_REQUIRED = "deid_attestation_required"   # say confirm_deidentified=True, per import
    CONSENT_REQUIRED = "consent_required"
    DICOM_REQUIRES_MEDICAL = "dicom_requires_medical_project"  # set the project's modality first
    MEDICAL_VAL_SERIES_MISSING = "medical_val_series_missing"  # V131C (I-7) — no usable validation series
    DEPENDENCY_MISSING = "dependency_missing"               # the server lacks a library for this kind
    WSI_NOT_ENABLED = "wsi_not_enabled"
    NOT_ACTIVE = "not_active"                               # cancel on a finished import
    # v94 — Deploy & Predict
    INPUT_NOT_READY = "input_not_ready"     # an upload that is pending or was rejected
    INPUT_EXPIRED = "input_expired"
    NOTHING_TO_PREDICT = "nothing_to_predict"
    SOURCE_REQUIRED = "source_required"
    NOT_FINISHED = "not_finished"           # results asked for before the job ended
    VIDEO_NOT_YET = "video_not_supported_yet"


# ===========================================================================
#  Result objects
# ===========================================================================

@dataclass
class MedicalImport:
    """One medical import (v96): queued → running → done | partial | failed | cancelled, then released."""
    id: int
    project_id: int
    kind: str
    status: str
    released: bool
    progress: Dict[str, Any]
    staged_count: int
    flagged_count: int
    series: List[Dict[str, Any]]
    report_summary: Dict[str, Any]
    error_code: Optional[str]
    error_message: Optional[str]
    next_actions: List[Dict[str, str]]
    credits: Dict[str, int] = field(default_factory=dict)
    estimate: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def finished(self) -> bool:
        return self.status in ("done", "partial", "failed", "cancelled")

    @property
    def has_pictures(self) -> bool:
        return self.status in ("done", "partial")

    @property
    def percent(self) -> int:
        try:
            return int(self.progress.get("percent") or 0)
        except (TypeError, ValueError):
            return 0

    @property
    def exit_code(self) -> int:
        """0 done · 2 partial · 3 failed · 4 cancelled (the CLI's contract)."""
        return {"done": 0, "partial": 2, "failed": 3, "cancelled": 4}.get(self.status, 3)


@dataclass
class Account:
    email: str
    username: str
    key_name: str
    key_masked: str
    scope: str                      # "read" | "write" | "run"
    can_read: bool
    can_write: bool
    can_run: bool
    credits_available: int
    credits_held: int
    images_used: int
    image_limit: int
    storage_gb: float
    key_limit: int = 0              # 0 = no ceiling on this key
    key_spent: int = 0
    expires_at: str = ""


@dataclass
class UploadResult:
    project_id: int
    dataset_id: int
    uploaded: int
    skipped: int                    # already sent on an earlier run
    too_big: int
    failed: int
    total_in_project: int
    stopped_early: str = ""         # why, if a quota stopped it


@dataclass
class ImportResult:
    added: int
    duplicates: int                 # identical label already on that image
    no_such_image: int
    bad_numbers: int
    refused: int
    classes_created: List[str] = field(default_factory=list)
    # --- what was actually imported ---
    boxes: int = 0                  # plain bounding boxes
    polygons: int = 0               # labels carrying an outline
    source: str = ""                # "yolo" | "csv"
    class_names_from: str = ""      # where the class names came from
    files_read: int = 0
    # --- what could NOT be brought across, said out loud ---
    empty_files: int = 0            # "annotated, nothing in it" — see the note
                                    # on import_labels(); this API has no way
                                    # to record a negative sample
    unreadable_files: int = 0


@dataclass
class BackupResult:
    folder: str
    images: int
    boxes: int
    classes: List[str]
    downloaded: int
    already_had: int
    failed: int


@dataclass
class Estimate:
    project_id: int
    project_name: str
    ready: bool
    reasons: List[str]
    credits: int
    gpu_minutes: float
    images_total: int
    images_labeled: int
    classes: int
    can_afford: bool
    credits_available: int
    active_job_id: int = 0
    #: V101.2 — who pays ("you" | "the project owner") and, for a MEMBER of someone's project, the allowance block
    #: {this_job_estimate, remaining_before, remaining_after, within_allowance, reason, text, …}; None for the owner.
    billed_to: str = "you"
    allowance: Optional[Dict[str, Any]] = None
    raw: Dict[str, Any] = field(default_factory=dict)


# ---- v94 — Deploy & Predict -------------------------------------------------
@dataclass
class PredictInput:
    """An image, a zip of images, or a video you uploaded for a prediction run."""
    id: int
    kind: str                       # image | zip | video
    status: str                     # pending | ready | failed | expired
    filename: str
    size_bytes: int
    image_count: int
    error: str = ""
    expires_at: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def ready(self) -> bool:
        return self.status == "ready"


@dataclass
class PredictEstimate:
    project_id: int
    ready: bool
    reasons: List[str]
    images: int
    credits: int                    # what will be HELD; the charge is real GPU seconds
    gpu_seconds: int
    can_afford: bool
    credits_available: int
    model_name: str = ""
    model_task: str = ""
    source: str = ""
    active_job_id: int = 0
    # v94 W5 — the same content, model and settings already ran and its files
    # are still there: {job_id, finished_at, counters, files_expire_at, ...}.
    previous_run: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PredictOutput:
    kind: str                       # results_json | annotated_zip | summary_csv | ...
    filename: str
    size_bytes: int
    url: str                        # a fresh presigned link, or "" once expired
    status: str
    expires_at: str = ""


@dataclass
class PredictResults:
    job_id: int
    status: str
    images: int                     # pictures — or, for a video, frames visited
    detections: int
    per_class: Dict[str, int]
    outputs: List[PredictOutput]
    gpu_seconds: float = 0.0
    expired: bool = False
    next_action: str = ""
    research_use_only: bool = False
    video: Dict[str, Any] = field(default_factory=dict)   # {fps, frame_count, duration_seconds, ...} for a video run
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_video(self) -> bool:
        return bool(self.video)

    def output(self, kind: str) -> Optional[PredictOutput]:
        for o in self.outputs:
            if o.kind == kind:
                return o
        return None


#: Bytes read from one label file when deciding boxes-vs-polygons. The first
#: rows of a YOLO .txt are the same shape as the last ones, and reading whole
#: files would turn a look at the folder into a pass over the dataset.
_LABEL_PEEK = 64 * 1024


def _size_of(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _env_int(name: str, default: int, low: int, high: int) -> int:
    """A tunable read from the environment, clamped, never raising.

    Read at CALL time, not at import: the same reason the server does
    it that way on the server. A value set after the module was imported — by
    a test, or by a wrapper script — still counts, and a typo falls back to
    the default instead of killing the command with a ValueError.
    """
    try:
        return max(low, min(high, int(str(os.environ.get(name, default)).strip())))
    except (TypeError, ValueError):
        return default


def _walk_images(root: str, exts) -> List[str]:
    """Every image under root, in a stable order.

    Sorted because an import that is interrupted and re-run should cover the
    same ground in the same sequence — os.walk's order is filesystem-dependent
    and "resume" is much harder to reason about when it is not.
    """
    out: List[str] = []
    for base, _dirs, files in os.walk(root):
        for name in sorted(files):
            if os.path.splitext(name)[1].lower() in exts:
                out.append(os.path.join(base, name))
    return sorted(out)


def _label_index(root: str) -> Dict[str, str]:
    """{stem: path} for every .txt under root.

    Flat, not per-folder, because the four YOLO nestings put the .txt in four
    different places relative to its image and the stem is the only thing they
    all agree on. It is also exactly how the server pairs them, so a file that
    matches here matches there.
    """
    out: Dict[str, str] = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            if not name.lower().endswith(".txt"):
                continue
            if name.lower() in ("classes.txt", "obj.names"):
                continue        # class names, not an annotation
            out.setdefault(os.path.splitext(name)[0], os.path.join(base, name))
    return out


@dataclass
class Layout:
    """What a folder turned out to contain. The answer to "do I have labels?"
    so nobody has to ask the user."""
    root: str
    images: int
    labeled: int
    annotations: str                # none | boxes | polygons | mixed
    splits: Dict[str, int]          # {"train": 800, "val": 200}
    class_names_file: str
    total_bytes: int

    @property
    def has_labels(self) -> bool:
        return self.labeled > 0 and self.annotations != "none"

    @property
    def is_segmentation(self) -> bool:
        return self.annotations in ("polygons", "mixed")

    def describe(self) -> str:
        """One line, for a human about to spend time on an upload."""
        bits = [f"{self.images} images"]
        if self.splits and list(self.splits) != ["train"]:
            bits.append(" · ".join(f"{k} {v}" for k, v in sorted(self.splits.items())))
        if self.has_labels:
            what = {"boxes": "boxes", "polygons": "outlines",
                    "mixed": "boxes and outlines"}[self.annotations]
            bits.append(f"{self.labeled} labelled ({what})")
        elif self.labeled:
            bits.append(f"{self.labeled} .txt files, none readable as YOLO")
        else:
            bits.append("no annotations")
        return " · ".join(bits)


@dataclass
class Spend:
    """One line of "where did the credits go", from /billing/statement/."""
    key: str                    # train | auto_label | auto_segment | storage
    label: str
    credits: int
    runs: int
    share: float                # 0..1 of the window's spend


@dataclass
class Usage:
    """The answer to "what am I spending, and on what".

    Balance and history in one object because they are always read together:
    a balance with no history says nothing about whether it is about to run
    out, and history with no balance cannot tell you whether to top up.
    """
    available_credits: int
    held_credits: int
    lifetime_spent: int
    lifetime_purchased: int
    lifetime_granted: int
    window_days: int
    spent: int
    added: int
    returned: int
    reserved: int
    breakdown: List["Spend"]
    images_used: int
    image_limit: int
    storage_bytes_used: int
    storage_bytes_limit: int
    storage_per_month_credits: float = 0.0
    next_charge_credits: int = 0
    next_charge_in_days: int = 0
    #: How close the pre-run quotes have been to the real cost, 0..1.
    #: Reported because every `train` starts by holding an ESTIMATE, and a
    #: user deciding whether to trust the number deserves to see its record.
    estimate_accuracy: float = 0.0


@dataclass
class Job:
    id: int
    kind: str
    title: str
    status: str                     # queued|running|succeeded|failed|canceled
    progress: int
    message: str
    error: str
    project_id: Optional[int]
    can_download: bool
    created_at: str = ""
    finished_at: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)
    #: v83 — what the SERVER found in an uploaded archive: images, labeled,
    #: annotations, splits. Only import jobs carry it, and only at the moment
    #: they are created; a later GET of the same job will not have it.
    summary: Dict[str, Any] = field(default_factory=dict)

    @property
    def waiting_reason(self) -> Dict[str, Any]:
        """V102.14.11 — why a queued GPU job has not started, or {} when there is nothing to explain.

        `{code, message, hint, next_action, waiting_seconds, machines, machines_online, kinds_offered}` —
        the server's one answer, so a script, the CLI and the screens agree.
        The codes are in the error catalog: `queue_no_worker_online`, `queue_worker_not_polling`,
        `queue_kind_not_enabled`, `queue_worker_not_taking` (a worker is online but says why it takes nothing,
        `worker_reason`: disk_full / no_gpu / draining / other), `queue_pinned_to_own_worker`,
        `queue_waiting_for_credits`, `queue_waiting_its_turn`.
        """
        return ((self.raw or {}).get("queue") or {}).get("why") or {}

    @property
    def liveness(self) -> Dict[str, Optional[float]]:
        """V104.10 — {elapsed_seconds, seconds_since_heartbeat} for a RUNNING job (None otherwise), from the server's
        own timestamps: a running job with an old heartbeat may be stuck, one with a fresh heartbeat is working even
        when its percentage has not moved (a model conversion has no percentage of its own)."""
        from datetime import datetime, timezone

        def age(key: str) -> Optional[float]:
            v = (self.raw or {}).get(key)
            if not v or self.status != "running":
                return None
            try:
                t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            except ValueError:
                return None
            return round((datetime.now(timezone.utc) - t).total_seconds(), 1)

        return {"elapsed_seconds": age("started_at"), "seconds_since_heartbeat": age("heartbeat_at")}

    @property
    def finished(self) -> bool:
        return self.status in ("succeeded", "failed", "canceled")

    @property
    def ok(self) -> bool:
        return self.status == "succeeded"

    @property
    def steps(self) -> List[Dict[str, Any]]:
        """V101.2 — the step list of a CPU job (the sample project): [{index, name, label, status, detail, seconds,
        done, total, started_at, finished_at}], append-only; [] for jobs without steps."""
        st = (self.raw or {}).get("steps")
        return list(st) if isinstance(st, list) else []

    @property
    def current_step(self) -> Optional[Dict[str, Any]]:
        """V101.2 — the step that is running (or the last finished one): {index, total, label, detail, seconds, …}."""
        s = (self.raw or {}).get("step")
        return s if isinstance(s, dict) else None

    @property
    def training_end(self) -> Optional[Dict[str, Any]]:
        """V101 F4 — why a TRAIN run ended: {reason, epochs_requested, epochs_completed, best_epoch, patience, text};
        reason is completed | early_stopped | canceled_by_user | stopped_by_system | failed | unknown. None for other
        kinds and for runs from before V101."""
        te = (self.raw or {}).get("training_end")
        return te if isinstance(te, dict) else None

    @property
    def created_classes(self) -> List[str]:
        """Classes this run ADDED to your project, if any.

        v90 — an auto-label or auto-segment run creates the classes its model
        detects when the project does not have them yet, because a suggestion
        cannot be stored without one. That changes your project's schema, so it
        is reported rather than left to be noticed:

            >>> job = tx.auto_label(7, pipeline="trained:artifact:12")
            >>> tx.wait(job).created_classes
            ['dog', 'cat', 'person']

        Empty on every run that added nothing, which is the normal case.
        """
        try:
            names = (self.raw.get("result") or {}).get("created_classes") or []
        except AttributeError:
            return []
        return [str(n) for n in names if str(n or "").strip()]


@dataclass
class Suggestion:
    id: int
    confidence: float
    # v82 — approval happens per IMAGE, and val/test are refused per DATASET,
    # so a suggestion that does not carry both cannot be acted on without
    # another round trip per row.
    image_id: int = 0
    dataset_id: int = 0
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ReviewQueue:
    project_id: int
    total: int
    suggestions: List[Suggestion]

    def above(self, confidence: float) -> List[Suggestion]:
        return [s for s in self.suggestions if s.confidence >= confidence]


# ===========================================================================
#  The client
# ===========================================================================

class Trainox:
    """Everything you can do with a Trainox API key.

    tx = Trainox(api_key="tx_live_...", base_url="https://trainox.ai/api/v1")

    The key decides what you may call. Scopes are cumulative — a `run` key can
    also write and read:

        read   see projects, images, labels, jobs, balance, price quotes
        write  + create/change data, upload images, cancel jobs
        run    + start training and auto-label (SPENDS CREDITS), and
                 exports, which are free

    Ask a key what it can do with `tx.whoami()`; do not assume.
    """

    def __init__(self, api_key: str, base_url: str = "https://trainox.ai/api/v1",
                 timeout: int = 60, retries: int = 2):
        if not api_key or not str(api_key).strip():
            raise TrainoxError(
                "No API key was given.",
                hint="Create one in Settings -> API keys, then pass it: "
                     "Trainox(api_key='tx_live_...')",
                code=Code.NO_KEY)
        self.api_key = str(api_key).strip()
        self.base_url = str(base_url).rstrip("/")
        self.timeout = timeout
        self.retries = max(0, int(retries))
        self._s = requests.Session()
        self._s.headers["Authorization"] = f"Api-Key {self.api_key}"
        self._s.headers["User-Agent"] = USER_AGENT
        self._s.headers["Accept"] = "application/json"

    # -- the only place an HTTP request is made ----------------------------
    def _request(self, method: str, path: str, *, params=None, json_body=None,
                 files=None, data=None, stream=False, timeout: Optional[int] = None,
                 headers: Optional[Dict[str, str]] = None):
        url = f"{self.base_url}{path}"
        last = None
        attempts = 1 if files is not None or isinstance(data, _MultipartZip) else self.retries + 1
        for attempt in range(attempts):
            try:
                # v94 W5 — `headers` (an Idempotency-Key) are the SAME on every
                # retry below, which is what makes a retried POST safe.
                r = self._s.request(method, url, params=params, json=json_body,
                                    files=files, data=data, stream=stream,
                                    timeout=timeout or self.timeout, headers=headers)
            except requests.RequestException as exc:
                last = exc
                if attempt + 1 < attempts:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise TrainoxError(
                    f"Could not reach the server at {self.base_url}.",
                    hint="Check the address and your connection. If you are on "
                         "a local server, is it running?",
                    code=Code.UNREACHABLE, detail=str(exc))

            # 5xx and 429 are worth one more go; everything else is an answer.
            if r.status_code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                time.sleep(float(r.headers.get("Retry-After") or 2 * (attempt + 1)))
                continue
            break

        if r.status_code >= 400:
            raise self._explain(r, method, path)
        if stream:
            return r
        if not r.content:
            return None
        try:
            return r.json()
        except ValueError:
            raise self._not_json(r)

    # -- a 2xx that is not JSON is not a success ---------------------------
    def _not_json(self, r) -> TrainoxError:
        """The server said OK and then sent something this client cannot read.

        This line used to be `return r.content` — hand the caller the raw
        bytes and carry on. It cost a real user an evening. What actually
        happens with a web page in place of data:

            whoami()   ->  AttributeError: 'bytes' object has no attribute
                           'get', raised 200 lines from the request that
                           caused it, as a traceback
            projects() ->  _list() could make nothing of the bytes and
                           returned [], so "the server sent me a web page"
                           was reported to the user as "you have no projects"

        Neither message contained one true word about what went wrong. So a
        body that is not JSON now stops here, where the facts still exist.
        """
        kind = (r.headers.get("Content-Type") or "").split(";")[0].strip()
        head = r.content[:400].decode("utf-8", "replace").strip()
        is_html = kind.startswith("text/html") or \
            head[:80].lstrip().lower().startswith(("<!doctype", "<html"))

        if is_html:
            return TrainoxError(
                f"The server sent a web page instead of data "
                f"(HTTP {r.status_code}).",
                hint="Three things do this. (1) base_url is wrong — it must "
                     "end with /api/v1 and point at the API, not the site. "
                     "(2) A sign-in page or proxy answered instead of the "
                     "API. (3) A bot filter such as Cloudflare is "
                     "challenging this client; allow the user agent "
                     f"'{USER_AGENT}'. Add --debug to see the page.",
                code=Code.NOT_JSON, status=r.status_code,
                detail={"content_type": kind or "unknown", "body_head": head})

        return TrainoxError(
            f"The server's answer was not readable as data "
            f"(HTTP {r.status_code}, {kind or 'no content type'}).",
            hint="Check that base_url points at a Trainox API. Add --debug "
                 "to see what came back.",
            code=Code.NOT_JSON, status=r.status_code,
            detail={"content_type": kind or "unknown", "body_head": head})

    # -- every failure turned into a sentence ------------------------------
    def _explain(self, r, method: str, path: str) -> TrainoxError:
        """Map a bad response onto a message a person can act on.

        Every branch here corresponds to a response captured from a real
        server, not to a guess about what one might send.
        """
        status = r.status_code
        try:
            body = r.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {"detail": str(body)[:300]}
        if status == 429 and "retry_after" not in body and getattr(r, "headers", None):
            ra = r.headers.get("Retry-After")
            if ra and str(ra).strip().isdigit():
                body["retry_after"] = int(str(ra).strip())

        detail = str(body.get("detail") or "").strip()
        code = str(body.get("code") or "")

        # ---- V101 F12 : people in a project ------------------------------
        # These refusals are about your ROLE, not your key or your balance: the server's own code, sentence and
        # next step are the right answer (a 403 here is not a bad key; a 402 here is not your credits).
        if code in TEAM_CODES:
            return TrainoxError(str(body.get("message") or detail or "Refused."),
                                hint=str(body.get("hint") or body.get("next_action") or ""),
                                code=code, status=status, detail=body)

        # ---- 401 / 403 : the key ----------------------------------------
        if status in (401, 403):
            if "not provided" in detail.lower():
                return TrainoxError(
                    "The server did not receive your API key.",
                    hint="Pass it to Trainox(api_key=...). If you are behind a "
                         "proxy, make sure it forwards the Authorization header.",
                    code=Code.NO_KEY, status=status, detail=body)
            if "Invalid or revoked" in detail:
                return TrainoxError(
                    "This API key is not valid any more.",
                    hint="It was revoked, has expired, or has reached its "
                         "credit ceiling. Create a new one in Settings -> API keys.",
                    code=Code.BAD_KEY, status=status, detail=body)
            if "needs a" in detail and "key" in detail:
                # e.g. "This request needs a 'run' key; this key is 'read'."
                needed = detail.split("'")[1] if "'" in detail else "wider"
                return TrainoxError(
                    detail,
                    hint=f"Create a '{needed}' key in Settings -> API keys. A "
                         "key's scope cannot be widened after it is issued.",
                    code=Code.NEEDS_BIGGER_SCOPE, status=status, detail=body)
            if "not available to API keys" in detail or "API keys cannot use" in detail:
                return TrainoxError(
                    "That action cannot be done with an API key at all.",
                    hint="Things like changing your password, managing keys and "
                         "the wallet are deliberately browser-only. Sign in to "
                         "the web app instead.",
                    code=Code.NOT_FOR_KEYS, status=status, detail=body)
            if status == 403 and code == "key_scope":
                return TrainoxError(
                    detail or "This API key's scope does not allow this request.",
                    hint=str(body.get("hint") or "Create an API key with the required scope at https://app.trainox.ai/app/settings."),
                    code=Code.NEEDS_BIGGER_SCOPE, status=status, detail=body)
            return TrainoxError(detail or "The server refused this request.",
                                hint=str(body.get("hint") or "Create a new API key at https://app.trainox.ai/app/settings (Settings -> API keys)."),
                                code=Code.BAD_KEY, status=status, detail=body)

        # ---- 402 : money -------------------------------------------------
        if status == 402:
            if code == "api_key_limit_reached":
                return TrainoxError(
                    detail or "This API key has reached its credit ceiling.",
                    hint=f"Key '{body.get('key_name','?')}' is capped at "
                         f"{body.get('key_credit_limit','?')} credits and has "
                         f"spent {body.get('key_credits_spent','?')}. Your "
                         "ACCOUNT is fine — raise the ceiling or use another key.",
                    code=Code.KEY_CEILING, status=status, detail=body)
            need = body.get("needed_credits")
            have = body.get("available_credits")
            return TrainoxError(
                detail or "Not enough credits.",
                hint=(f"This needs {need} credits and you have {have}. "
                      "Top up in Billing." if need is not None else "Top up in Billing."),
                code=Code.NO_CREDITS, status=status, detail=body)

        # ---- 404 ---------------------------------------------------------
        if status == 404:
            # v80 — the two shapes the model-download routes answer with.
            if code == "artifact_unavailable":
                return TrainoxError(
                    detail or "This model is not available any more.",
                    hint="It expired or was deleted. trained_models(project_id) "
                         "lists what you still have; rows with "
                         "download_available=False cannot be fetched.",
                    code=Code.MODEL_UNAVAILABLE, status=status, detail=body)
            if "No model found for this job" in detail:
                return TrainoxError(
                    "That job did not produce a model.",
                    hint="Only a finished TRAINING run leaves weights behind. "
                         "Check job(job_id).status is 'succeeded' and that the "
                         "job was a train job, not an export or auto-label.",
                    code=Code.NO_MODEL_YET, status=status, detail=body)
            if "Invalid page" in detail:
                return TrainoxError(
                    "That page number is past the end of the list.",
                    hint="This API answers 404 rather than an empty page. Stop "
                         "paging when a page comes back empty.",
                    code=Code.NOT_FOUND, status=status, detail=body)
            if detail.startswith("No ") and "matches the given query" in detail:
                what = detail.split()[1] if len(detail.split()) > 1 else "item"
                return TrainoxError(
                    f"No such {what.lower()}, or it does not belong to you.",
                    hint="Check the id. The API answers the same way for "
                         "'does not exist' and 'belongs to someone else', on "
                         "purpose — an id that says 'not yours' is an id "
                         "confirmed to exist.",
                    code=Code.NOT_FOUND, status=status, detail=body)
            return TrainoxError(
                detail or f"Nothing at {path}.",
                # V102.11.7 — the server's OWN hint wins, as it does in every other branch of this
                # function. This fallback wrote over it, so a 404 that had been given a real way out
                # ("drop ?dataset= to search the whole project") printed "check the address" instead.
                hint=body.get("hint") or "Check the address, and that this server is a Trainox API.",
                code=Code.NOT_FOUND, status=status, detail=body)

        # ---- 409 : one at a time ----------------------------------------
        if status == 409:
            # v94 — predict's two 409s mean "come back later", not "dedupe".
            if code == "not_finished":
                return TrainoxError(
                    detail or "This job has not finished yet.",
                    hint=body.get("hint") or "Poll job(job_id) until status is "
                         "'succeeded', then ask for the results again.",
                    code=Code.NOT_FINISHED, status=status, detail=body)
            if code in ("input_not_ready", "input_not_pending"):
                return TrainoxError(
                    detail or "That uploaded input is not ready.",
                    hint=body.get("hint") or "Finalize a pending upload, or "
                         "upload again if it was rejected.",
                    code=Code.INPUT_NOT_READY, status=status, detail=body)
            if code == "already_predicted":
                prev = body.get("previous_run") or {}
                jid = prev.get("job_id")
                return TrainoxError(
                    detail or "This was already predicted with this model.",
                    hint=(f"Download it: results {jid} -o DIR. To pay for it again, pass "
                          f"run_again=True (CLI: --run-again)." if jid else (body.get("hint") or "")),
                    code=Code.ALREADY_PREDICTED, status=status, detail=body)
            if code and code.startswith("job_"):
                return TrainoxError(
                    detail or "That job did not succeed, so it has no results.",
                    hint=body.get("hint") or "Start the prediction again.",
                    code=Code.JOB_FAILED, status=status, detail=body)
            # v86 — archiving a project that still has work on it. Told apart
            # from "a similar job is already running" by the server's own
            # code, because the remedy is different: here the user is not
            # trying to start anything, they are trying to put the project
            # away, and the advice is cancel-or-wait rather than dedupe.
            if code == "project_busy":
                blockers = body.get("blockers") or []
                jobs = [b for b in blockers if b.get("cancelable") and b.get("id")]
                if jobs:
                    first = jobs[0]
                    hint = (f"{first.get('label') or 'A job'} #{first['id']} is "
                            f"still {first.get('status') or 'running'}. Cancel it "
                            f"with  cancel {first['id']}  , or wait for it to "
                            "finish, then archive again.")
                else:
                    hint = ("Interactive segmentation and try-this-model take a "
                            "few seconds and cannot be cancelled by hand. Wait, "
                            "then archive again.")
                return TrainoxError(
                    detail or "This project cannot be archived while work is "
                              "running on it.",
                    hint=hint, code=Code.PROJECT_BUSY, status=status, detail=body)

            running = (body.get("job") or {}).get("id")
            if code and not running:
                # V101.2 — any other 409 that carries the server's own code (spending_request_open, transfer_cooldown,
                # a held-out confirmation, …) keeps that code and the server's own hint: "a job is running" is only
                # true for the dedupe shape, which names the job
                return TrainoxError(
                    detail or "The server refused this for now.",
                    hint=body.get("hint") or body.get("next_action") or "",
                    code=code, status=status, detail=body)
            return TrainoxError(
                detail or "A similar job is already running for this project.",
                hint=(f"Job #{running} is still going. Wait for it, or cancel it "
                      f"with cancel_job({running})." if running else
                      "Wait for the running job to finish."),
                code=Code.ALREADY_RUNNING, status=status,
                detail=body)

        # ---- 429 ---------------------------------------------------------
        if status == 429:
            # V102.11.9 — a 429 is not always "you are going too fast". A DAILY CAP answers 429 too, with
            # its own code, its own sentence and a `retry_after`, and this branch used to throw all three
            # away and print "you are sending requests faster than the server allows" — which is wrong
            # advice (slowing down does not help) about a limit the caller had not been told the name of.
            # The same mistake as the 404 fallback V102.11.8 fixed: the server's own words win.
            wait = body.get("retry_after")
            if code or detail:
                extra = ""
                if isinstance(wait, (int, float)) and wait > 0:
                    mins = int(wait // 60)
                    extra = (f" You can try again in about {mins} minute(s)." if mins < 120 else
                             f" You can try again in about {mins // 60} hour(s).")
                return TrainoxError(
                    detail or "That limit has been reached.",
                    hint=(body.get("hint") or "") + extra or "Wait and try again.",
                    code=code or Code.RATE_LIMITED, status=status, detail=body)
            return TrainoxError(
                "You are sending requests faster than the server allows.",
                hint="Slow down, or add pauses between calls. This client "
                     "already retries a couple of times on its own.",
                code=Code.RATE_LIMITED, status=status, detail=body)

        # ---- 410 ---------------------------------------------------------
        if status == 410:
            if code == "input_expired":
                return TrainoxError(
                    detail or "That uploaded input has expired.",
                    hint="Uploads for prediction are kept for a day. Upload "
                         "it again and start the run.",
                    code=Code.INPUT_EXPIRED, status=status, detail=body)
            # V102.9.4 — an exported model: the way out is one free click, and the server says so
            if code == "export_expired":
                return TrainoxError(
                    detail or "This exported file has expired.",
                    hint=str(body.get("hint") or "Export the model again: it costs no credits."),
                    code=code, status=status, detail=body)
            # v80 — a training run and a dataset export both expire, but the
            # way out of each is different: one you re-train, one you re-export.
            # The old branch said "run the export again" for both, which is
            # wrong advice for a model and costs a user a wasted click.
            if code == "artifact_expired":
                return TrainoxError(
                    detail or "This trained model has expired.",
                    hint="Weights are kept for a limited time after training. "
                         "The record stays so you can see the run; the file is "
                         "gone. Train again to produce a new one.",
                    code=Code.MODEL_EXPIRED, status=status, detail=body)
            return TrainoxError(
                detail or "That file is no longer stored.",
                hint="Exports and artifacts are kept for a limited time. "
                     "Run the export again.",
                code=Code.NOT_AVAILABLE_YET, status=status, detail=body)

        # ---- 400 : the interesting ones ---------------------------------
        if status == 400:
            # v94 — predict refusals. Each carries the server's own `hint`,
            # which is the sentence that says what to do; it is passed on.
            if code == "nothing_to_predict":
                return TrainoxError(
                    detail or "There is nothing to predict over.",
                    hint=body.get("hint") or "Pick a dataset or an upload that "
                         "holds images.",
                    code=Code.NOTHING_TO_PREDICT, status=status, detail=body)
            if code in ("source_required", "model_required"):
                return TrainoxError(
                    detail or "Say what to run, and over what.",
                    hint=body.get("hint") or "Pass artifact_id and one of "
                         "dataset_id / input_id / whole_project=True.",
                    code=Code.SOURCE_REQUIRED, status=status, detail=body)
            if code == "video_not_supported_yet":
                return TrainoxError(
                    detail or "Video prediction is not available yet.",
                    hint="Send images or a zip of images for now.",
                    code=Code.VIDEO_NOT_YET, status=status, detail=body)
            if code == "not_ready":
                return TrainoxError(
                    "This project is not ready to train yet.",
                    hint=" ".join(body.get("reasons") or [detail]),
                    code=Code.NOT_READY, status=status, detail=body)
            if code in ("nothing_to_do", "no_images_in_scope") or \
                    "already labeled" in detail.lower():
                return TrainoxError(
                    "There is nothing to do — every image in scope already has "
                    "labels.",
                    hint="Use scope='all' to redo images that already have "
                         "boxes.",
                    code=Code.NOTHING_TO_DO, status=status, detail=body)
            if code == "no_class_names":
                # v90 — refused BEFORE the job was created and before any
                # credit was held, so nothing was spent on this. The message is
                # the server's own, one definition shared with the web app.
                return TrainoxError(
                    detail or "This project has no classes, and this model "
                              "does not carry class names.",
                    hint="Add your classes first (add_class), or pick a "
                         "prompt-driven model and pass prompt=. Nothing was "
                         "charged.",
                    code=Code.NO_CLASS_NAMES, status=status, detail=body)
            if code == "trained_model_unavailable":
                return TrainoxError(
                    "That trained model is not available any more.",
                    hint="It expired or was deleted. Call trained_models() to "
                         "see what you still have.",
                    code=Code.MODEL_UNAVAILABLE, status=status, detail=body)
            if code in ("storage_quota_exceeded", "image_limit_reached"):
                return TrainoxError(
                    detail or "You have run out of storage or image allowance.",
                    hint="Free some space, delete unused projects, or enable "
                         "paid storage in Billing.",
                    code=(Code.STORAGE_FULL if code == "storage_quota_exceeded"
                          else Code.IMAGE_LIMIT),
                    status=status, detail=body)
            if "no outlines" in detail.lower() or code in (
                    "no_masks", "segmentation_not_ready"):
                return TrainoxError(
                    "This project has boxes but no outlines, so a segmentation "
                    "run has nothing to learn from.",
                    hint="Train task='detect' instead, or add outlines first "
                         "with auto_segment() or Smart Select in the editor.",
                    code=Code.NO_OUTLINES, status=status, detail=body)
            if "Output not available" in detail:
                return TrainoxError(
                    "That job has no file to download.",
                    hint="Either it has not finished, or it is a kind of job "
                         "that produces no file. Check job.status first.",
                    code=Code.NOT_AVAILABLE_YET, status=status, detail=body)
            # Field-level validation: {"x_center": ["This field is required."]}
            fields = {k: v for k, v in body.items()
                      if k not in ("detail", "code") and isinstance(v, (list, str))}
            if fields and not detail:
                readable = "; ".join(
                    f"{k}: {v[0] if isinstance(v, list) and v else v}"
                    for k, v in list(fields.items())[:4])
                return TrainoxError(
                    f"The server rejected the values sent: {readable}",
                    hint="Check the arguments you passed.",
                    code=Code.BAD_REQUEST, status=status, detail=body)
            return TrainoxError(detail or "The server rejected this request.",
                                hint=str(body.get("hint") or ""),
                                code=code or Code.BAD_REQUEST,
                                status=status, detail=body)

        # ---- 5xx ---------------------------------------------------------
        if status >= 500:
            return TrainoxError(
                "The server had an internal error.",
                hint="Not something your program did wrong. Try again in a "
                     "moment; if it persists, report the time and what you "
                     "were doing.",
                code=Code.SERVER_ERROR, status=status, detail=body)

        # V102 P4 — any other 4xx: the server's own hint and next_action still reach the caller. Without this a
        # refusal with a status nothing maps (413 too_many_slices, 428, 507) lost the one sentence that says what
        # to do about it.
        return TrainoxError(detail or f"Request failed ({status}).",
                            hint=str(body.get("hint") or body.get("next_action") or ""),
                            code=code or Code.BAD_REQUEST,
                            status=status, detail=body)

    # -- V101 F1 — dataset health check ------------------------------------
    def dataset_health(self, project_id: int, dataset_id: Optional[int] = None) -> dict:
        """The latest health report of a project (or one dataset): `state` (none | queued | running | succeeded |
        failed), `stale`, `summary`, `findings` (each with `filter_token` / `images_path` for "show these images")
        and `next_actions`. Reads only — never computes."""
        if dataset_id:
            return self._get(f"/projects/{project_id}/datasets/{dataset_id}/health/")
        return self._get(f"/projects/{project_id}/health/")

    def dataset_health_refresh(self, project_id: int, dataset_id: Optional[int] = None, *, wait: bool = True,
                       timeout: float = 600.0, idempotency_key: Optional[str] = None) -> dict:
        """Compute the health report again. Small scopes answer at once; a large one runs on the server (202) and,
        with wait=True, this polls until it is finished. Free (no credits)."""
        import time as _time

        if dataset_id:
            refresh_path, show_path = f"/projects/{project_id}/datasets/{dataset_id}/health/refresh/", f"/projects/{project_id}/datasets/{dataset_id}/health/"
        else:
            refresh_path, show_path = f"/projects/{project_id}/health/refresh/", f"/projects/{project_id}/health/"
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        out = self._post(refresh_path, headers=headers)
        t0 = _time.monotonic()
        while wait and isinstance(out, dict) and out.get("state") in ("queued", "running"):
            if _time.monotonic() - t0 > timeout:
                break
            _time.sleep(2.0)
            out = self._get(show_path)
        return out

    # -- V101 F2 — automatic split -------------------------------------------
    def split_state(self, project_id: int) -> dict:
        """Pictures per split now, the last automatic splits, whether one can be undone."""
        return self._get(f"/projects/{project_id}/split/")

    def split_preview(self, project_id: int, ratio: str = "70/20/10", seed: Optional[int] = None,
                      include_negatives: bool = False, keep_test: bool = False) -> dict:
        """Plan a split without changing anything: counts, the class table, warnings and the `token` apply needs."""
        body: Dict[str, Any] = {"ratio": ratio, "include_negatives": include_negatives, "keep_test": keep_test}
        if seed is not None:
            body["seed"] = seed
        return self._post(f"/projects/{project_id}/split/preview/", body)

    def split_apply(self, project_id: int, token: str, ratio: str = "70/20/10", seed: Optional[int] = None,
                    include_negatives: bool = False, keep_test: bool = False, confirm_replace_test: bool = False,
                    idempotency_key: Optional[str] = None) -> dict:
        """Apply exactly the previewed plan (same settings + its token). Moves rows only; undo within the window."""
        import uuid as _uuid

        body: Dict[str, Any] = {"ratio": ratio, "token": token, "include_negatives": include_negatives,
                                "keep_test": keep_test, "confirm_replace_test": confirm_replace_test}
        if seed is not None:
            body["seed"] = seed
        return self._post(f"/projects/{project_id}/split/apply/", body,
                          headers={"Idempotency-Key": idempotency_key or f"tx-{_uuid.uuid4().hex}"})

    def split_undo(self, project_id: int, run_id: Optional[int] = None) -> dict:
        """Undo the latest automatic split (or run_id) while its undo window is open."""
        return self._post(f"/projects/{project_id}/split/undo/", {"run_id": run_id} if run_id else {})

    # -- V101 F3 — dataset versions ------------------------------------------
    def versions(self, project_id: int) -> List[dict]:
        """The project's dataset versions, newest first."""
        d = self._get(f"/projects/{project_id}/versions/")
        return list(d.get("results") or []) if isinstance(d, dict) else list(d or [])

    def version(self, project_id: int, version_id: int) -> dict:
        """One version: split table, classes, missing pictures, the difference from the previous version."""
        return self._get(f"/projects/{project_id}/versions/{version_id}/")

    def create_version(self, project_id: int, name: str = "", note: str = "",
                       idempotency_key: Optional[str] = None, include_rejected: bool = False) -> dict:
        """Freeze the current labeled pictures and their labels as a new version (or get the latest identical one
        back with deduplicated=True).

        V102.14.8 — the pictures of a series marked Rejected are NOT frozen into a version unless
        `include_rejected=True`; either way the decision is recorded on the version, so the
        reproducibility pack and the datasheet say what was really in it."""
        import uuid as _uuid

        body = {"name": name, "note": note}
        if include_rejected:
            body["include_rejected"] = True
        return self._post(f"/projects/{project_id}/versions/", body,
                          headers={"Idempotency-Key": idempotency_key or f"tx-{_uuid.uuid4().hex}"})

    def compare_versions(self, project_id: int, version_id: int, other_id: int) -> dict:
        """Pictures / classes added and removed, instances by class, between two versions."""
        return self._get(f"/projects/{project_id}/versions/{version_id}/compare/", **{"with": other_id})

    def resolve_version(self, project_id: int, ref) -> dict:
        """Resolve a dataset version by database id ('9', '#9'), sequence number ('v1', '1'), or 'latest'.

        Precedence:
          1. 'latest' (or empty) -> newest version in the project
          2. '#<digits>'         -> strict database version id
          3. 'v<digits>'         -> sequence version number within this project
          4. '<digits>'          -> database version id first, then unambiguous sequence number
        """
        raw = "" if ref is None else str(ref).strip()
        r = raw.lower()
        if r and r != "latest":
            valid = (
                (r.startswith("#") and r[1:].isdigit())
                or (r.startswith("v") and r[1:].isdigit())
                or r.isdigit()
            )
            if not valid:
                raise TrainoxError(
                    f"Invalid dataset version reference {ref!r}. Use a database ID ('9' or '#9'), "
                    "sequence number ('v1'), or 'latest'.",
                    hint="List versions with: version list -p NAME",
                    code="bad_input",
                )

        rows = self.versions(project_id)
        if not rows:
            raise TrainoxError("This project has no dataset version yet.", hint="Create one: version create -p NAME",
                               code=Code.NOT_FOUND)
        if not r or r == "latest":
            return rows[0]
        if r.startswith("#"):
            want_id = int(r[1:])
            hit = [v for v in rows if int(v.get("id") or 0) == want_id]
        elif r.startswith("v"):
            want_num = int(r[1:])
            hit = [v for v in rows if int(v.get("number") or 0) == want_num]
        else:
            want = int(r)
            hit = [v for v in rows if int(v.get("id") or 0) == want]
            if not hit:
                hit = [v for v in rows if int(v.get("number") or 0) == want]
        if not hit:
            raise TrainoxError(f"No version {ref!r} in this project.", hint="List them: version list -p NAME",
                               code=Code.NOT_FOUND)
        return hit[0]

    # -- V101 F4 — augmentation preview ---------------------------------------
    def augmentation_preview(self, project_id: int, image_ids: List[int], augment: str = "standard",
                             augment_custom: Optional[Dict[str, float]] = None, allow_flips: bool = False,
                             seed: int = 0, allow_anatomical_flips: bool = False) -> dict:
        """Up to six of the project's pictures with an augmentation preset applied and their boxes moved with them
        (drawn on the server, nothing stored): {examples: [{image_id, data_url, transform, boxes}], note, truncated}."""
        flips_ok = bool(allow_flips or allow_anatomical_flips)
        body: Dict[str, Any] = {"augment": augment, "image_ids": [int(i) for i in image_ids][:6],
                                "allow_flips": flips_ok, "allow_anatomical_flips": flips_ok, "seed": seed}
        if augment_custom:
            body["augment_custom"] = augment_custom
        return self._post(f"/projects/{project_id}/augmentation/preview/", body)

    # -- V101 F6 — active learning ------------------------------------------
    def active_estimate(self, project_id: int, model_id: int, kind: str = "next",
                        splits: Optional[List[str]] = None) -> dict:
        """What a "label next" (kind next) or "label mistakes" (kind mistakes) check would cost (nothing starts)."""
        params: Dict[str, Any] = {"kind": kind, "model_id": model_id}
        if splits:
            params["splits"] = ",".join(splits)
        return self._get(f"/projects/{project_id}/active/estimate/", **params)

    def active_start(self, project_id: int, model_id: int, kind: str = "next", limit: int = 50,
                     splits: Optional[List[str]] = None, idempotency_key: Optional[str] = None) -> dict:
        """Start a check (SPENDS CREDITS like a prediction). An identical one on unchanged data is returned instead
        (deduplicated=True). The run follows the job: queued → running → succeeded (then `items`) | failed | canceled."""
        import uuid as _uuid

        body: Dict[str, Any] = {"model_id": model_id, "limit": limit}
        if splits:
            body["splits"] = splits
        headers = {"Idempotency-Key": idempotency_key or f"tx-{_uuid.uuid4().hex}"}
        if kind in ("next", "label_next"):
            return self._post(f"/projects/{project_id}/active/next/", body, headers=headers)
        return self._post(f"/projects/{project_id}/active/mistakes/", body, headers=headers)

    def active_run(self, project_id: int, run_id: int) -> dict:
        """One check: status, then the ranked `items` with reasons, `images_path` (the gallery filter), `stale`."""
        return self._get(f"/projects/{project_id}/active/{run_id}/")

    def active_wait(self, project_id: int, run_id: int, timeout: float = 3600.0) -> dict:
        import time as _time

        t0 = _time.monotonic()
        while True:
            d = self.active_run(project_id, run_id)
            if d.get("status") not in ("queued", "running") or _time.monotonic() - t0 > timeout:
                return d
            _time.sleep(5.0)

    def active_dismiss(self, project_id: int, run_id: int, image_id: int, kind: str,
                       label_id: Optional[int] = None) -> dict:
        """Keep my label: hide one suggestion of a check (labels are not touched)."""
        return self._post(f"/projects/{project_id}/active/{run_id}/dismiss/",
                          {"image_id": image_id, "kind": kind, "label_id": label_id})

    # -- V101 F5 — model comparison ------------------------------------------
    def compare_models(self, project_id: int, model_ids: List[int]) -> dict:
        """Two to five models side by side: provenance, val + test scores, per-class table, time, credits, size;
        `comparable`, the red `banner` when they are not, and `best` (with the rule text) only when they are."""
        return self._get(f"/projects/{project_id}/models/compare/", ids=",".join(str(int(i)) for i in model_ids))

    def compare_models_csv(self, project_id: int, model_ids: List[int]) -> str:
        """The same comparison as CSV (one row per model; a medical project ends with the research-use-only line)."""
        r = self._request("GET", f"/projects/{project_id}/models/compare/",
                          params={"ids": ",".join(str(int(i)) for i in model_ids), "as": "csv"}, stream=True)
        return r.content.decode("utf-8")

    # -- V101 F7 — the account (Settings → Profile) ---------------------------
    def account(self) -> dict:
        """The profile: email, display_name, company, role, use_case, timezone, avatar_url / avatar_source and the
        field limits. A `read` key may call it."""
        return self._get("/auth/profile/")

    def account_update(self, **fields) -> dict:
        """Change display_name, company, role, use_case and/or timezone (all-or-nothing; too long is refused,
        never cut; there is no language setting — Trainox is English only). Returns {changed, profile}. Needs a `write` key. The sign-in
        address cannot be changed with a key."""
        return self._request("PATCH", "/auth/profile/", json_body=fields)

    def account_avatar(self, path: str) -> dict:
        """Upload a profile picture (still PNG / JPEG / WebP). The server keeps only a re-encoded 256 px PNG."""
        with open(path, "rb") as fh:
            return self._request("POST", "/auth/avatar/", files={"avatar": (os.path.basename(path), fh)})

    def account_avatar_remove(self) -> dict:
        """Remove the uploaded picture (back to the sign-in provider's picture or the initial)."""
        return self._request("DELETE", "/auth/avatar/")

    def account_export(self, *, wait: bool = True, timeout: float = 300.0,
                       idempotency_key: Optional[str] = None) -> dict:
        """Start "download my data" (metadata only: no pictures, no keys, no wallet addresses). With wait=True,
        polls until it is finished; the answer's `download_url` is short-lived — ask again for a fresh one."""
        import time as _time

        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        out = self._post("/auth/account/export/", headers=headers)
        t0 = _time.monotonic()
        while wait and isinstance(out, dict) and out.get("status") in ("queued", "running"):
            if _time.monotonic() - t0 > timeout:
                break
            _time.sleep(1.0)
            out = self._get(f"/auth/account/export/{out['id']}/")
        return out

    def account_export_status(self, export_id: Optional[int] = None) -> dict:
        """The newest export (or one by id), with a fresh `download_url` when it succeeded."""
        if export_id:
            return self._get(f"/auth/account/export/{int(export_id)}/")
        return self._get("/auth/account/export/")

    def account_export_download(self, export: dict, dest: str) -> str:
        """Save a finished export's JSON to `dest`. The link may be a storage link or a path on this server."""
        url = export.get("download_url") or ""
        if not url:
            raise TrainoxError("This export has no download link.", hint="Wait until its status is succeeded, or "
                               "start a new one.", code=Code.BAD_REQUEST)
        if url.startswith("/"):
            from urllib.parse import urlsplit

            parts = urlsplit(self.base_url)
            url = f"{parts.scheme}://{parts.netloc}{url}"
        same = url.startswith(self.base_url.split("/api/")[0])
        r = requests.get(url, timeout=self.timeout, headers={"Authorization": f"Api-Key {self.api_key}"} if same else {})
        r.raise_for_status()
        with open(dest, "wb") as fh:
            fh.write(r.content)
        return dest

    # -- V101 F8 — notifications (the bell) ---------------------------------
    def notifications(self, *, unread: bool = False, limit: int = 50) -> dict:
        """{unread, results: [{id, event, title, detail, link, created_at, read, email}]} — newest first."""
        params: Dict[str, Any] = {"limit": int(limit)}
        if unread:
            params["unread"] = 1
        return self._get("/notifications/", **params)

    def notifications_read(self, ids: Optional[List[int]] = None, *, all: bool = False) -> dict:
        """Mark some (ids) or all notifications read. Returns {marked, unread}. Needs a `write` key."""
        return self._post("/notifications/read/", {"all": True} if all else {"ids": [int(i) for i in ids or []]})

    def notification_prefs(self) -> dict:
        """Per event: label, whether it is e-mailed, its default, and whether it can be turned off."""
        return self._get("/notifications/prefs/")

    def notification_prefs_set(self, **events: bool) -> dict:
        """Turn the e-mail of events on / off, e.g. notification_prefs_set(predict_finished=True). `write` key."""
        return self._request("PATCH", "/notifications/prefs/", json_body=events)

    # -- V101 F11 — label status and review ------------------------------------
    def label_review_queue(self, project_id: int, *, status: str = "needs_review", limit: int = 50, after: int = 0) -> dict:
        """The pictures with this label status (needs_review by default), in id order, and the progress text
        "N of M reviewed". Page with `after` = the answer's next_after."""
        return self._get(f"/projects/{int(project_id)}/review/", status=status, limit=int(limit), after=int(after))

    def set_label_status(self, project_id: int, image_ids: List[int], status: str, *, comment: str = "",
                         series_id: Optional[int] = None, idempotency_key: Optional[str] = None) -> dict:
        """Set needs_review / approved / rejected (a one-line comment is required) / labeled (clears it) for up to
        5 000 pictures of one project — or every slice of `series_id`. Needs a `write` key."""
        body: Dict[str, Any] = {"status": status, "comment": comment}
        if series_id is not None:
            body["series_id"] = int(series_id)
        else:
            body["image_ids"] = [int(i) for i in image_ids]
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._post(f"/projects/{int(project_id)}/review/status/", body, headers=headers)

    def set_image_status(self, image_id: int, status: str, *, comment: str = "") -> dict:
        """One picture's label status (PATCH /images/<id>/status/): needs_review / approved / rejected (comment
        required) / labeled. Needs a `write` key."""
        return self._request("PATCH", f"/images/{int(image_id)}/status/", json_body={"status": status, "comment": comment})

    def label_status_history(self, image_id: int) -> dict:
        """Who changed a picture's label status, when, from → to, with the comment (newest first)."""
        return self._get(f"/images/{int(image_id)}/status/history/")

    # -- V101 F12 — members, invites, sharing ----------------------------------
    def members(self, project_id: int) -> dict:
        """Who is in the project and in which role (owner / admin / editor / viewer), your own role, the sharing
        switches; open invitations and full addresses only when you are owner or admin."""
        return self._get(f"/projects/{int(project_id)}/members/")

    def invite_member(self, project_id: int, email: str, role: str = "", *, can_spend: bool = False,
                      monthly_cap: int = 0, confirm_admin: bool = False,
                      idempotency_key: Optional[str] = None) -> dict:
        """Invite an address as admin / editor / viewer (medical projects default to viewer). The answer carries
        the one-time `accept_url` (PUBLIC_BASE_URL + /invite/…, 7 days, that address only). Owner or admin; `write`
        key. Only the owner invites an admin, and only with confirm_admin=True (read roles() first); only the owner
        sets can_spend / monthly_cap. A retry with the same idempotency_key sends no second invitation."""
        import uuid as _uuid

        body: Dict[str, Any] = {"email": email, "role": role}
        if confirm_admin:
            body["confirm_admin"] = True
        if can_spend or monthly_cap:
            body.update({"can_spend": bool(can_spend), "monthly_cap": int(monthly_cap or 0)})
        return self._post(f"/projects/{int(project_id)}/members/invite/", body,
                          headers={"Idempotency-Key": idempotency_key or f"tx-{_uuid.uuid4().hex}"})

    def set_member_role(self, project_id: int, user_id: int, role: str, *, confirm_admin: bool = False) -> dict:
        """Make a member admin / editor / viewer (never the owner; nobody changes their own role). Granting or
        taking away admin is the owner's, with confirm_admin=True (V101.1)."""
        body: Dict[str, Any] = {"role": role}
        if confirm_admin:
            body["confirm_admin"] = True
        return self._request("PATCH", f"/projects/{int(project_id)}/members/{int(user_id)}/", json_body=body)

    def set_member_spending(self, project_id: int, user_id: int, *, can_spend: Optional[bool] = None,
                            monthly_cap: Optional[int] = None) -> dict:
        """Owner only: may this member start paid work billed to you, and their monthly limit (0 = none)."""
        body: Dict[str, Any] = {}
        if can_spend is not None:
            body["can_spend"] = bool(can_spend)
        if monthly_cap is not None:
            body["monthly_cap"] = int(monthly_cap)
        return self._request("PATCH", f"/projects/{int(project_id)}/members/{int(user_id)}/", json_body=body)


    # -- V101.2 H1 — the allowance a member can see; spending requests --------------------------------------------
    def allowance(self, project_id: int) -> dict:
        """What the project owner allows YOU here: role, can_spend, cap_credits_per_period, used_in_period, remaining,
        resets_at / resets_on, owner_has_set_cap, pending_request, message — from the ledger. The owner sees "billed
        to you"; a member never sees the owner's balance."""
        return self._get(f"/projects/{int(project_id)}/my-allowance/")

    def spending_requests(self, project_id: int) -> list:
        """The owner / admins: every spending request of the project; a member: their own."""
        return (self._get(f"/projects/{int(project_id)}/spending-requests/") or {}).get("requests") or []

    def request_spending(self, project_id: int, *, kind: str = "access", requested_cap: int = 0, message: str = "",
                         idempotency_key: Optional[str] = None) -> dict:
        """Ask the owner for spending access (kind "access") or a higher monthly limit (kind "cap", requested_cap).
        One open request per member; the owner is notified. Needs a `write` key."""
        body: Dict[str, Any] = {"kind": kind}
        if requested_cap:
            body["requested_cap"] = int(requested_cap)
        if message:
            body["message"] = message
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._post(f"/projects/{int(project_id)}/spending-requests/", body, headers=headers)

    def approve_spending_request(self, project_id: int, request_id: int, *, monthly_cap: Optional[int] = None,
                                 note: str = "") -> dict:
        """Owner only: switch spending on for the asker with `monthly_cap` (the asked-for one when None; 0 = none)."""
        body: Dict[str, Any] = {"note": note}
        if monthly_cap is not None:
            body["monthly_cap"] = int(monthly_cap)
        return self._post(f"/projects/{int(project_id)}/spending-requests/{int(request_id)}/approve/", body)

    def decline_spending_request(self, project_id: int, request_id: int, *, note: str = "") -> dict:
        """Owner only: decline, with a note the member reads."""
        return self._post(f"/projects/{int(project_id)}/spending-requests/{int(request_id)}/decline/", {"note": note})

    def withdraw_spending_request(self, project_id: int, request_id: int) -> dict:
        """Take back your own open request."""
        return self._post(f"/projects/{int(project_id)}/spending-requests/{int(request_id)}/withdraw/", {})
    def roles(self) -> dict:
        """What each role allows, in plain words (the same text the app's grant dialog shows)."""
        return self._get("/roles/")

    def remove_member(self, project_id: int, user_id: int) -> dict:
        """Remove a member; it takes effect on their next request."""
        return self._request("DELETE", f"/projects/{int(project_id)}/members/{int(user_id)}/")

    def leave_project(self, project_id: int) -> dict:
        """Leave a project you are a member of (the owner transfers it first)."""
        return self._post(f"/projects/{int(project_id)}/members/leave/", {})

    def transfer_project(self, project_id: int, user_id: int) -> dict:
        """Offer ownership to an admin; it moves when they accept the returned `accept_path`. Owner only."""
        return self._post(f"/projects/{int(project_id)}/members/transfer/", {"user_id": int(user_id)})

    def revoke_invite(self, project_id: int, invite_id: int) -> dict:
        """Revoke an open invitation (its link stops working)."""
        return self._request("DELETE", f"/projects/{int(project_id)}/invites/{int(invite_id)}/")

    def project_sharing(self, project_id: int) -> dict:
        """{viewer_can_export, members_who_can_spend, billed_to}; spending is per member (set_member_spending)."""
        return self._get(f"/projects/{int(project_id)}/sharing/")

    def set_project_sharing(self, project_id: int, **switches: bool) -> dict:
        """e.g. set_project_sharing(7, viewer_can_export=True)."""
        return self._request("PATCH", f"/projects/{int(project_id)}/sharing/", json_body=switches)

    def project_audit(self, project_id: int, *, actor: Optional[int] = None, group: Optional[str] = None,
                      since: Optional[str] = None, until: Optional[str] = None, before: Optional[int] = None,
                      limit: Optional[int] = None) -> dict:
        """The project's activity log, newest first (owner / admin: everyone's; editor / viewer: their own). group:
        member | data | jobs | models | settings | refused; since / until: YYYY-MM-DD; page with before=<id>."""
        params = {k: v for k, v in (("actor", actor), ("group", group), ("from", since), ("to", until),
                                    ("before", before), ("limit", limit)) if v not in (None, "")}
        return self._get(f"/projects/{int(project_id)}/audit/", **params)

    def audit_trace(self, project_id: int, event_id: int) -> dict:
        """The chain of grants behind one event (who gave its actor their role, and so on up to the owner)."""
        return self._get(f"/projects/{int(project_id)}/audit/{int(event_id)}/trace/")

    def my_invites(self) -> dict:
        """Open invitations sent to your own address."""
        return self._get("/invites/")

    def invite_info(self, token: str) -> dict:
        """What accepting an invitation means (project, role, medical terms) — only for the invited address."""
        return self._get(f"/invites/{token}/")

    def decline_invite(self, token: str) -> dict:
        """Decline an invitation sent to your address (the link stops working)."""
        return self._post(f"/invites/{token}/decline/", {})

    def accept_invite(self, token: str, *, accept_terms: bool = False) -> dict:
        """Accept an invitation (or an ownership transfer) while signed in as the invited address. A medical
        project also needs accept_terms=True (research use only)."""
        return self._post(f"/invites/{token}/accept/", {"accept_terms": bool(accept_terms)})

    # -- V101 F9 / V132 — getting started & guided project continuation -------
    def onboarding(self, project_id: Optional[int] = None, task: Optional[str] = None) -> dict:
        """The getting-started & guided-continuation state, computed live from the project and task.

        Pass `project_id` to scope progress strictly to one project (fixing cross-project bleed) and
        optional `task` (`detect`, `segment`, `classify`, `segmentation-medical`) to inspect
        task-specific annotation, split, training, and evaluation blockers."""
        q: Dict[str, Any] = {}
        if project_id is not None:
            q["project_id"] = int(project_id)
        if task:
            q["task"] = str(task).strip()
        return self._get("/onboarding/", **q)

    def onboarding_set_dismissed(self, dismissed: bool) -> dict:
        """Hide (True) or show again (False) the checklist in the app. Needs a `write` key."""
        return self._request("PATCH", "/onboarding/", json_body={"dismissed": bool(dismissed)})

    @staticmethod
    def _validate_lr0(lr0: Optional[float]) -> Optional[float]:
        if lr0 is None:
            return None
        if isinstance(lr0, bool):
            raise TrainoxError("lr0 must be a finite number between 1e-6 and 0.05.",
                               hint="Pass a positive learning rate in [1e-6, 0.05] or omit lr0 for the task default.",
                               code=Code.BAD_LR0, status=400)
        try:
            v = float(lr0)
        except (TypeError, ValueError):
            raise TrainoxError("lr0 must be a finite number between 1e-6 and 0.05.",
                               hint="Pass a positive learning rate in [1e-6, 0.05] or omit lr0 for the task default.",
                               code=Code.BAD_LR0, status=400)
        import math as _math
        if not _math.isfinite(v) or v < 1e-6 or v > 0.05:
            raise TrainoxError(f"lr0 ({v:g}) is out of range; allowed range is [1e-6, 0.05].",
                               hint="Pass a positive learning rate in [1e-6, 0.05] or omit lr0 for the task default.",
                               code=Code.BAD_LR0, status=400)
        return v

    def finetune_check(self, project_id: int, base_artifact_id: int, *, task: str = "",
                       epochs: Optional[int] = None, imgsz: Optional[int] = None,
                       variant: str = "", lr0: Optional[float] = None, augment: str = "",
                       preprocess: Optional[Any] = None,
                       acknowledged: Optional[List[str]] = None) -> dict:
        """V102.14.22 — what you should be told before continuing from a model.

        Returns the `finetune` block of the training estimate, which is the SAME answer the start
        route gates on, so an agent never has to guess:

            {"parent": {...}, "findings": [{"code", "severity", "title", "message", "numbers",
             "fix"}, ...], "blocks": [codes], "open_warnings": [codes],
             "acknowledged": [codes], "summary": {"block", "warn", "info"},
             "defaults": {"epochs", "lr0", "patience"}, "inherit": {...}, "can_start": bool}

        severity is "block" (cannot start, never acknowledgeable), "warn" (start only after
        acknowledging that code) or "info". `inherit` is what a form should lock to the parent's
        values. Returns {} when `base_artifact_id` is 0 — nothing is being continued from.

            chk = tx.finetune_check(p, model_id)
            if chk["blocks"]:
                raise SystemExit(chk["findings"][0]["message"])
            tx.train(p, base_artifact_id=model_id,
                     acknowledged_warnings=chk["open_warnings"])
        """
        q: Dict[str, Any] = {"base_artifact_id": int(base_artifact_id)}
        if task:
            q["task"] = task
        if epochs is not None:
            q["epochs"] = int(epochs)
        if imgsz is not None:
            q["imgsz"] = int(imgsz)
        if variant:
            q["model_variant"] = variant
        v_lr0 = self._validate_lr0(lr0)
        if v_lr0 is not None:
            q["lr0"] = v_lr0
        if augment:
            q["augment"] = augment
        if preprocess:
            pp_keys = ("auto_orient", "grayscale", "auto_contrast", "resize")
            if isinstance(preprocess, dict):
                for k, v in preprocess.items():
                    if k in pp_keys and v is not None:
                        q[f"pp_{k}"] = "1" if v is True else ("0" if v is False else str(v))
            elif isinstance(preprocess, str):
                for tok in preprocess.split(","):
                    part = tok.strip()
                    if not part:
                        continue
                    if "=" in part:
                        k, v = part.split("=", 1)
                        k, v = k.strip(), v.strip()
                    else:
                        k, v = part, "1"
                    if k in pp_keys:
                        q[f"pp_{k}"] = v
        if acknowledged:
            q["ack"] = ",".join(str(c).strip().upper() for c in acknowledged if str(c).strip())
        out = self._get(f"/projects/{int(project_id)}/train/estimate/", **q)
        block = out.get("finetune")
        return block if isinstance(block, dict) else {}

    def sample_create(self, *, medical: bool = False, kind: str = "", idempotency_key: Optional[str] = None,
                      wait: bool = True, on_step: Optional[Callable[["Job"], None]] = None, poll_seconds: float = 2.0,
                      timeout_seconds: int = 1800) -> dict:
        """Create a sample project drawn from a fixed seed, labeled and split. No credits; the pictures count
        toward the picture allowance.

        V102.14.21 — `kind` chooses WHICH sample, and each one is ready for a different task:

            "shapes"   (the default)  36 pictures, 3 classes, boxes and outlines  -> detect, segment
            "classes"                 36 pictures, one shape each, the class on
                                      the picture, stratified                     -> classification
            "slices"                  10 synthetic volumes x 8 slices, split BY
                                      SERIES, a mask on every slice               -> segmentation-medical

        `medical=True` is the older spelling of kind="slices" and still works. `result.ready_for` names the
        tasks the sample that was made is ready for.

        V101.2 — the server makes it in the BACKGROUND (a job of kind create_sample with verbose steps). With
        wait=True (the default) this polls the job and returns its final JSON: `status`, `project_id`, `result`
        ({project_id, name, path, pictures, counts}), `steps[]`; `on_step(job)` is called whenever the step or its
        words change. With wait=False the 202 body is returned at once (`id` / `job_id` is the job; poll `job(id)`)."""
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        body: dict = {"medical": bool(medical)}
        if str(kind or "").strip():
            body["kind"] = str(kind).strip().lower()
        first = self._post("/sample-projects/", body, headers=headers)
        if not wait:
            return first
        job_id = int(first.get("job_id") or first.get("id") or 0)
        if not job_id:
            return first
        started, last = time.time(), None
        while True:
            j = self.job(job_id)
            cur = j.current_step or {}
            stamp = (cur.get("index"), cur.get("detail"), j.status)
            if on_step and stamp != last:
                on_step(j)
                last = stamp
            if j.finished:
                out = dict(j.raw)
                out.setdefault("job_id", job_id)
                res = out.get("result") if isinstance(out.get("result"), dict) else {}
                if res.get("project_id") and not out.get("project_id"):
                    out["project_id"] = res["project_id"]
                if j.status != "succeeded":
                    raise TrainoxError(
                        f"The sample project was not created: job #{job_id} {j.status}. {j.message or ''}".strip(),
                        hint=(res.get("cleanup") or "Nothing of it is left behind."),
                        code=Code.JOB_FAILED, detail={"job": out})
                return out
            if time.time() - started > timeout_seconds:
                raise TrainoxError(f"Job #{job_id} is still {j.status} after {timeout_seconds} seconds.",
                                   hint=f"Check it later with job({job_id}), or cancel it.", code=Code.TIMED_OUT)
            time.sleep(poll_seconds)

    def dataset_catalog(self) -> dict:
        """Public datasets you can try: license, source and which importer takes each (nothing is downloaded)."""
        return self._get("/catalog/datasets/")

    # -- small helpers ------------------------------------------------------
    def _get(self, path, **params):
        return self._request("GET", path, params=params or None)

    @staticmethod
    def _idem_headers(key: Optional[str]) -> Optional[Dict[str, str]]:
        """V102 P3.3 — the Idempotency-Key header when the caller gave one (None = the server treats it as a fresh request)."""
        return {"Idempotency-Key": str(key)} if key else None

    def _post(self, path, body=None, headers: Optional[Dict[str, str]] = None, **params):
        return self._request("POST", path, json_body=body or {},
                             params=params or None, headers=headers)

    def _list(self, path, **params) -> List[dict]:
        """A plain list, whatever envelope the endpoint uses.

        This API has three shapes and a client that assumes one breaks on the
        other two:
            /images/          {"count":…, "next":…, "results":[…]}
            /jobs/my/         {"results":[…]}
            everything else   […]

        A fourth shape — anything else — used to return []. That is the worst
        possible answer: an empty list is a VALID result, so "I could not read
        this" became "you have nothing", and the user was told their account
        was empty when the server had never said so.
        """
        data = self._get(path, **params)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and "results" in data:
            return data.get("results") or []
        raise TrainoxError(
            f"Could not read the list at {path}.",
            hint="The server answered, but not with a list of items. Either "
                 "base_url does not point at a Trainox API, or this server "
                 "is a version this client does not know. Add --debug to see "
                 "the answer.",
            code=Code.NOT_JSON,
            detail={"received": type(data).__name__,
                    "keys": sorted(data)[:8] if isinstance(data, dict) else None})

    @staticmethod
    def _job(d: dict) -> Job:
        return Job(id=d.get("id", 0), kind=d.get("kind", ""),
                   title=d.get("title", ""), status=d.get("status", ""),
                   progress=int(d.get("progress") or 0),
                   message=d.get("message", ""), error=d.get("error", ""),
                   project_id=d.get("project_id"),
                   can_download=bool(d.get("can_download")),
                   created_at=d.get("created_at", "") or "",
                   finished_at=d.get("finished_at", "") or "", raw=d)

    # =======================================================================
    #  1. Who am I, and what may this key do
    # =======================================================================
    def whoami(self) -> Account:
        """The account, the key, its scope and the balance. Costs nothing.

        Call this first whenever something is returning "not allowed" — it
        tells you what the key can actually do rather than what you assumed.
        """
        me = self._get("/auth/me/")
        bal = self._get("/billing/me/")
        try:
            k = self._get("/api-keys/self/")
        except TrainoxError:
            k = {}
        can = k.get("can", {}) or {}
        return Account(
            email=me.get("email", ""), username=me.get("username", ""),
            key_name=k.get("name", ""), key_masked=k.get("masked", ""),
            scope=k.get("scope", ""),
            can_read=bool(can.get("read")), can_write=bool(can.get("write")),
            can_run=bool(can.get("run")),
            credits_available=int(bal.get("available_credits") or 0),
            credits_held=int(bal.get("held_credits") or 0),
            images_used=int(bal.get("images_count") or 0),
            image_limit=int(bal.get("image_limit") or 0),
            storage_gb=round((bal.get("storage_bytes_used") or 0) / 1e9, 3),
            key_limit=int(k.get("credit_limit") or 0),
            key_spent=int(k.get("credits_spent") or 0),
            expires_at=k.get("expires_at") or "")

    def usage(self, window_days: int = 30) -> Usage:
        """Where the credits went, and what is left. Free, `read` is enough.

        One call, because /billing/statement/ already returns the balance and
        the spend breakdown together and a client that asked for them
        separately could print two views of different moments.

        `window_days` is passed to the server; what comes back names the
        window it actually used, and that is what is reported, so a server
        that clamps the range does not end up mislabelled here.
        """
        d = self._get("/billing/statement/", days=window_days) or {}
        bal = d.get("balance") or {}
        summ = d.get("summary") or {}
        meter = bal.get("storage_meter") or {}
        return Usage(
            available_credits=int(bal.get("available_credits") or 0),
            held_credits=int(bal.get("held_credits") or 0),
            lifetime_spent=int(bal.get("lifetime_spent") or 0),
            lifetime_purchased=int(bal.get("lifetime_purchased") or 0),
            lifetime_granted=int(bal.get("lifetime_granted") or 0),
            window_days=int(summ.get("window_days") or window_days),
            spent=int(summ.get("spent") or 0),
            added=int(summ.get("added") or 0),
            returned=int(summ.get("returned") or 0),
            reserved=int(summ.get("reserved") or 0),
            breakdown=[
                Spend(key=str(b.get("key") or ""), label=str(b.get("label") or ""),
                      credits=int(b.get("credits") or 0),
                      runs=int(b.get("runs") or 0),
                      share=float(b.get("share") or 0.0))
                for b in (summ.get("breakdown") or [])
            ],
            images_used=int(bal.get("images_count") or 0),
            image_limit=int(bal.get("image_limit") or 0),
            storage_bytes_used=int(bal.get("storage_bytes_used") or 0),
            storage_bytes_limit=int(bal.get("storage_bytes_limit") or 0),
            storage_per_month_credits=float(meter.get("per_month_credits") or 0.0),
            next_charge_credits=int(meter.get("next_charge_credits") or 0),
            next_charge_in_days=int(meter.get("next_charge_in_days") or 0),
            estimate_accuracy=float(summ.get("estimate_accuracy") or 0.0),
        )

    def statement(self, *, member: Any = None, scope: Optional[str] = None, flow: str = "all", limit: int = 20,
                  offset: int = 0) -> dict:
        """The credit statement as the app shows it: one entry per run with `started_by`, plus `members_this_month`.
        member="me" | <user id> filters this account's runs by who started them; scope="started_by_me" lists the
        runs YOU started in other owners' projects (billed to them; their balance is never shown)."""
        params: Dict[str, Any] = {"flow": flow, "limit": limit, "offset": offset}
        if scope:
            params["scope"] = scope
        elif member not in (None, ""):
            params["member"] = member
        return self._get("/billing/statement/", **params) or {}

    def transactions(self, limit: int = 20) -> List[dict]:
        """The raw ledger, newest first. Each row carries the balance AFTER it,
        so a disputed charge can be traced without replaying the whole list."""
        return self._list("/billing/transactions/", limit=limit)

    def deposits(self, limit: int = 20, status: str = "") -> dict:
        """V104.5 — your on-chain deposits, newest first: EVERY transfer to your deposit addresses, credited or
        not. Each row: status (credited | dust_zero | failed_sanity), email (sent | silent | none), the credits
        it made and one plain `sentence`; `rules.email_min_usdt` is the e-mail floor (an exact Decimal string):
        a credited deposit at or above it sends ONE e-mail, a smaller one is credited silently.
        There is no minimum and no maximum: anything that makes one credit is credited."""
        params: Dict[str, Any] = {"limit": limit}
        if status:
            params["status"] = status
        return self._get("/billing/deposits/", **params) or {}

    # =======================================================================
    #  2. Projects, datasets, classes
    # =======================================================================
    TASK_DETECTION = "object_detection"
    TASK_SEGMENTATION = "segmentation"
    TASK_CLASSIFICATION = "classification"

    def projects(self) -> List[dict]:
        """Every project you own."""
        return self._list("/projects/")

    def project(self, project_id: int) -> dict:
        """One project, with its image and label counts."""
        return self._get(f"/projects/{project_id}/")

    def update_project(self, project_id: int, **fields) -> dict:
        """Change a project's own fields (PATCH /projects/<id>/): `name`, `description`, `modality`, `is_public`.

        Only the fields you pass are sent. A medical `modality` makes the project research use only; the page
        changes it from the project header, this is the same request. Returns the project as it is now."""
        body = {k: v for k, v in fields.items() if v is not None}
        if not body:
            return self.project(project_id)
        return self._request("PATCH", f"/projects/{project_id}/", json_body=body)

    def set_modality(self, project_id: int, modality: str) -> dict:
        """`update_project(project_id, modality=…)` — the kind of pictures (general, radiology, pathology, …)."""
        return self.update_project(project_id, modality=modality)

    def find_project(self, name: str) -> Optional[dict]:
        """A project by exact name, or None."""
        return next((p for p in self.projects() if p.get("name") == name), None)

    def _resolve_project_from_rows(
        self,
        rows: List[dict],
        name_or_id,
        *,
        scope_label: str = "project",
        allow_numeric_name_fallback: bool = True,
    ) -> dict:
        """Canonical project resolver across active and archived project lists.

        Precedence:
          1. '#<digits>'   -> strict integer id lookup ONLY (never name match)
          2. '<digits>'    -> exact integer id FIRST (even if another project is named '<digits>');
                              only if no id matches and allow_numeric_name_fallback=True, try exact name
          3. string        -> exact case-sensitive name -> unique case-insensitive name -> unique substring
        """
        wanted = str(name_or_id if name_or_id is not None else "").strip()
        if not wanted:
            raise TrainoxError("No project name was given.",
                               hint="Pass a project name or id, e.g. --project test or --project #18",
                               code=Code.LOCAL)

        if wanted.startswith("#") and wanted[1:].isdigit():
            want_id = int(wanted[1:])
            hit = next((p for p in rows if str(p.get("id")) == str(want_id)), None)
            if hit:
                return hit
            raise TrainoxError(f"You have no {scope_label} with id {want_id}.",
                               hint=self._project_menu(rows),
                               code="project_not_found")

        if wanted.isdigit():
            hit = next((p for p in rows if str(p.get("id")) == wanted), None)
            if hit:
                return hit
            if allow_numeric_name_fallback:
                exact_num = [p for p in rows if str(p.get("name", "")) == wanted]
                if len(exact_num) == 1:
                    return exact_num[0]
                if len(exact_num) > 1:
                    raise TrainoxError(
                        f"{len(exact_num)} of your {scope_label}s are named '{wanted}'.",
                        hint="Use the id instead: --project "
                             + " or --project ".join(f"#{p.get('id')}" for p in exact_num),
                        code="ambiguous_project",
                    )
            raise TrainoxError(f"You have no {scope_label} with id {wanted}.",
                               hint=self._project_menu(rows),
                               code="project_not_found")

        exact = [p for p in rows if p.get("name") == wanted]
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            raise TrainoxError(
                f"{len(exact)} of your {scope_label}s are named '{wanted}'.",
                hint="Use the id instead: --project "
                     + " or --project ".join(f"#{p.get('id')}" for p in exact),
                code="ambiguous_project")

        low = wanted.casefold()
        same = [p for p in rows if str(p.get("name", "")).casefold() == low]
        if len(same) == 1:
            return same[0]
        if len(same) > 1:
            raise TrainoxError(
                f"'{wanted}' matches {len(same)} {scope_label}s that differ only in "
                "capitalisation.",
                hint="Use the id instead: --project "
                     + " or --project ".join(f"#{p.get('id')}" for p in same),
                code="ambiguous_project")

        part = [p for p in rows if low in str(p.get("name", "")).casefold()]
        if len(part) == 1:
            return part[0]
        if len(part) > 1:
            raise TrainoxError(
                f"'{wanted}' matches {len(part)} of your {scope_label}s.",
                hint="Type the full name, or use the id: "
                     + ", ".join(f"#{p.get('id')} = {p.get('name')}"
                                 for p in part[:6]),
                code="ambiguous_project")

        raise TrainoxError(f"You have no {scope_label} called '{wanted}'.",
                           hint=self._project_menu(rows),
                           code="project_not_found")

    def resolve_project(self, name_or_id, *, allow_numeric_name_fallback: bool = True) -> dict:
        """Turn what a person typed into one active project, or say why it did not."""
        return self._resolve_project_from_rows(
            self.projects(),
            name_or_id,
            scope_label="project",
            allow_numeric_name_fallback=allow_numeric_name_fallback,
        )

    def resolve_archived_project(self, name_or_id) -> dict:
        """Turn what a person typed into one archived project, using canonical ID-first precedence."""
        return self._resolve_project_from_rows(
            self.archived_projects(),
            name_or_id,
            scope_label="archived project",
            allow_numeric_name_fallback=True,
        )

    @staticmethod
    def _project_menu(rows: List[dict]) -> str:
        if not rows:
            # Never state this as a fact about the account. An empty list is
            # also what a key for the WRONG account returns, and telling
            # someone with four projects that they have none sends them to
            # look in the wrong place — which is exactly what happened.
            return ("This key can see no projects. If you know you have some, "
                    "the key may belong to another account or have been "
                    "revoked — check with whoami(). Otherwise make one in the "
                    "web app, or with create_project('my project').")
        names = ", ".join(f"'{p.get('name')}'" for p in rows[:10])
        more = f" (and {len(rows) - 10} more)" if len(rows) > 10 else ""
        return f"Your projects are: {names}{more}."

    def create_project(self, name: str,
                       task_type: str = TASK_DETECTION,
                       description: str = "") -> dict:
        """Make a project.

        task_type is object_detection | segmentation | classification.
        (Not "detect"/"segment" — those are the TRAIN task names, a different
        vocabulary used by train(). Easy to mix up; the server will not
        correct you.)
        """
        return self._post("/projects/", {"name": name, "task_type": task_type,
                                         "description": description,
                                         # What the web app's New-project
                                         # dialog sends, field for field, so
                                         # the two make the same row.
                                         "is_public": False})

    # -- archive: the reversible half ---------------------------------------
    #
    # THE ONE THING WORTH KNOWING ABOUT THIS API:
    #
    #     DELETE /projects/<id>/          archives. Reversible.
    #     POST   .../archive/.../purge/   destroys. Not.
    #
    # The HTTP verb and the English word disagree, and the web app's button
    # says "Delete" while calling the first one. Every method below is named
    # for what it DOES, not for the verb it sends, because a caller who reads
    # `delete_project` and gets an archive will eventually rely on the wrong
    # one of those two meanings.

    def archive_project(self, project_id: int) -> None:
        """Archive a project: it leaves the list, and its images go with it.

        Reversible — restore_project() brings back the project and every image
        that was archived along with it. Images the user had archived by hand
        beforehand stay archived, which is the behaviour the web app has.

        Needs `write`. (Until v83 no key could do this at all: the rule was
        written believing DELETE destroyed the project.)
        """
        self._request("DELETE", f"/projects/{project_id}/")

    def active_work(self, project_id: int) -> dict:
        """What is still running on a project, and whether it can be archived.

        v86 — `{"busy": bool, "can_archive": bool, "blockers": [...]}`. Asking
        first is optional: archive_project() raises Code.PROJECT_BUSY with the
        same blockers in `detail` if it is refused. This exists so a caller can
        avoid OFFERING an action it already knows would fail.
        """
        return self._get(f"/projects/{project_id}/active-work/")

    def restore_project(self, project_id: int) -> dict:
        """Bring an archived project, and its images, back."""
        return self._post(f"/archive/projects/{project_id}/restore/")

    def archived_projects(self) -> List[dict]:
        """Projects in the archive. They do not appear in projects()."""
        return self._list("/archive/projects/")

    def purge_project(self, project_id: int) -> None:
        """Permanently destroy a project. NOT AVAILABLE TO API KEYS.

        This raises rather than sending the request, on purpose. The server
        would answer 401 with a message about the allowlist, and "this
        endpoint is not available to API keys" is a true sentence that sends
        the reader looking for a bigger scope — there isn't one. No key can
        purge, at any scope, by design: it is the only operation in this API
        that nobody can undo, and an unattended credential must not be able to
        end the account's work in one request.

        See the scope table in the API reference. The web app can do it; a token cannot.
        """
        raise TrainoxError(
            "Permanent deletion is not available to API keys.",
            hint="Archive it instead — archive_project() — which is "
                 "reversible. To destroy a project for good, sign in to the "
                 "web app and purge it from the Archive page. No API key has "
                 "this permission at any scope, so a bigger key will not "
                 "help.",
            # NOT_FOR_KEYS, not NEEDS_BIGGER_SCOPE. The two refusals are told
            # apart in scope.py for the same reason they are told apart here,
            # and the CLI replaces the hint on NEEDS_BIGGER_SCOPE with "make a
            # 'run' key in the web app" — advice that cannot work for an
            # endpoint no scope reaches, sending the reader to mint a key that
            # will be refused identically.
            code=Code.NOT_FOR_KEYS)

    def datasets(self, project_id: Optional[int] = None) -> List[dict]:
        rows = self._list("/datasets/")
        return [d for d in rows
                if project_id is None or d.get("project") == project_id]

    def create_dataset(self, project_id: int, name: str,
                       split: str = "") -> dict:
        """Make a dataset (a split) inside a project.

        This is an UPSERT: the same (project, name) twice returns the existing
        one rather than failing, so it is safe to call on every run.
        """
        return self._post("/datasets/", {"project": project_id, "name": name,
                                         "split": split})

    def resolve_class(self, project_id: int, name_or_id) -> dict:
        """One class of a project, by id or by name (exact first, then the only partial match). V102 P4."""
        rows = self.classes(project_id)
        want = str(name_or_id).strip()
        if want.isdigit():
            found = [c for c in rows if int(c.get("id") or 0) == int(want)]
            if found:
                return found[0]
            raise TrainoxError(f"This project has no class #{want}.", hint="`classes -p NAME` lists them.",
                               code=Code.NOT_FOUND)
        exact = [c for c in rows if str(c.get("name") or "").casefold() == want.casefold()]
        if exact:
            return exact[0]
        near = [c for c in rows if want.casefold() in str(c.get("name") or "").casefold()]
        if len(near) == 1:
            return near[0]
        if not near:
            raise TrainoxError(f"This project has no class called {want!r}.",
                               hint="Its classes: " + (", ".join(str(c.get("name")) for c in rows[:12]) or "none yet"),
                               code=Code.NOT_FOUND)
        raise TrainoxError(f"{want!r} matches {len(near)} classes.",
                           hint="Use the id: " + ", ".join(f"{c.get('name')}={c.get('id')}" for c in near[:8]),
                           code=Code.AMBIGUOUS)

    def classes(self, project_id: int) -> List[dict]:
        return self._list("/class-labels/", project=project_id)

    def create_class(self, project_id: int, name: str,
                     color: str = "#22c55e") -> dict:
        """Also an upsert, and case-insensitive: "Dog" and "dog" are one class."""
        return self._post("/class-labels/", {"project": project_id,
                                             "name": name, "color": color})

    def rename_class(self, class_id: int, new_name: str,
                     color: str = "") -> dict:
        """Give a class a different name. Every label keeps pointing at it.

        This is the repair for an import that arrived as class_0, class_1
        because no classes.txt or data.yaml was found. Renaming touches only
        the name — the labels are attached by id, so nothing moves and nothing
        is lost. (Verified: 19 labels before, 19 after.)

        Do NOT delete-and-recreate to fix a name. See delete_class().
        """
        body = {"name": new_name}
        if color:
            body["color"] = color
        return self._request("PATCH", f"/class-labels/{class_id}/",
                             json_body=body)

    def delete_class(self, class_id: int, i_understand: bool = False,
                     project_id: Optional[int] = None) -> None:
        """Remove a class **and every label that uses it**. Destructive.

        The delete cascades: `Label.label` is a FK with on_delete=CASCADE, so
        deleting a class with 4,000 boxes deletes 4,000 boxes. There is no
        undo and nothing warns you server-side.

        If you are trying to fix a WRONG NAME, use rename_class() — it keeps
        the work. Deleting is for a class that should genuinely not exist.

        `i_understand=True` is required, because the one-character difference
        between this and rename_class() is otherwise a whole afternoon of
        re-labelling.
        """
        if not i_understand:
            raise TrainoxError(
                "delete_class() deletes every label of that class as well.",
                hint="To fix a name, use rename_class(class_id, 'new name') — "
                     "it keeps the labels. If you really mean to delete the "
                     "class and its labels, pass i_understand=True.",
                code=Code.LOCAL)
        cid = int(class_id)
        pid = int(project_id) if project_id else 0
        if not pid:
            row = self.class_label(cid) or {}
            pid = int(row.get("project") or 0)
        params = {"project": pid} if pid else None
        self._request("DELETE", f"/class-labels/{cid}/", params=params)

    def class_counts(self, project_id: int) -> Dict[str, int]:
        """How many labels each class has. Useful before deleting one."""
        try:
            data = self._get("/class-labels/counts/", project=project_id)
        except TrainoxError:
            return {}
        if isinstance(data, dict):
            rows = data.get("results") or data.get("counts") or data
        else:
            rows = data
        out: Dict[str, int] = {}
        if isinstance(rows, list):
            for r in rows:
                if isinstance(r, dict):
                    out[str(r.get("name") or r.get("label") or r.get("id"))] = \
                        int(r.get("count") or r.get("total") or 0)
        elif isinstance(rows, dict):
            for k, v in rows.items():
                try:
                    out[str(k)] = int(v)
                except (TypeError, ValueError):
                    pass
        return out

    # =======================================================================
    #  3. Images
    # =======================================================================
    def images(self, project_id: int, page: int = 1, page_size: int = 100, *, dataset_id: Optional[int] = None,
               filter: Optional[str] = None, has: Optional[str] = None, **filters) -> dict:
        """One page: {"count", "next", "previous", "results"}; every row carries `label_count`, `box_count`,
        `mask_count` (V102 P1) and `class_ids` / `class_ids_more` (V114: the picture's distinct class ids, ascending,
        at most 12, and how many more). `filter` = a saved-list token (a health finding's `filter_token`, `image_filter()`),
        listed in the list's own order; `has` = boxes | masks | both | neither | empty."""
        params = dict(filters)
        if dataset_id:
            params["dataset"] = int(dataset_id)
        if filter:
            params["filter"] = str(filter)
        if has:
            params["has"] = str(has)
        return self._get("/images/", project=project_id, page=page, page_size=page_size, **params)

    def image_counts(self, project_id: int, *, dataset_id: Optional[int] = None, filter: Optional[str] = None,
                     **filters) -> dict:
        """V102 P1 — {"all", "boxes", "masks", "both", "neither", "empty"} over the same list `images()` shows."""
        params = dict(filters)
        if dataset_id:
            params["dataset"] = int(dataset_id)
        if filter:
            params["filter"] = str(filter)
        return self._get("/images/counts/", project=project_id, **params)

    def image_filter(self, token: str) -> dict:
        """V102 P1 — what a saved-list token stands for: label, source, scope, `images`, `by_dataset` (one row per
        split with its own `app_link`), `expires_at`, `stale` (pictures or labels changed since the check)."""
        return self._get(f"/image-filters/{token}/")

    def create_image_filter(self, project_id: int, *, image_ids: Optional[List[int]] = None,
                            status: Optional[str] = None, series_id: Optional[int] = None,
                            dataset_id: Optional[int] = None, label: str = "") -> dict:
        """V102 P1 — mint a saved-list token from ids (in order, ≤ 5 000), a review status (needs_review …) or a
        series; the answer is `image_filter()`'s plus `app_link`. READ scope: a list is a view bookmark."""
        body: Dict[str, Any] = {"label": label}
        if image_ids is not None:
            body["image_ids"] = [int(i) for i in image_ids]
        if status:
            body["status"] = status
        if series_id:
            body["series_id"] = int(series_id)
        if dataset_id:
            body["dataset_id"] = int(dataset_id)
        return self._post(f"/projects/{int(project_id)}/image-filters/", body)

    def all_images(self, project_id: int, page_size: int = 200,
                   **filters) -> Iterator[dict]:
        """Every image, page by page, as a generator.

        Stops on the empty page rather than counting — past the last page this
        API answers 404 "Invalid page", not an empty list.
        """
        page = 1
        while True:
            try:
                data = self.images(project_id, page=page, page_size=page_size,
                                   **filters)
            except TrainoxError as exc:
                if exc.code == Code.NOT_FOUND:
                    return
                raise
            rows = data.get("results", [])
            if not rows:
                return
            yield from rows
            if not data.get("next"):
                return
            page += 1

    def count_images(self, project_id: int, **filters) -> int:
        return int(self.images(project_id, page_size=1, **filters).get("count") or 0)

    def upload_image(self, dataset_id: int, path: str) -> dict:
        """One image file. jpg/png/webp, up to 15 MB."""
        if not os.path.isfile(path):
            raise TrainoxError(f"No such file: {path}", code=Code.LOCAL)
        with open(path, "rb") as fh:
            return self._request("POST", "/images/",
                                 files={"image": (os.path.basename(path), fh)},
                                 data={"dataset": str(dataset_id)})

    def image_url(self, image_id: int) -> str:
        """A URL you can download this image from."""
        return self._get(f"/images/{image_id}/download-url/")["url"]

    # =======================================================================
    #  4. Labels
    # =======================================================================
    def add_box(self, image_id: int, class_id: int, x: float, y: float,
                w: float, h: float, extra: Optional[dict] = None) -> dict:
        """One YOLO-normalised box.

        x, y are the CENTRE of the box; all four numbers are fractions of the
        image between 0 and 1 — not pixels, not corners.
        """
        for n, v in (("x", x), ("y", y), ("w", w), ("h", h)):
            if not 0.0 <= float(v) <= 1.0:
                raise TrainoxError(
                    f"{n}={v} is outside 0..1.",
                    hint="Boxes are fractions of the image, not pixels. "
                         "x_center = (x1 + x2) / 2 / image_width",
                    code=Code.LOCAL)
        if w <= 0 or h <= 0:
            raise TrainoxError("Box width and height must be greater than 0.",
                               code=Code.LOCAL)
        return self._post("/labels/", {
            "image": image_id, "label": class_id, "x_center": x, "y_center": y,
            "width": w, "height": h, "extra": extra or {}})

    def labels_of(self, project_id: int, dataset_id: int,
                  image_ids: List[int]) -> Dict[str, List[dict]]:
        """Labels for many images in one request, grouped by image id.

        (The endpoint behind this is POST /labels/bulk/, whose name is a trap:
        it fetches in bulk, it does not create in bulk. There is no bulk
        create — boxes go in one at a time through add_box().)
        """
        return self._post("/labels/bulk/", {
            "project": project_id, "dataset": dataset_id,
            "image_ids": list(image_ids)}).get("results", {})

    # =======================================================================
    #  5. Models
    # =======================================================================
    def model_zoo(self, task: str = "both") -> List[dict]:
        """Built-in models available for auto-labelling.

        task is "auto_label" | "auto_segment" | "both".
        """
        return self._get("/model-zoo/", task=task).get("pipelines", [])

    def trained_models(self, project_id: Optional[int] = None) -> List[dict]:
        """Models you have trained. Pass a project id to narrow it.

        Newest first. Useful keys on each row:

            id                 what download_model() wants
            job_id             the run that produced it
            display_name       what the app calls it
            model_task         "detect" or "segment"
            map50              accuracy, or None if the run recorded none
            size_bytes
            status             "stored" | "expired"
            download_available False means the file is gone; the row remains
            exports            the files exported from this model, one per format: state, ready_until,
                               download_url. An exported file is not a model, so it has no row of its own here.
        """
        return self._list("/trained-models/",
                          **({"project": project_id} if project_id else {}))

    def latest_model(self, project_id: int) -> dict:
        """The newest model of a project that can still be downloaded.

        Raises instead of returning None, and the two reasons are told apart:
        a project that has never been trained needs train(); a project whose
        models have all expired needs train() too, but the user should know
        the difference — one is "you never did it", the other is "you did it
        and waited too long".
        """
        rows = self.trained_models(project_id)
        ready = [m for m in rows if m.get("download_available")]
        if ready:
            return ready[0]        # the server orders by -created_at
        if rows:
            raise TrainoxError(
                f"This project has {len(rows)} trained model(s), but the "
                "weights of every one have expired.",
                hint="Trained weights are kept for a limited time. Train "
                     "again to produce a file you can download.",
                code=Code.MODEL_EXPIRED)
        raise TrainoxError(
            "This project has no trained model yet.",
            hint="Run train() first, wait for it to succeed, then download.",
            code=Code.NO_MODEL_YET)

    def resolve_model(self, project_id: int, name_or_id) -> dict:
        """Turn what a person typed into one trained model of this project.

        Same idea as resolve_project, and the same reason: nobody remembers
        that their model is #31. They remember it is "the s one from Tuesday",
        which the display name says.

        Accepts an id, the display name, part of it, or "latest".
        """
        wanted = str(name_or_id or "").strip()
        rows = self.trained_models(project_id)
        if not rows:
            raise TrainoxError(
                "This project has no trained model yet.",
                hint="Train one first, then it can be used as a base or for "
                     "auto-labelling.", code=Code.NO_MODEL_YET)

        if not wanted or wanted.lower() in ("latest", "newest", "last"):
            return self.latest_model(project_id)

        if wanted.isdigit():
            hit = next((m for m in rows if str(m.get("id")) == wanted), None)
            if hit:
                return hit
            raise TrainoxError(
                f"This project has no model #{wanted}.",
                hint=self._model_menu(rows), code=Code.NOT_FOUND)

        def text(m):
            return f"{m.get('display_name') or ''} {m.get('name') or ''}".strip()

        low = wanted.casefold()
        exact = [m for m in rows if text(m).casefold() == low
                 or str(m.get("display_name", "")).casefold() == low]
        if len(exact) == 1:
            return exact[0]

        part = [m for m in rows if low in text(m).casefold()]
        if len(part) == 1:
            return part[0]
        if len(part) > 1:
            raise TrainoxError(
                f"'{wanted}' matches {len(part)} models in this project.",
                hint="Use the id: " + ", ".join(
                    f"{m.get('id')} = {m.get('display_name')}" for m in part[:6]),
                code=Code.AMBIGUOUS)

        raise TrainoxError(
            f"No model called '{wanted}' in this project.",
            hint=self._model_menu(rows), code=Code.NOT_FOUND)

    @staticmethod
    def _model_menu(rows: List[dict]) -> str:
        lines = ", ".join(
            f"{m.get('id')} = {m.get('display_name') or m.get('name')}"
            f"{'' if m.get('download_available') else ' (expired)'}"
            for m in rows[:6])
        return f"This project's models: {lines}"

    def model_download_url(self, artifact_id: int) -> dict:
        """A short-lived link to one model's weights file (.safetensors, legacy .pt, or exported .onnx).

        Returns {"url", "expires_in", "filename"}. Free — you already paid for
        the training run. The link points at storage, not at the API, and it
        stops working after `expires_in` seconds, so fetch it and use it; do
        not store it.
        """
        d = self._get(f"/billing/models/{artifact_id}/download/") or {}
        url = d.get("url", "")
        api_name = (d.get("filename") or "").strip()
        filename = api_name or _filename_from_url(url) or f"model_{artifact_id}.safetensors"
        return {"url": url,
                "expires_in": int(d.get("expires_in") or 0),
                "filename": filename}

    def download_model(self, artifact_id: int, save_to: str,
                       on_progress: Optional[Callable[[int, int], None]] = None
                       ) -> str:
        """Save a trained model to disk. Returns the path actually written.

        save_to may be a FOLDER or an explicit FILE path:

            download_model(31, ".")                             -> ./<server name>.safetensors
            download_model(31, "D:/models")                     -> D:/models/<server name>.safetensors
            download_model(31, "D:/models/dog.safetensors")     -> exactly that

        A directory target (such as `.` or an existing folder) preserves the
        server's filename from the download metadata or HTTP Content-Disposition
        header, so permissive `.safetensors` checkpoints keep their true suffix.

        on_progress(bytes_so_far, total_bytes) is called as it downloads;
        total is 0 when the storage service does not send a length.
        """
        link = self.model_download_url(artifact_id)
        if not link["url"]:
            raise TrainoxError(
                "The server did not return a download link for this model.",
                hint="Check trained_models() — the row may show "
                     "download_available=False.",
                code=Code.MODEL_UNAVAILABLE)
        explicit_file = _is_explicit_file_target(save_to, exists=os.path.isdir)
        dest = self._destination(save_to, link["filename"])
        _DOWNLOAD_CTX.dir_target = None if explicit_file else (os.path.dirname(dest) or ".")
        try:
            actual = self._download_to(link["url"], dest, on_progress=on_progress)
        finally:
            _DOWNLOAD_CTX.dir_target = None
        return actual or dest

    def download_model_sidecar(self, artifact_id: int, save_to: str) -> str:
        """V104.10 — save an EXPORTED model's sidecar JSON (class order, picture size, thresholds, the check against
        the original) next to the file. Returns the path written. Raises TrainoxError(code="no_sidecar") for a
        model that has none — a trained .safetensors checkpoint, which carries its own manifest and class names."""
        d = self._get(f"/billing/models/{int(artifact_id)}/download/", part="sidecar") or {}
        if not d.get("url"):
            raise TrainoxError("This model has no sidecar file.", code="no_sidecar",
                               hint="Only an exported model (ONNX …) has one.")
        dest = self._destination(save_to, d.get("filename") or f"model_{artifact_id}.sidecar.json")
        self._download_to(d["url"], dest)
        return dest
    @staticmethod
    def _destination(save_to: str, server_name: str) -> str:
        """Work out the file to write, and make sure its folder exists."""
        folder, name = _split_destination(save_to, server_name,
                                          exists=os.path.isdir)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            raise TrainoxError(
                f"Could not create the folder {folder}: {exc}",
                hint="Check the drive letter exists and that you may write "
                     "there. On Windows, do not leave a trailing backslash "
                     "inside quotes: \"D:\\models\\\" is read by the shell as "
                     "an escaped quote, not as a folder.",
                code=Code.LOCAL)
        return os.path.join(folder, name)

    def _download_to(self, url: str, dest: str,
                     on_progress: Optional[Callable[[int, int], None]] = None
                     ) -> Optional[str]:
        """Stream a URL to a file, writing beside it and renaming at the end.

        Writing straight to the destination means an interrupted download
        leaves a weights file that looks finished and loads as corrupt. Writing
        to `<dest>.part` and renaming only after the last byte means the file
        at `dest` either is not there or is whole.
        """
        # The key goes to the API host and nowhere else. A presigned storage
        # URL carries its own signature and has no business seeing the key.
        same_host = urlsplit(url).netloc == urlsplit(self.base_url).netloc
        headers = {"Authorization": f"Api-Key {self.api_key}"} if same_host else {}
        dir_target = getattr(_DOWNLOAD_CTX, "dir_target", None)
        part = dest + ".part"
        counter = {"got": 0, "total": 0, "started": 0}
        try:
            with requests.get(url, headers=headers, stream=True,
                              timeout=self.timeout) as r:
                r.raise_for_status()
                if dir_target:
                    cd_name = _filename_from_content_disposition(
                        r.headers.get("Content-Disposition", "")
                    )
                    if cd_name:
                        dest = os.path.join(dir_target, cd_name)
                        part = dest + ".part"
                counter["started"] = 1
                counter["total"] = int(r.headers.get("Content-Length") or 0)
                with open(part, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        counter["got"] += len(chunk)
                        if on_progress:
                            on_progress(counter["got"], counter["total"])
            if counter["total"] and counter["got"] < counter["total"]:
                raise TrainoxError(_stopped_early(counter),
                                   hint=_TRY_AGAIN, code=Code.UNREACHABLE)
            os.replace(part, dest)
            return dest
        except requests.RequestException as exc:
            # A connection that dies mid-file arrives here rather than at the
            # length check above, and the raw text of that exception is
            # "IncompleteRead(1000000 bytes read, 5000000 more expected)" —
            # true, and useless to the person reading it.
            #
            # The flag, not the byte count, decides which of the two messages
            # is right. Bytes are counted per delivered chunk, and a transfer
            # that dies inside the very first chunk has counted none of them
            # even though it plainly started.
            if counter["started"]:
                raise TrainoxError(_stopped_early(counter), hint=_TRY_AGAIN,
                                   code=Code.UNREACHABLE, detail=str(exc))
            raise TrainoxError("Could not start the download.",
                               hint="Check your connection and try again.",
                               code=Code.UNREACHABLE, detail=str(exc))
        except OSError as exc:
            raise TrainoxError(f"Could not write {dest}: {exc}",
                               hint="Check the folder exists and there is "
                                    "space on the drive.",
                               code=Code.LOCAL)
        finally:
            # Never leave a half-written file where a whole one belongs.
            if os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass

    # =======================================================================
    #  6. Money — always ask before you spend
    # =======================================================================
    def estimate(self, project_id: int, epochs: Optional[int] = None, variant: str = "fast",
                 task: str = "detect", imgsz: Optional[int] = None, arch: str = "",
                 lr0: Optional[float] = None,
                 allow_anatomical_flips: bool = False, **extra) -> Estimate:
        """What a training run would cost, and whether you can afford it.

        variant: fast|balanced|accurate (legacy aliases n|s|m|l|x accepted).
        arch: optional explicit architecture override (e.g. mobilenet_v3_large, convnext_tiny,
              scratch_cnn, unet2d, resnet34_unet).
        lr0: optional explicit initial learning rate in [1e-6, 0.05]; omit for the task default.
        Free, and a read-only key may ask. Always call this before train().
        """
        params: Dict[str, Any] = dict(task=task, **extra)
        if variant:
            params["model_variant"] = variant
        if epochs is not None:
            params["epochs"] = int(epochs)
        if imgsz is not None:
            params["imgsz"] = int(imgsz)
        v_lr0 = self._validate_lr0(lr0)
        if v_lr0 is not None:
            params["lr0"] = v_lr0
        if allow_anatomical_flips:
            params["allow_anatomical_flips"] = "1"
            params["allow_flips"] = "1"
        if arch:
            params["arch"] = arch
        d = self._get(f"/projects/{project_id}/train/estimate/", **params)
        im, est, bal = d.get("images", {}), d.get("est", {}), d.get("balance", {})
        active = d.get("active_job") or {}
        return Estimate(
            project_id=d.get("project_id", project_id),
            project_name=d.get("project_name", ""),
            ready=bool(d.get("ready")), reasons=list(d.get("reasons") or []),
            credits=int(est.get("hold_credits") or 0),
            gpu_minutes=float(est.get("gpu_minutes") or 0),
            images_total=int(im.get("total") or 0),
            images_labeled=int(im.get("labeled") or 0),
            classes=int(d.get("classes") or 0),
            can_afford=bool(bal.get("sufficient")),
            credits_available=int(bal.get("available_credits") or 0),
            active_job_id=int(active.get("id") or 0),
            billed_to=str(bal.get("billed_to") or "you"),
            allowance=d.get("allowance") if isinstance(d.get("allowance"), dict) else None,
            raw=d)

    train_estimate = estimate

    # =======================================================================
    #  6b. Deploy & Predict (v94) — run a trained model over many images
    # =======================================================================
    #: Files up to this size go through one multipart POST; bigger ones take
    #: a presigned PUT straight to storage, then finalize. Same validator on
    #: the server either way.
    PRESIGN_FROM_BYTES = 25 * 1024 * 1024
    PREDICT_OUTPUTS = ("results_json", "annotated_zip", "summary_csv")
    PREDICT_VIDEO_OUTPUTS = ("results_json", "annotated_video", "per_second_csv")

    @staticmethod
    def _predict_input(d: dict) -> PredictInput:
        return PredictInput(id=int(d.get("id") or 0), kind=str(d.get("kind") or ""),
                            status=str(d.get("status") or ""), filename=str(d.get("filename") or ""),
                            size_bytes=int(d.get("size_bytes") or 0),
                            image_count=int(d.get("image_count") or 0),
                            error=str(d.get("error") or ""),
                            expires_at=str(d.get("expires_at") or ""), raw=d)

    def upload_predict_input(self, project_id: int, path: str,
                             on_progress: Optional[Callable[[int, int], None]] = None
                             ) -> PredictInput:
        """Upload one image, a .zip of images, or a VIDEO to predict over. `write`.

        Returns the input once the server has READ it: for a zip that means
        the images were counted and a sample decoded, so `image_count` is the
        number the estimate and the hold will use; for a video it means the
        frame rate and frame count were read (`raw["fps"]`,
        `raw["frame_count"]`, `raw["duration_seconds"]`) and the first frame
        decoded. Nothing here spends credits and nothing joins a dataset —
        the file is scratch, kept for a day.
        """
        p = os.path.expanduser(str(path))
        if not os.path.isfile(p):
            raise TrainoxError(f"No such file: {p}", code=Code.LOCAL)
        size = os.path.getsize(p)
        name = os.path.basename(p)
        if size <= self.PRESIGN_FROM_BYTES:
            with open(p, "rb") as fh:
                d = self._request("POST", "/infer-inputs/",
                                  files={"file": (name, fh)},
                                  data={"project": str(int(project_id))})
            return self._predict_input(d or {})

        # Large: presign -> PUT to storage -> finalize.
        low = name.lower()
        ctype = ("application/zip" if low.endswith(".zip")
                 else "video/mp4" if low.endswith((".mp4", ".m4v", ".mov"))
                 else "video/webm" if low.endswith(".webm")
                 else "application/octet-stream")
        started = self._post("/infer-inputs/presign/",
                             {"project": int(project_id), "filename": name,
                              "content_type": ctype, "size_bytes": size}) or {}
        inp = started.get("input") or {}
        up = started.get("upload") or {}
        url = str(up.get("url") or "")
        if not url or not inp.get("id"):
            raise TrainoxError("The server did not hand out an upload URL.",
                               code=Code.SERVER_ERROR, detail=started)
        # The key goes to the API host and nowhere else; storage gets bytes.
        try:
            with open(p, "rb") as fh:
                r = requests.put(url, data=fh, headers=dict(up.get("headers") or {"Content-Type": ctype}),
                                 timeout=max(self.timeout, 900))
            r.raise_for_status()
        except requests.RequestException as exc:
            raise TrainoxError("The upload to storage failed.",
                               hint="Check your connection and try again; the "
                                    "upload slot stays valid for a day.",
                               code=Code.UNREACHABLE, detail=str(exc))
        # finalize pulls the object back from storage and probes it (a video
        # is decoded, a zip is sampled) BEFORE it answers, so on a slow link
        # it takes minutes: the first live video (40 MB, 2026-10-15) ran
        # past the 60 s default and the retries started it three times over.
        # Same budget as the PUT above.
        d = self._request("POST", f"/infer-inputs/{int(inp['id'])}/finalize/", json_body={},
                          timeout=max(self.timeout, 900)) or {}
        return self._predict_input(d)

    def predict_input(self, input_id: int) -> PredictInput:
        return self._predict_input(self._get(f"/infer-inputs/{int(input_id)}/") or {})

    def delete_predict_input(self, input_id: int) -> None:
        self._request("DELETE", f"/infer-inputs/{int(input_id)}/")

    @staticmethod
    def _source(dataset_id, input_id, whole_project) -> dict:
        picked = [x for x in (dataset_id, input_id, whole_project) if x]
        if len(picked) != 1:
            raise TrainoxError(
                "Say exactly one thing to predict over.",
                hint="Pass dataset_id=, or input_id= (from upload_predict_input), "
                     "or whole_project=True.",
                code=Code.SOURCE_REQUIRED)
        if dataset_id:
            return {"type": "dataset", "dataset_id": int(dataset_id)}
        if input_id:
            return {"type": "upload", "input_id": int(input_id)}
        return {"type": "project"}

    def predict_estimate(self, project_id: int, artifact_id: int, *,
                         dataset_id: int = 0, input_id: int = 0,
                         whole_project: bool = False, images: int = 0,
                         video_seconds: float = 0, fps: float = 0,
                         conf: float = 0.25, iou: float = 0.45, imgsz: int = 640,
                         classes: Optional[List[str]] = None,
                         frame_stride: int = 1,
                         outputs: Optional[List[str]] = None) -> PredictEstimate:
        """What a prediction run would HOLD, and whether it can start. Free.

        `images=N` with no source prices a hypothetical run before anything
        is uploaded; `video_seconds=S` (and `fps`, default 30) does the same
        for a video. A video is priced by its EFFECTIVE frames — every
        `frame_stride`-th one — and a frame costs what an image costs. The
        eventual charge is real GPU seconds; the hold is the ceiling on it.
        """
        params: Dict[str, Any] = {"artifact_id": int(artifact_id), "conf": conf,
                                  "iou": iou, "imgsz": imgsz}
        if dataset_id:
            params.update(source_type="dataset", dataset_id=int(dataset_id))
        elif input_id:
            params.update(source_type="upload", input_id=int(input_id))
        elif whole_project:
            params["source_type"] = "project"
        elif video_seconds:
            params["video_seconds"] = float(video_seconds)
            if fps:
                params["fps"] = float(fps)
        elif images:
            params["images"] = int(images)
        if classes:
            params["classes"] = ",".join(str(c) for c in classes)
        if int(frame_stride or 1) != 1:
            params["frame_stride"] = int(frame_stride)
        if outputs:
            params["outputs"] = ",".join(str(o) for o in outputs)
        d = self._get(f"/projects/{int(project_id)}/infer/estimate/", **params) or {}
        est, bal, model = d.get("est") or {}, d.get("balance") or {}, d.get("model") or {}
        active = d.get("active_job") or {}
        return PredictEstimate(
            project_id=int(d.get("project_id") or project_id),
            ready=bool(d.get("ready")),
            reasons=[str(r.get("detail") if isinstance(r, dict) else r) for r in (d.get("reasons") or [])],
            images=int(d.get("images_count") or 0),
            credits=int(est.get("hold_credits") or 0),
            gpu_seconds=int(est.get("gpu_seconds") or 0),
            can_afford=bool(bal.get("sufficient")),
            credits_available=int(bal.get("available_credits") or 0),
            model_name=str(model.get("display_name") or ""),
            model_task=str(model.get("model_task") or ""),
            source=str((d.get("source") or {}).get("label") or ""),
            active_job_id=int(active.get("id") or 0),
            previous_run=dict(d.get("previous_run") or {}), raw=d)

    def predict_batch(self, project_id: int, artifact_id: int, *,
                      dataset_id: int = 0, input_id: int = 0,
                      whole_project: bool = False, conf: float = 0.25,
                      iou: float = 0.45, imgsz: int = 640, max_det: int = 300,
                      classes: Optional[List[str]] = None,
                      outputs: Optional[List[str]] = None,
                      frame_stride: int = 1, run_again: bool = False,
                      idempotency_key: str = "") -> Job:
        """Run one of your models over a dataset, the whole project, or an
        upload (images, a zip, or a video). SPENDS CREDITS (held now,
        settled by real GPU seconds). `run`.

        For a video, `frame_stride=N` visits every Nth frame (1 = all) and
        `outputs` may name "json", "mp4" (the annotated video) and "csv"
        (counts per second); for images "zip" and "csv" mean the annotated
        pictures and the per-image counts. Returns the queued job.
        wait_for() it, then predict_results().

        v94 W5 — the same content + model + settings is refused while a run is
        active or its files still exist (TrainoxError code "already_predicted",
        whose detail carries previous_run); `run_again=True` pays for another.
        Every call sends an Idempotency-Key (a fresh one unless you pass
        yours), so the retry this client makes on a timeout cannot start a
        second job.
        """
        import uuid as _uuid

        key = idempotency_key or f"tx-{_uuid.uuid4().hex}"
        body: Dict[str, Any] = {
            "artifact_id": int(artifact_id),
            "source": self._source(dataset_id, input_id, whole_project),
            "conf": conf, "iou": iou, "imgsz": imgsz, "max_det": max_det,
        }
        if int(frame_stride or 1) != 1:
            body["frame_stride"] = int(frame_stride)
        if classes:
            body["classes"] = [str(c) for c in classes]
        if outputs:
            body["outputs"] = [str(o) for o in outputs]
        if run_again:
            body["run_again"] = True
        return self._job(self._post(f"/projects/{int(project_id)}/infer/start/", body,
                                    headers={"Idempotency-Key": key})["job"])

    def predict_runs(self, project_id: int = 0, artifact_id: int = 0, *,
                     limit: int = 50) -> List[dict]:
        """Your predict runs, newest first (optionally one project / one model). `read`.

        Each row: job_id, status, created_at, model_display_name, source_label, public_api
        (true for one picture through POST /detect/),
        counters (unit, attempted, processed, skipped, detections, per_class),
        files_available, files_expire_at, results (the API path) and app_url.
        Download a run's files with download_predict_outputs(job_id, folder).
        """
        params: Dict[str, Any] = {"limit": int(limit)}
        if project_id:
            params["project"] = int(project_id)
        if artifact_id:
            params["artifact"] = int(artifact_id)
        d = self._get("/predict-runs/", **params) or {}
        return list(d.get("results") or [])

    def detect(self, project_id: int, image: str = "", *, image_url: str = "",
               artifact_id: int = 0, conf: float = 0.25, iou: float = 0.45,
               imgsz: Optional[int] = None, max_det: int = 300, classes: Optional[List[str]] = None,
               annotated: bool = False, idempotency_key: Optional[str] = None) -> Job:
        """The PUBLIC API: one picture (a path, or a public `image_url`),
        priced FLAT per image, answered as a job. `run`, API keys only.

        When `imgsz` is omitted (`None`), the server uses the selected model's trained
        resolution (falling back to the task default only when unrecorded).
        """
        if bool(image) == bool(image_url):
            raise TrainoxError("Give exactly one of image= (a file) or image_url= (a public link).",
                               code=Code.SOURCE_REQUIRED)
        data: Dict[str, Any] = {"project": str(int(project_id)), "conf": str(conf), "iou": str(iou),
                                "max_det": str(int(max_det))}
        if imgsz is not None and int(imgsz) > 0:
            data["imgsz"] = str(int(imgsz))
        if artifact_id:
            data["model"] = str(int(artifact_id))
        if classes:
            data["classes"] = ",".join(str(c) for c in classes)
        data["outputs"] = "json,zip" if annotated else "json"
        # V101 F10 — one Idempotency-Key per call: a retry of THIS call is answered with its first job, never billed twice
        import uuid as _uuid

        headers = {"Idempotency-Key": idempotency_key or f"lib-detect-{_uuid.uuid4()}"}
        if image_url:
            data["image_url"] = str(image_url)
            d = self._request("POST", "/detect/", data=data, headers=headers)
        else:
            p = os.path.expanduser(str(image))
            if not os.path.isfile(p):
                raise TrainoxError(f"No such file: {p}", code=Code.LOCAL)
            with open(p, "rb") as fh:
                d = self._request("POST", "/detect/", files={"image": (os.path.basename(p), fh)}, data=data,
                                  headers=headers)
        d = d or {}
        job = self._job(self._get(f"/jobs/{int(d.get('job_id') or 0)}/") or {}) if d.get("job_id") else None
        if job is None:
            raise TrainoxError("The server did not answer with a job id.", code=Code.SERVER_ERROR, detail=d)
        job.raw["detect"] = d
        return job

    def detections(self, job_id: int) -> dict:
        """V101 F10 — a finished public detect job's detections, inline: {model_id, image: {w, h}, detections:
        [{class, class_id, confidence, box: {x, y, w, h} px, polygon?}]}. Raises NOT_FINISHED while it runs."""
        d = self._get(f"/jobs/{int(job_id)}/results/") or {}
        return {"model_id": d.get("model_id"), "image": d.get("image"), "detections": d.get("detections") or [],
                "research_use_only": bool(d.get("research_use_only", False))}

    def detect_info(self) -> dict:
        """What one detect call costs and allows: credits per picture / per call, rate, byte cap, results retention."""
        return self._get("/detect/info/")

    def predict_results(self, job_id: int) -> PredictResults:
        """The summary and fresh download links of a finished predict job.

        Raises NOT_FINISHED while it runs, JOB_FAILED if it did not succeed.
        Links are minted per call and expire in minutes — download promptly.
        """
        d = self._get(f"/jobs/{int(job_id)}/results/") or {}
        s = d.get("summary") or {}
        outs = [PredictOutput(kind=str(o.get("kind") or ""), filename=str(o.get("filename") or ""),
                              size_bytes=int(o.get("size_bytes") or 0), url=str(o.get("url") or ""),
                              status=str(o.get("status") or ""), expires_at=str(o.get("expires_at") or ""))
                for o in (d.get("outputs") or [])]
        return PredictResults(
            job_id=int(d.get("job_id") or job_id), status=str(d.get("status") or ""),
            images=int(s.get("images") or 0), detections=int(s.get("detections") or 0),
            per_class=dict(s.get("per_class") or {}), outputs=outs,
            gpu_seconds=float(d.get("gpu_seconds") or 0),
            expired=bool(d.get("expired")), next_action=str(d.get("next_action") or ""),
            research_use_only=bool(d.get("research_use_only", False)),
            video=dict((d.get("source") or {}).get("video") or {}), raw=d)

    def download_predict_outputs(self, job_id: int, folder: str,
                                 kinds: Optional[List[str]] = None,
                                 on_progress: Optional[Callable[[int, int], None]] = None
                                 ) -> List[str]:
        """Save a finished run's files into `folder`. Returns the paths.

        Named predict-<job>-<file> so two runs saved into one folder never
        overwrite each other.
        """
        res = self.predict_results(job_id)
        wanted = set(kinds or [o.kind for o in res.outputs])
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            raise TrainoxError(f"Could not create {folder}: {exc}", code=Code.LOCAL)
        saved: List[str] = []
        for o in res.outputs:
            if o.kind not in wanted:
                continue
            if not o.url:
                raise TrainoxError(
                    f"The {o.kind.replace('_', ' ')} of job #{job_id} is no longer stored.",
                    hint="Prediction outputs are kept for a limited time. "
                         "Run the prediction again.",
                    code=Code.NOT_AVAILABLE_YET)
            dest = os.path.join(folder, f"predict-{int(job_id)}-{_safe_filename(o.filename, o.kind)}")
            self._download_to(o.url, dest, on_progress=on_progress)
            saved.append(dest)
        return saved

    def predict_and_wait(self, project_id: int, artifact_id: int, *,
                         save_to: str = "", max_credits: Optional[int] = None,
                         poll_seconds: int = 5, timeout_seconds: int = 6 * 3600,
                         on_progress: Optional[Callable[[Job], None]] = None,
                         **source_and_params) -> PredictResults:
        """Estimate, refuse if over `max_credits`, start, wait, fetch results,
        and save the files when `save_to` is given. The whole task in one call."""
        est_keys = ("dataset_id", "input_id", "whole_project", "conf", "iou", "imgsz", "classes",
                    "frame_stride")
        est = self.predict_estimate(project_id, artifact_id,
                                    **{k: v for k, v in source_and_params.items() if k in est_keys})
        if max_credits is not None and est.credits > max_credits:
            raise TrainoxError(
                f"This run would hold {est.credits} credits; your ceiling is {max_credits}.",
                hint="Raise max_credits, or predict over fewer images.",
                code=Code.NO_CREDITS)
        job = self.predict_batch(project_id, artifact_id, **source_and_params)
        job = self.wait_for(job.id, poll_seconds=poll_seconds,
                            timeout_seconds=timeout_seconds, on_progress=on_progress)
        if not job.ok:
            raise TrainoxError(
                f"Prediction job #{job.id} {job.status}: {job.error or job.message}",
                hint="Nothing is charged for a run that produced no results.",
                code=Code.JOB_FAILED, detail=job.raw)
        res = self.predict_results(job.id)
        if save_to:
            self.download_predict_outputs(job.id, save_to)
        return res

    # =======================================================================
    #  7. The jobs that cost credits
    # =======================================================================
    # =======================================================================
    #  v96 — medical: terms, imports, series, evaluation report
    # =======================================================================
    @staticmethod
    def _medical_import(d: dict) -> "MedicalImport":
        return MedicalImport(id=int(d.get("id") or 0), project_id=int(d.get("project_id") or 0), kind=d.get("kind", ""),
                             status=d.get("status", ""), released=bool(d.get("released")), progress=d.get("progress") or {},
                             staged_count=int(d.get("staged_count") or 0), flagged_count=int(d.get("flagged_count") or 0),
                             series=d.get("series") or [], report_summary=d.get("report_summary") or {},
                             error_code=d.get("error_code"), error_message=d.get("error_message"),
                             next_actions=d.get("next_actions") or [], credits=d.get("credits") or {},
                             estimate=d.get("estimate") or {}, raw=d)

    def medical_config(self) -> dict:
        """What this server offers for medical imaging: modalities, installed import kinds, caps, the terms text."""
        return self._get("/medical/config/")

    def medical_terms(self, project_id: int) -> dict:
        """The de-identification terms and whether you accepted them for this project."""
        return self._get(f"/projects/{project_id}/consent/")

    def medical_terms_accept(self, project_id: int) -> dict:
        """Record that the pictures of this project are de-identified and yours to use (once per project)."""
        return self._post(f"/projects/{project_id}/consent/", {"confirm_deidentified": True},
                          headers={"X-Trainox-Client": "cli"})

    def medical_estimate(self, project_id: int, *, kind: str = "dicom", size_bytes: int = 0, source_items: int = 0,
                         window: str = "") -> dict:
        body = {"kind": kind, "size_bytes": int(size_bytes), "source_items": int(source_items)}
        if window:
            body["window"] = window
        return self._post(f"/projects/{project_id}/medical/imports/estimate/", body)

    def medical_import(self, project_id: int, path: str, *, kind: str = "dicom", dataset_id: Optional[int] = None,
                       window: str = "", windows: Optional[List[str]] = None, axis: str = "", labels_path: str = "",
                       class_map: Optional[Dict[str, str]] = None, stride_s: Optional[float] = None, every_n_frames: Optional[int] = None,
                       max_frames: Optional[int] = None, auto_release: bool = False, source_items: int = 0,
                       idempotency_key: Optional[str] = None, confirm_deidentified: bool = False,
                       input_key: Optional[str] = None) -> "MedicalImport":
        """Upload an archive and start its conversion.

        `confirm_deidentified=True` is mandatory for DICOM, NIfTI and whole-slide files, which carry patient
        data by construction. V102 P13.2 — it is NOT asked for a plain `video`, which any project may import:
        making somebody attest that their footage of a conveyor belt is de-identified teaches them to click
        past the one question that matters elsewhere.

        The server de-identifies every DICOM header by WHITELIST, converts to lossless PNG, and holds the
        pictures until `release_medical_import` (or `auto_release=True`)."""
        if not confirm_deidentified and kind != "video":
            raise TrainoxError("Say that the files are de-identified and yours to use: confirm_deidentified=True.",
                               hint="Every medical import needs the attestation; read client.medical_config()['consent']['terms'].",
                               code=Code.DEID_ATTESTATION_REQUIRED)
        if not input_key and not os.path.isfile(path):
            raise TrainoxError(f"No such file: {path}", code=Code.LOCAL)
        data = {"kind": kind, "auto_release": "true" if auto_release else "false"}
        if confirm_deidentified:
            data["confirm_deidentified"] = "true"
        if input_key:
            # V102 P3 — the large-file path: the bytes went to storage through medical_import_presign(); the server
            # takes the key instead of a multipart body
            data["input_key"] = str(input_key)
        if dataset_id:
            data["dataset_id"] = str(int(dataset_id))
        if window:
            data["window"] = window
        if windows:
            data["windows"] = ",".join(str(w) for w in windows)
        if axis:
            data["axis"] = axis
        if class_map:
            data["class_map"] = json.dumps(class_map)
        if stride_s:
            data["stride_s"] = str(float(stride_s))
        if every_n_frames:
            data["every_n_frames"] = str(int(every_n_frames))
        if max_frames:
            data["max_frames"] = str(int(max_frames))
        if source_items:
            data["source_items"] = str(int(source_items))
        headers = {"X-Trainox-Client": "cli"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        files = {} if input_key else {"file": (os.path.basename(path), open(path, "rb"))}
        if labels_path:
            if not os.path.isfile(labels_path):
                raise TrainoxError(f"No such file: {labels_path}", code=Code.LOCAL)
            files["labels"] = (os.path.basename(labels_path), open(labels_path, "rb"))
        try:
            d = self._request("POST", f"/projects/{project_id}/medical/imports/", data=data, files=files or None, headers=headers,
                              timeout=max(self.timeout, 3600))
        finally:
            for _n, (_fn, fh) in files.items():
                fh.close()
        return self._medical_import(d or {})

    def medical_imports(self, project_id: int, *, status: str = "", kind: str = "", page: int = 1, page_size: int = 25) -> List["MedicalImport"]:
        params: Dict[str, Any] = {"page": page, "page_size": page_size}
        if status:
            params["status"] = status
        if kind:
            params["kind"] = kind
        d = self._get(f"/projects/{project_id}/medical/imports/", **params) or {}
        return [self._medical_import(r) for r in d.get("results", [])]

    def medical_import_detail(self, project_id: int, import_id: int) -> "MedicalImport":
        return self._medical_import(self._get(f"/projects/{project_id}/medical/imports/{import_id}/") or {})

    def wait_for_medical_import(self, project_id: int, import_id: int, *, poll_seconds: int = 3,
                                timeout_seconds: int = 6 * 3600,
                                on_progress: Optional[Callable[["MedicalImport"], None]] = None) -> "MedicalImport":
        started, last = time.time(), None
        while True:
            m = self.medical_import_detail(project_id, import_id)
            if m.finished:
                if on_progress:
                    on_progress(m)
                return m
            stamp = (m.percent, m.progress.get("stage"), m.progress.get("seen"))
            if on_progress and stamp != last:
                on_progress(m)
                last = stamp
            if time.time() - started > timeout_seconds:
                raise TrainoxError(f"Medical import #{import_id} is still {m.status} after {timeout_seconds} s.", code=Code.TIMED_OUT)
            time.sleep(poll_seconds)

    def cancel_medical_import(self, project_id: int, import_id: int) -> "MedicalImport":
        return self._medical_import(self._post(f"/projects/{project_id}/medical/imports/{import_id}/cancel/") or {})

    def release_medical_import(self, project_id: int, import_id: int, *, include_flagged: bool = False,
                               idempotency_key: Optional[str] = None) -> dict:
        """Move the converted pictures into the dataset (series order). Idempotent."""
        headers = {"X-Trainox-Client": "cli"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return self._post(f"/projects/{project_id}/medical/imports/{import_id}/release/",
                          {"include_flagged": bool(include_flagged)}, headers=headers) or {}

    def medical_import_report(self, project_id: int, import_id: int) -> dict:
        """The de-identification report: profile, dropped-tag counts by group, rejects by masked name and code."""
        return self._get(f"/projects/{project_id}/medical/imports/{import_id}/report/") or {}

    def series(self, project_id: int, *, kind: str = "") -> List[dict]:
        params = {"kind": kind} if kind else {}
        d = self._get(f"/projects/{project_id}/series/", **params) or {}
        return d.get("results", [])

    def series_detail(self, project_id: int, series_id: int, *, page: int = 1, page_size: int = 100) -> dict:
        return self._get(f"/projects/{project_id}/series/{series_id}/", page=page, page_size=page_size) or {}

    def rename_series(self, project_id: int, series_id: int, label: str) -> dict:
        return self._request("PATCH", f"/projects/{project_id}/series/{series_id}/", json_body={"label": label}) or {}

    def move_series(self, project_id: int, series_id: int, dataset_id: int) -> dict:
        return self._request("PATCH", f"/projects/{project_id}/series/{series_id}/", json_body={"dataset": int(dataset_id)}) or {}

    def delete_series(self, project_id: int, series_id: int) -> dict:
        """Purge the series and every picture in it. Irreversible."""
        return self._request("DELETE", f"/projects/{project_id}/series/{series_id}/") or {}

    # ---- V102 P4 — the series' 3D surfaces: three planes, measurements in mm, its own label and review state ----
    def series_planes(self, project_id: int, series_id: int, force: bool = False) -> dict:
        """What the three-plane view can show. `force=True` also offers the reformatted planes when the
        quality rule says they are unreliable (V102.4.17); the verdict in `reformat` is unchanged and
        `reformat.forced` says they are only there because you asked."""
        params = {"force": 1} if force else {}
        return self._get(f"/projects/{int(project_id)}/series/{int(series_id)}/planes/", **params)

    def series_plane(self, project_id: int, series_id: int, plane: str, index: int, save_to: str = "", *,
                     window: str = "", level: Optional[float] = None, width: Optional[float] = None,
                     scale: bool = True, force: bool = False) -> dict:
        """One cut of one plane as a PNG. With `save_to` the bytes are written there; the answer always carries the
        plane, the index, the pixel size and the millimetres per pixel (from the response headers).

        `force=True` asks for a reformatted plane the quality rule refuses (V102.4.17). The picture it gives
        back is built from too few or too thick slices: it is for looking, not for measuring."""
        params: Dict[str, Any] = {"scale": "1" if scale else "0"}
        if force:
            params["force"] = "1"
        if window:
            params["window"] = window
        if level is not None:
            params["level"] = level
        if width is not None:
            params["width"] = width
        r = self._request("GET", f"/projects/{project_id}/series/{series_id}/planes/{plane}/{int(index)}/",
                          params=params, stream=True)
        data = r.content if hasattr(r, "content") else b""
        if save_to:
            with open(save_to, "wb") as fh:
                fh.write(data)
        head = getattr(r, "headers", {}) or {}
        return {"plane": plane, "index": int(index), "bytes": len(data),
                "saved_to": save_to or None, "position": head.get("X-Trainox-Plane", ""),
                "mm_per_pixel": head.get("X-Trainox-Mm-Per-Pixel", "")}

    def series_crosshair(self, project_id: int, series_id: int, plane: str, index: int, x: int, y: int) -> dict:
        """Where one point of one plane is in the other two, and which stored picture it belongs to."""
        return self._get(f"/projects/{project_id}/series/{series_id}/crosshair/",
                         plane=plane, index=int(index), x=int(x), y=int(y)) or {}

    def series_measurements(self, project_id: int, series_id: int, *, class_filter: str = "") -> dict:
        """Every label of the series in millimetres: area per slice and volume per class. Where the spacing is
        unknown the numbers are null and `missing` says what is not available — nothing is guessed."""
        params = {"class": class_filter} if class_filter else {}
        return self._get(f"/projects/{project_id}/series/{series_id}/measurements/", **params) or {}

    def series_findings(self, project_id: int, series_id: int) -> dict:
        """The series-level labels ("this series contains a lesion") and the series' own review state."""
        return self._get(f"/projects/{project_id}/series/{series_id}/findings/") or {}

    def set_series_finding(self, project_id: int, series_id: int, class_id: int, value=True, *, note: str = "") -> dict:
        """One answer for one class on the whole series; `value=None` removes it."""
        return self._post(f"/projects/{project_id}/series/{series_id}/findings/",
                          {"class_id": int(class_id), "value": value, "note": note}) or {}

    def set_series_review(self, project_id: int, series_id: int, status: str, *, comment: str = "") -> dict:
        """The series' own review state: needs_review, approved, rejected, or "" to clear it."""
        return self._post(f"/projects/{project_id}/series/{series_id}/review/",
                          {"status": status, "comment": comment}) or {}

    def propagate_masks(self, project_id: int, series_id: int, *, image_id: int, class_id: int,
                        direction: str = "both", slices: Optional[int] = None, stop_iou: Optional[float] = None,
                        idempotency_key: Optional[str] = None) -> dict:
        """V102 P4.2 — carry the mask on one slice to the adjacent ones (a job; costs no credits).

        The masks come back as SUGGESTIONS marked `propagated`: accept or reject each slice in the review queue.
        Nothing enters the dataset unapproved, and an unconfirmed mask is left out of every volume in millimetres."""
        body: Dict[str, Any] = {"image_id": int(image_id), "class_id": int(class_id), "direction": direction}
        if slices is not None:
            body["slices"] = int(slices)
        if stop_iou is not None:
            body["stop_iou"] = float(stop_iou)
        return self._post(f"/projects/{int(project_id)}/series/{int(series_id)}/propagate/", body,
                          headers=self._idem_headers(idempotency_key)) or {}

    # ---- V102 P13 — the same object through the frames of a clip ---------------------------------------------
    def tracks(self, project_id: int, series_id: int) -> dict:
        """Every track in one clip: which box is which object on which frame, and which were never drawn."""
        return self._get(f"/projects/{int(project_id)}/series/{int(series_id)}/tracks/") or {}

    def draw_keyframe(self, project_id: int, series_id: int, *, frame: Optional[int] = None,
                      image_id: Optional[int] = None, cls: str = "", box: Optional[Dict[str, float]] = None,
                      track_id: Optional[int] = None) -> dict:
        """Draw one object on one frame. Leave `track_id` out for a new object; pass it to say "this is the
        same one". Drawing again on a frame MOVES that object rather than adding a second copy."""
        body: Dict[str, Any] = {"class": cls, "box": dict(box or {})}
        if frame is not None:
            body["frame"] = int(frame)
        if image_id is not None:
            body["image_id"] = int(image_id)
        if track_id is not None:
            body["track_id"] = int(track_id)
        return self._post(f"/projects/{int(project_id)}/series/{int(series_id)}/tracks/", body) or {}

    def fill_track(self, project_id: int, series_id: int, track_id: int) -> dict:
        """Fill the frames between this track's keyframes with the straight line between them.

        Every filled box is marked as a guess. The answer's `needs_a_look` names the gaps where the object
        moved further than its own width, which are the only ones worth opening."""
        return self._post(
            f"/projects/{int(project_id)}/series/{int(series_id)}/tracks/{int(track_id)}/fill/", {}) or {}

    def clear_track(self, project_id: int, series_id: int, track_id: int, *,
                    guesses_only: bool = False) -> dict:
        """Remove a track, or only the boxes nobody drew."""
        return self._post(f"/projects/{int(project_id)}/series/{int(series_id)}/tracks/{int(track_id)}/clear/",
                          {"guesses_only": bool(guesses_only)}) or {}

    def predicted_tracks(self, job_id: int, *, iou: Optional[float] = None,
                         skip: Optional[int] = None) -> dict:
        """What a finished VIDEO prediction saw: objects followed across frames, and a count per frame.

        Computed on the way out from the run's own detections, never stored — the answer depends on `iou`
        and `skip`, which you move until it looks right. Nothing here is a label."""
        params: Dict[str, Any] = {}
        if iou is not None:
            params["iou"] = float(iou)
        if skip is not None:
            params["skip"] = int(skip)
        return self._get(f"/jobs/{int(job_id)}/tracks/", **params) or {}

    def download_tracks(self, project_id: int, series_id: int, save_to: str, *,
                        guesses: bool = True) -> dict:
        """The clip as per-frame YOLO plus the tracks JSON, in a zip."""
        r = self._request("GET", f"/projects/{int(project_id)}/series/{int(series_id)}/tracks/export/",
                          params=None if guesses else {"guesses": 0}, stream=True)
        data = r.content if hasattr(r, "content") else b""
        with open(save_to, "wb") as fh:
            fh.write(data)
        return {"saved_to": save_to, "bytes": len(data),
                "frames": int(r.headers.get("X-Trainox-Frames") or 0),
                "tracks": int(r.headers.get("X-Trainox-Tracks") or 0),
                "boxes": int(r.headers.get("X-Trainox-Boxes") or 0)}

    # ---- V102 P7.2 — the image-level class label (task classification) -----------------------------------
    def set_image_class(self, image_id: int, class_id=None) -> dict:
        """Set (or clear, with None) the ONE class a picture carries for a classification run."""
        return self._post(f"/images/{int(image_id)}/class-label/",
                          {"class": (int(class_id) if class_id is not None else None)}) or {}

    # ---- V102 P5 — several people read the same pictures blind, then the disagreement is measured ---------
    def reader_sets(self, project_id: int) -> dict:
        """This project's reader sets, each with its readers and their progress."""
        return self._get(f"/projects/{int(project_id)}/readers/sets/") or {}

    def create_reader_set(self, project_id: int, name: str, dataset, readers, *,
                          image_ids=None, count: Optional[int] = None) -> dict:
        """Create one: 2-5 member user ids read the SAME pictures of one dataset without seeing each other.

        The picture list is frozen at creation (an agreement number over a drifting set compares nobody with
        anybody): an explicit `image_ids` list, a random sample of `count`, or the whole dataset."""
        body: Dict[str, Any] = {"name": str(name), "dataset": int(dataset),
                                "readers": [int(r) for r in readers]}
        if image_ids is not None:
            body["image_ids"] = [int(i) for i in image_ids]
        if count is not None:
            body["count"] = int(count)
        return self._post(f"/projects/{int(project_id)}/readers/sets/", body) or {}

    def reader_set(self, project_id: int, set_id: int) -> dict:
        """One set: status, per-reader progress, and (when you hold a seat) your assignment and its terms."""
        return self._get(f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/") or {}

    def open_reader_set(self, project_id: int, set_id: int) -> dict:
        """Your way in: a fresh saved-list token, your assignment id and the studio link."""
        return self._post(f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/open/", {}) or {}

    def close_reader_set(self, project_id: int, set_id: int) -> dict:
        """End the blind phase: labels freeze, the report becomes readable."""
        return self._post(f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/close/", {}) or {}

    def reader_report(self, project_id: int, set_id: int) -> dict:
        """The agreement report: kappa with its plain words, per-pair box/mask stats, reader bias, and the
        disagreement ranking adjudication starts from. 409 `set_still_open` until the set is closed."""
        return self._get(f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/report/") or {}

    def reader_report_csv(self, project_id: int, set_id: int, save_to: str) -> dict:
        """The disagreement ranking as CSV (comment lines name the formulas, and RUO where it applies)."""
        r = self._request("GET", f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/report/",
                          params={"as": "csv"}, stream=True)
        data = r.content if hasattr(r, "content") else b""
        with open(save_to, "wb") as fh:
            fh.write(data)
        return {"saved_to": save_to, "bytes": len(data)}

    def my_reader_assignments(self, project_id: int) -> dict:
        """Your seats in this project — where you still have reading to do."""
        return self._get(f"/projects/{int(project_id)}/readers/assignments/mine/") or {}

    def reader_consent(self, project_id: int, assignment_id: int) -> dict:
        """Accept the research-use terms for YOUR seat (a medical project gates labelling on this)."""
        return self._post(f"/projects/{int(project_id)}/readers/assignments/{int(assignment_id)}/consent/",
                          {}) or {}

    def reader_done(self, project_id: int, assignment_id: int, image_id: int, *, done: bool = True) -> dict:
        """Tick (or untick) one picture as finished on YOUR seat. A picture with no finding is finishable."""
        return self._post(f"/projects/{int(project_id)}/readers/assignments/{int(assignment_id)}/done/",
                          {"image_id": int(image_id), "done": bool(done)}) or {}

    def reader_labels(self, assignment_id: int, *, image_id: Optional[int] = None) -> list:
        """YOUR blind labels on one seat (optionally one picture) — the same shape /labels/ answers."""
        params: Dict[str, Any] = {"assignment": int(assignment_id)}
        if image_id is not None:
            params["image"] = int(image_id)
        return self._get("/reader-labels/", **params) or []

    def add_reader_label(self, assignment_id: int, image_id: int, class_id: int,
                         x_center: float, y_center: float, width: float, height: float,
                         *, extra: Optional[dict] = None) -> dict:
        """One blind box on YOUR seat. It lives in its own table: training and export never see it."""
        return self._post("/reader-labels/", {
            "assignment": int(assignment_id), "image": int(image_id), "label": int(class_id),
            "x_center": float(x_center), "y_center": float(y_center),
            "width": float(width), "height": float(height), "extra": dict(extra or {})}) or {}

    def delete_reader_label(self, label_id: int) -> dict:
        """Remove one of YOUR blind boxes (another reader's id answers like a missing one)."""
        self._request("DELETE", f"/reader-labels/{int(label_id)}/")
        return {"deleted": int(label_id)}

    def update_reader_label(self, label_id: int, **fields) -> dict:
        """Move or re-class one of YOUR blind boxes (`label`, `x_center`, `y_center`, `width`, `height`)."""
        return self._request("PATCH", f"/reader-labels/{int(label_id)}/", json_body=dict(fields)) or {}

    def reader_labels_bulk(self, assignment_id: int, image_ids) -> dict:
        """YOUR labels of many pictures in one request: {"results": {"<image id>": [...]}}."""
        return self._post("/reader-labels/bulk/", {
            "assignment": int(assignment_id), "image_ids": [int(i) for i in image_ids]}) or {}

    def add_reader_labels(self, assignment_id: int, image_id: int, labels) -> dict:
        """Many blind labels of ONE picture in one request (each: label, x_center, y_center, width, height, extra?)."""
        return self._post("/reader-labels/bulk-create/", {
            "assignment": int(assignment_id), "image": int(image_id), "labels": list(labels)}) or {}

    def relabel_reader_labels(self, assignment_id: int, label_ids, to_class: int) -> dict:
        """Rename the class of many of YOUR blind labels in one request."""
        return self._post("/reader-labels/bulk-relabel/", {
            "assignment": int(assignment_id), "label_ids": [int(i) for i in label_ids],
            "to_class": int(to_class)}) or {}

    def reader_set_image(self, project_id: int, set_id: int, image_id: int) -> dict:
        """One picture of a CLOSED set, every reader's boxes side by side — what adjudication looks at."""
        return self._get(f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/image/{int(image_id)}/") or {}

    def reader_adjudicate(self, project_id: int, set_id: int, image_id: int, *,
                          from_reader: Optional[int] = None, waive: bool = False) -> dict:
        """Resolve one picture: copy reader N's labels as the picture's gold labels, or waive it.

        Gold labels are ORDINARY labels (replacing the picture's current ones), so training, export and the
        studios already understand them. When no disagreement is left the set becomes `done`."""
        body: Dict[str, Any] = {"image_id": int(image_id)}
        if waive:
            body["waive"] = True
        else:
            body["from_reader"] = int(from_reader or 0)
        return self._post(f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/adjudicate/", body) or {}

    def reader_promote_test(self, project_id: int, set_id: int, dataset, *, confirm: bool = False) -> dict:
        """Move the set's (now gold) pictures into a split — with the same held-out confirm a bulk move has."""
        body: Dict[str, Any] = {"dataset": int(dataset)}
        if confirm:
            body["confirm"] = True
        return self._post(f"/projects/{int(project_id)}/readers/sets/{int(set_id)}/promote-test/", body) or {}

    # ---- V102 P12 — a worker on your own machine ----------------------------------------------------------
    def worker_tokens(self) -> dict:
        """Your worker tokens, with what each machine is doing. Never the secrets — there are none stored."""
        return self._get("/worker-tokens/") or {}

    def create_worker_token(self, name: str, *, worker_id: str = "", tier: str = "", for_user: Any = "") -> dict:
        """Mint one — STAFF ONLY since V120 (a plain account is refused with `worker_token_staff_only`). The
        secret is in `token` of THIS answer and is never obtainable again. `for_user` (an account id or e-mail)
        and `worker_id` are required.

        It is not reachable with an API key, deliberately: creating a credential with a credential is how
        one leaked key becomes a permanent foothold. Log in (`trainox login`) to mint one."""
        body: Dict[str, Any] = {"name": name}
        if for_user not in ("", None):
            body["for_user"] = for_user
        if worker_id:
            body["worker_id"] = worker_id
        if tier:
            body["tier"] = tier
        return self._post("/worker-tokens/", body) or {}

    def revoke_worker_token(self, token_id: int) -> dict:
        """Stop it now. A worker holding it is refused on its next frame."""
        return self._post(f"/worker-tokens/{int(token_id)}/revoke/", {}) or {}

    # ---- V102 P11 — picture vectors: search, look-alikes, a diverse sample ------------------------------------
    def embedding_models(self) -> dict:
        """The embedding model this server uses, what a vector costs to store, and whose licence it is under."""
        return self._get("/embedding-models/") or {}

    def embeddings(self, project_id: int, *, dataset: Optional[int] = None) -> dict:
        """How much of a project is embedded, and the job doing it if one is running.

        `dataset` narrows every number to one dataset (V102.11.7): the four questions below all take it, and
        a coverage figure counted over a different set from the one that will be searched is worse than none."""
        params: Dict[str, Any] = {}
        if dataset is not None:
            params["dataset"] = int(dataset)
        return self._get(f"/projects/{int(project_id)}/embeddings/", **params) or {}

    def embed_project(self, project_id: int, *, dataset: Optional[int] = None,
                      idempotency_key: Optional[str] = None) -> dict:
        """Compute a vector for every picture that has none (a job; costs no credits).

        Incremental by construction: the worker only ever sees the pictures with no vector, so running this
        again after an upload does the new pictures and nothing else."""
        body: Dict[str, Any] = {}
        if dataset is not None:
            body["dataset"] = int(dataset)
        return self._post(f"/projects/{int(project_id)}/embeddings/", body,
                          headers=self._idem_headers(idempotency_key)) or {}

    def search_images(self, project_id: int, *, text: str = "", like: Optional[int] = None,
                      limit: int = 50, relative: Optional[float] = None,
                      dataset: Optional[int] = None) -> dict:
        """Find pictures like a description, or like another picture.

        A description has to be turned into a vector by the same model, which only a worker can do: the first
        time a phrase is used the answer is `{"pending": true, "job": …}` and every time after is instant.

        `relative` is the cut that decides how much comes back: a result must score at least that fraction of
        the best one. The default (0.85) is measured; 0.75 widens it to the long tail and 0 returns the raw
        ranking. A score is only comparable with others from the SAME query, which is why the cut is relative
        and not a number of your own choosing."""
        params: Dict[str, Any] = {"limit": int(limit)}
        if relative is not None:
            params["relative"] = float(relative)
        if text:
            params["text"] = text
        if like is not None:
            params["like"] = int(like)
        if dataset is not None:
            params["dataset"] = int(dataset)
        return self._get(f"/projects/{int(project_id)}/images/search/", **params) or {}

    def duplicate_images(self, project_id: int, *, threshold: Optional[float] = None,
                         dataset: Optional[int] = None) -> dict:
        """Groups of pictures the model cannot tell apart — what to look at before splitting."""
        params: Dict[str, Any] = {}
        if threshold is not None:
            params["threshold"] = float(threshold)
        if dataset is not None:
            params["dataset"] = int(dataset)
        return self._get(f"/projects/{int(project_id)}/images/duplicates/", **params) or {}

    def diverse_images(self, project_id: int, *, n: int = 50, unlabeled: bool = False,
                       dataset: Optional[int] = None) -> dict:
        """The n pictures least like each other: the ones to label first."""
        params: Dict[str, Any] = {"n": int(n)}
        if unlabeled:
            params["unlabeled"] = 1
        if dataset is not None:
            params["dataset"] = int(dataset)
        return self._get(f"/projects/{int(project_id)}/images/diverse/", **params) or {}

    # ---- V130A — permissive capabilities catalog & per-artifact rights / attribution -------------------------
    def model_capabilities(self, task: Optional[str] = None) -> dict:
        """Approved 100% permissive model families, tiers, licenses, pretraining posture, and rights matrix.

        Pass `task` (e.g. 'detect', 'segment', 'classification', 'segmentation-medical') to filter to one capability.
        """
        params: Dict[str, Any] = {}
        if task:
            params["task"] = str(task).strip().lower()
        return self._get("/models/capabilities/", **params) or {}

    def model_rights(self, model_id: int, *, include_ort_web: bool = False) -> dict:
        """Truthful rights record, deterministic LICENSE_NOTICE.txt, third-party SPDX texts, and export license block
        for one trained model artifact."""
        params: Dict[str, Any] = {}
        if include_ort_web:
            params["include_ort_web"] = 1
        return self._get(f"/trained-models/{int(model_id)}/rights/", **params) or {}

    # ---- V102 P9 — exporting a model to a deployment format --------------------------------------------------
    def export_formats(self) -> dict:
        """Every deployment format this server offers, what each one needs installed on a worker, the licence of
        each runtime, and the warnings that belong to it (a TensorRT engine is built for ONE card)."""
        return self._get("/trained-models/exports/formats/") or {}

    def model_exports(self, artifact_id: int) -> dict:
        """The exports of one trained model: their jobs, their sanity numbers, and the file each one produced."""
        return self._get(f"/trained-models/{int(artifact_id)}/exports/") or {}

    def export_model(self, artifact_id: int, *, fmt: str = "onnx", imgsz: Optional[int] = None,
                     half: bool = False, opset: Optional[int] = None,
                     profile: str = "standard_onnx",
                     idempotency_key: Optional[str] = None) -> dict:
        """Convert a trained permissive .safetensors model (all 4 tasks: detect, segment, classification,
        segmentation-medical RUO) to ONNX (a job; costs no credits).

        profile: "standard_onnx" (default desktop/server ONNX opset 17) or "phone_pwa" (<10 MB compact
        mobile/browser ONNX on phone-eligible models: D-FINE-Nano and MobileNetV3-Large only; refused with
        409 export_profile_not_eligible on Mask R-CNN v2, ConvNeXt-Tiny, and medical RUO models).

        When this exact export (same format, profile, size, half, opset and preprocessing) already exists and
        has not expired, the answer is that file: `reused` is True, there is no new job, and nothing counts
        against a limit. The limits are per person and stop abuse only: TrainoxError(code="export_active_limit")
        and code="export_daily_limit". A file is kept for `ready_for_hours`; `model_exports()` gives each row's
        `ready_until` / `expired`.

        Only the formats `export_formats()["offered"]` lists can be exported; any other is refused with
        TrainoxError(code="export_format_unavailable") before a job exists. The worker verifies PyTorch vs
        onnxruntime parity before storing the file, and delivers sidecar.json (`trainox-export-sidecar/2`) with
        class names, preprocessing contract, thresholds, and LICENSE_NOTICE.txt / THIRD_PARTY_LICENSES.txt."""
        body: Dict[str, Any] = {"format": str(fmt)}
        if profile and str(profile).strip().lower() != "standard_onnx":
            body["profile"] = str(profile).strip().lower()
        if imgsz is not None:
            body["imgsz"] = int(imgsz)
        if opset is not None:
            body["opset"] = int(opset)
        if half:
            body["half"] = True
        return self._post(f"/trained-models/{int(artifact_id)}/exports/", body,
                          headers=self._idem_headers(idempotency_key)) or {}

    # ---- V102 P6 — the reproducibility pack and the dataset datasheet ----------------------------------------
    def model_pack(self, artifact_id: int) -> dict:
        """The reproducibility pack of a trained model: the dataset version and its hashes, the split and its
        fingerprint, the training config and why it ended, the metrics, a Methods paragraph, a citation, and a
        content hash over all of it. The same model always gives the same document."""
        return self._get(f"/trained-models/{int(artifact_id)}/pack/") or {}

    def download_model_pack(self, artifact_id: int, save_to: str) -> dict:
        """The pack as a zip (pack.json, methods.md, citation.bib, README.md, and the version's datasheet)."""
        r = self._request("GET", f"/trained-models/{int(artifact_id)}/pack/", params={"as": "zip"}, stream=True)
        data = r.content if hasattr(r, "content") else b""
        with open(save_to, "wb") as fh:
            fh.write(data)
        head = getattr(r, "headers", {}) or {}
        return {"saved_to": save_to, "bytes": len(data), "pack_id": head.get("X-Trainox-Pack-Id", ""),
                "content_hash": head.get("X-Trainox-Content-Hash", "")}

    def verify_model_pack(self, artifact_id: int, pack: Optional[Dict[str, Any]] = None) -> dict:
        """Does a pack still match the server? Without a document it recomputes from the stored state (a changed
        label shows up as a recomputed-hash mismatch); with one it compares that document field by field."""
        if pack is None:
            return self._get(f"/trained-models/{int(artifact_id)}/pack/verify/") or {}
        return self._post(f"/trained-models/{int(artifact_id)}/pack/verify/", {"pack": pack}) or {}

    def datasheet(self, project_id: int, version_id: int, *, fmt: str = "json"):
        """The datasheet of a dataset version: json (dict) or md (text)."""
        if fmt == "json":
            return self._get(f"/projects/{int(project_id)}/versions/{int(version_id)}/datasheet/") or {}
        r = self._request("GET", f"/projects/{int(project_id)}/versions/{int(version_id)}/datasheet/",
                          params={"as": "md"}, stream=True)
        return r.text

    def set_version_provenance(self, project_id: int, version_id: int, **fields) -> dict:
        """The owner-entered datasheet fields: source, source_url, licence, licence_url, collected, consent_basis,
        contact, intended_use, not_for, citation. What is not sent stays; "" clears a field."""
        return self._post(f"/projects/{int(project_id)}/versions/{int(version_id)}/provenance/",
                          {"provenance": fields}) or {}

    def export_coco(self, project_id: int, split: str = "all", *, out_path: Optional[str] = None) -> dict:
        """The inline COCO export with provenance (GET …/export-coco/?split=).

        When `out_path` is provided, writes UTF-8 JSON to disk and still returns the parsed COCO dict.
        """
        eff_split = (split or "all").strip() or "all"
        r = self._request("GET", f"/projects/{int(project_id)}/export-coco/", params={"split": eff_split}, stream=True)
        doc = r.json()
        if out_path:
            target = os.path.expanduser(str(out_path))
            parent = os.path.dirname(os.path.abspath(target))
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(target, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
        return doc

    def import_coco(self, project_id: int, document: dict, *, mode: str = "merge") -> dict:
        """Put a COCO document's annotations back onto this project's pictures (merge | replace)."""
        return self._post(f"/projects/{project_id}/import-coco/", {"document": document, "mode": mode}) or {}

    def evaluation(self, artifact_id: int, *, fmt: str = "json"):
        """The held-out evaluation report of a trained model: fmt json (dict) | csv | citation (text). Research use only."""
        if fmt == "json":
            return self._get(f"/trained-models/{artifact_id}/evaluation/", **{"as": "json"})
        r = self._request("GET", f"/trained-models/{artifact_id}/evaluation/", params={"as": fmt}, stream=True)
        return r.text

    def model_thresholds(self, artifact_id: int) -> dict:
        """V102 P8 — the per-class prediction thresholds of a trained model: stored, suggested (F1-optimal
        from the measured test curves), the rule sentence and the class list."""
        return self._get(f"/trained-models/{artifact_id}/thresholds/") or {}

    def set_model_thresholds(self, artifact_id: int, thresholds: Optional[Dict[str, float]] = None, *,
                             apply_suggested: bool = False, clear: bool = False) -> dict:
        # V109 A: a class with no test objects has no suggested threshold, so apply_suggested skips it; the answer of
        # model_thresholds() carries `reliability` (too few test pictures -> a warning with the server's minimum)
        """V102 P8 — store per-class thresholds on the model (Predict and the public detect apply them),
        apply the F1-optimal suggestions in one move, or clear what is stored."""
        if apply_suggested:
            body: Dict[str, Any] = {"apply_suggested": True}
        elif clear:
            body = {"thresholds": None}
        else:
            body = {"thresholds": dict(thresholds or {})}
        return self._post(f"/trained-models/{artifact_id}/thresholds/", body) or {}

    def open_model_errors(self, artifact_id: int, class_name: str, kind: str) -> dict:
        """V102 P8 — the pictures a model got wrong on the test split, as a saved list: kind fp (false
        alarm) | fn (miss) | loc (loose match). Returns the filter token and the gallery link."""
        return self._post(f"/trained-models/{artifact_id}/errors/open/", {"class": class_name, "kind": kind}) or {}

    # ---- V102 P10 — connected data sources (a bucket, a PACS), read-only ----

    def data_sources(self, project_id: int) -> dict:
        """The project's connected data sources — hints only, never a secret in any shape."""
        return self._get(f"/projects/{project_id}/sources/") or {}

    def create_data_source(self, project_id: int, *, kind: str, name: str,
                           config: Dict[str, Any], credentials: Dict[str, str]) -> dict:
        """Connect a source (kind s3 | dicomweb). The credentials are sealed at rest server-side and are
        never answered back; pass them from an environment variable, never from a command line."""
        return self._post(f"/projects/{project_id}/sources/",
                          {"kind": kind, "name": name, "config": config, "credentials": credentials}) or {}

    def test_data_source(self, project_id: int, source_id: int) -> dict:
        """One real read-only call: can Trainox see the bucket / the PACS?"""
        return self._post(f"/projects/{project_id}/sources/{source_id}/test/", {}) or {}

    def browse_data_source(self, project_id: int, source_id: int, **params) -> dict:
        """s3: objects under the prefix (under=, after=, limit=); dicomweb: study= for its series, else studies."""
        return self._get(f"/projects/{project_id}/sources/{source_id}/browse/", **params) or {}

    def recheck_data_source(self, project_id: int, source_id: int) -> dict:
        """What is NEW since the last look (and this look is remembered)."""
        return self._post(f"/projects/{project_id}/sources/{source_id}/recheck/", {}) or {}

    def import_from_source(self, project_id: int, source_id: int, *, dataset_id: Optional[int] = None,
                           keys: Optional[List[str]] = None, study_uid: str = "", series_uid: str = "",
                           import_as: str = "auto", auto_release: bool = False,
                           confirm_deidentified: bool = False,
                           idempotency_key: Optional[str] = None) -> dict:
        """Fetch a selection (bucket keys, or one PACS series) and hand it to the existing importer.

        dataset_id is optional for `import_as='dataset_zip'` (or `auto` with a single `.zip`) and on
        0-dataset projects (which auto-create default train/val/test splits).
        """
        body: Dict[str, Any] = {}
        if dataset_id:
            body["dataset_id"] = int(dataset_id)
        if import_as:
            body["import_as"] = str(import_as)
        if keys:
            body["keys"] = list(keys)
        if study_uid:
            body.update({"study_uid": study_uid, "series_uid": series_uid})
        if auto_release:
            body["auto_release"] = True
        if confirm_deidentified:
            body["confirm_deidentified"] = True
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._post(f"/projects/{project_id}/sources/{source_id}/import/", body, headers=headers) or {}

    def revoke_data_source(self, project_id: int, source_id: int) -> dict:
        """Cut a source off; the row and its import history stay."""
        return self._post(f"/projects/{project_id}/sources/{source_id}/revoke/", {}) or {}

    def runs_on(self, project_id: int) -> dict:
        """V102 P12.2 — where this project's GPU work runs, with the owner's machines as one sentence."""
        return self._get(f"/projects/{project_id}/runs-on/") or {}

    def set_runs_on(self, project_id: int, runs_on: str) -> dict:
        """Pin the project's GPU work to the owner's own workers ("own_worker") or back to the
        platform fleet ("platform"). Owner only; binds at lease time."""
        return self._post(f"/projects/{project_id}/runs-on/", {"runs_on": runs_on}) or {}

    def train(self, project_id: int, epochs: Optional[int] = None, variant: str = "fast",
              task: str = "detect", imgsz: Optional[int] = None, arch: str = "",
              lr0: Optional[float] = None,
              base_artifact_id: int = 0, acknowledged_warnings: Optional[List[str]] = None,
              idempotency_key: Optional[str] = None, allow_anatomical_flips: bool = False, **extra) -> Job:
        """Start a training run. SPENDS CREDITS. Needs a `run` key.

        epochs   1-300      variant  fast|balanced|accurate (aliases: n|s|m|l|x)
        imgsz    task-aware (64-384 classification, 64-512 segmentation-medical, 320-1280 detect/segment)
        lr0      optional initial learning rate in [1e-6, 0.05] (omit for the task cold-start / fine-tune default)
        task     detect (D-FINE Apache-2.0) | segment (Mask R-CNN v2 BSD-3-Clause) |
                 classification (MobileNetV3-Large / ConvNeXt-Tiny BSD-3-Clause / scratch_cnn MIT) |
                 segmentation-medical (UNet2D MIT default / ResNet34-UNet BSD-3-Clause for 2.5D, RUO)
        arch     optional explicit architecture override (e.g. mobilenet_v3_large, convnext_tiny,
                 scratch_cnn, unet2d, resnet34_unet)
        base_artifact_id    continue from one of your own permissive .safetensors models
                            (pre-cutover legacy .pt models return 409 legacy_ultralytics_retired)

        Task boundaries (HTTP 409 `task_mismatch`, 0 credits held, 0 jobs created):
          - Whole-image classification projects (`task_type="classification"`, general or medical) allow ONLY `task="classification"`.
          - Non-classification medical projects (`modality != "general"`, e.g. `radiology`, `pathology`, `dermatology`) allow `detect`, `segment`, and `segmentation-medical` subject to data readiness (`Outlines` requires masks; `Medical volumes` requires `Series` rows; `classification` requires `meta.class_label_id`). Omitted `task` defaults to `segmentation-medical` when `Series` rows exist, else `detect`. All medical models keep RUO, flips-off default, and block `phone_pwa` (`409 export_profile_not_eligible`).
          - Non-classification general projects allow `detect` and `segment` (and `classification` only if images carry `meta.class_label_id`) and refuse `segmentation-medical`.

        V102.14.8 — pass `include_rejected=True` to train on the pictures of Rejected series too, for
        THIS run only; the decision is recorded on the job and on the version the run freezes.

        V101 — pass through **extra: patience=0..300 (default 30; 0 = never stop early), augment="none|light|
        standard|strong|custom" (+ augment_custom={...}), preprocess={"resize": "fit", "grayscale": True, ...} or
        "resize=fit,grayscale", dataset_version_id=<id>. Out-of-range values are refused (400), never adjusted.
        V113 — preprocess={"auto_contrast": "off" | "channel" | "luminance"}; the old True / False still mean channel /
        off, and answers carry the name. "luminance" (brightness only, colours kept) trains with preprocessing version
        3, and that model always predicts with version 3.
        The finished job's `training_end` says why it stopped (e.g. early stopping at epoch 72 of 100).

        The credits are reserved inside the same transaction that creates the
        job, so if the reservation fails no job survives — there is never a
        half-started run to clean up.
        """
        body: Dict[str, Any] = {"task": task, **extra}
        if variant:
            body["model_variant"] = variant
        if epochs is not None:
            body["epochs"] = int(epochs)
        if imgsz is not None:
            body["imgsz"] = int(imgsz)
        v_lr0 = self._validate_lr0(lr0)
        if v_lr0 is not None:
            body["lr0"] = v_lr0
        if allow_anatomical_flips or extra.get("allow_flips"):
            body["allow_anatomical_flips"] = True
            body["allow_flips"] = True
        if arch:
            body["arch"] = arch
        if base_artifact_id:
            body["base_artifact_id"] = base_artifact_id
        # V102.14.22 — the fine-tune WARN codes this caller says it has read. The server refuses a
        # fine-tune with `finetune_unacknowledged` and lists the codes, so a script's loop is:
        # finetune_check() -> read the findings -> train(acknowledged_warnings=[their codes]).
        # A BLOCK is never acknowledgeable and is not listed here.
        if acknowledged_warnings:
            body["acknowledged_warnings"] = [str(c).strip().upper() for c in acknowledged_warnings
                                             if str(c).strip()]
        return self._job(self._post(f"/projects/{project_id}/train/", body, headers=self._idem_headers(idempotency_key))["job"])

    def _bulk_body(self, threshold, scope, pipeline, prompt, splits,
                   dataset_id, extra):
        """The request body auto_label and auto_segment both send.

        v89 — these two took different arguments (`dataset_id` on one, not on
        the other) for no reason anybody could name, and the server has always
        accepted the same fields for both. One builder, so a new option cannot
        land on one of them and be forgotten on the other.
        """
        body = {"threshold": threshold, "scope": scope, **extra}
        if pipeline:
            body["pipeline_key"] = pipeline
        if prompt:
            body["prompt"] = prompt
        if splits:
            body["splits"] = ([splits] if isinstance(splits, str)
                              else list(splits))
        if dataset_id:
            body["dataset_id"] = dataset_id
        return body

    def scope_preview(self, project_id: int, kind: str = "auto_label",
                      scope: str = "unlabeled", splits=None,
                      pipeline: str = "", dataset_id: int = 0,
                      prompt: str = "", artifact_id: Optional[int] = None,
                      model: str = "") -> dict:
        """How many images a run WOULD cover, and roughly what it would cost.

        Costs nothing and holds nothing — it counts rows. Ask this before
        auto_label() / auto_segment() if you want to know the size of the bill
        before you agree to it:

            >>> tx.scope_preview(7, "auto_seg", splits=["train"])["summary"]
            '412 images — unlabeled, in train'

        The count comes from the same queryset the run itself uses, so it is
        the number of images that will actually be processed, not an estimate
        of it.

        v90 / G2.9 — the reply also carries `capability_refusal` and `class_refusal`
        plus `executable`: null / true when the run can go ahead, and otherwise the
        exact refusal body auto_label() / auto_segment() would raise with.
        """
        body: Dict[str, Any] = {"kind": kind, "scope": scope}
        if splits:
            body["splits"] = [splits] if isinstance(splits, str) else list(splits)
        if pipeline:
            body["pipeline_key"] = pipeline
        if artifact_id is not None:
            body["artifact_id"] = int(artifact_id)
        if model:
            body["model"] = str(model)
        if dataset_id:
            body["dataset_id"] = dataset_id
        if prompt:
            body["prompt"] = prompt
        return self._post(f"/projects/{project_id}/scope-preview/", body)

    def auto_label(self, project_id: int, threshold: float = 0.35,
                   scope: str = "unlabeled", pipeline: str = "",
                   prompt: str = "", dataset_id: int = 0, splits=None,
                   idempotency_key: Optional[str] = None, **extra) -> Job:
        """Have a model draw boxes. SPENDS CREDITS. Needs a `run` key.

        It does NOT write labels — it writes SUGGESTIONS into a review queue.
        Nothing becomes a real label until approve() accepts it. See
        review_queue().

        scope     "unlabeled" (default) or "all" — WHICH IMAGES in a dataset
        splits    ["train"], ["val", "test"], or "train" — WHICH DATASETS.
                  Omit for every split, which is what it has always done.
        pipeline  a permissive key from model_zoo() — e.g.
                  "builtin:pipeline:coco_det_auto_label" (D-FINE COCO),
                  "builtin:pipeline:prompt_label_owlv2" (OWLv2 open-vocabulary),
                  or "trained:artifact:<id>" to use one of your own .safetensors models
        prompt    required by the prompt-driven models — a comma list ("helmet, cat") or a sentence ("the cat on
                  the car"); since V102 the server turns it into ONE plan (see plan_prompt()) that both engines
                  use: objects are detected, 'on / in / next to / left of / above / with / without …' are applied
                  by position afterwards, and words it cannot act on are reported as `unsupported`
        text_threshold, box_threshold   (extra) the open-vocabulary detector's thresholds, 0..1; defaults unchanged

        scope and splits are INDEPENDENT and compose: scope="unlabeled" with
        splits=["train"] means "images in train that have no boxes yet".

        A split this project has no dataset for is an error naming the splits
        it does have — nothing is enqueued and no credits are held. Use
        scope_preview() to see the image count first.

        Whole-image classification projects refuse box auto-labeling with HTTP 409
        `task_mismatch` (0 credits held, 0 jobs created).
        """
        return self._job(self._post(
            f"/projects/{project_id}/auto-label/",
            self._bulk_body(threshold, scope, pipeline, prompt, splits,
                            dataset_id, extra), headers=self._idem_headers(idempotency_key))["job"])

    def plan_prompt(self, project_id: int, prompt: str, kind: str = "label") -> dict:
        """V102 P2 — what a "Describe what to find" description will do, as a DRY RUN (no job, no credits):
        {"vocabulary", "detector_phrases", "relations" (each with `support` geometric | unsupported), "attributes",
        "unsupported", "summary", "warnings", "predicates"}. `kind` = "label" (boxes) or "segment" (outlines).
        Refusals: prompt_empty (400), prompt_unsupported (422, with the words). READ scope."""
        if str(kind).startswith("seg"):
            return self._post(f"/projects/{int(project_id)}/autoseg/plan/", {"prompt": prompt})
        return self._post(f"/projects/{int(project_id)}/autolabel/plan/", {"prompt": prompt})

    def auto_segment(self, project_id: int, threshold: float = 0.35,
                     scope: str = "unlabeled", pipeline: str = "",
                     prompt: str = "", dataset_id: int = 0, splits=None,
                     idempotency_key: Optional[str] = None, **extra) -> Job:
        """Same as auto_label but produces outlines (e.g.
        pipeline="builtin:pipeline:prompt_seg_owlv2_sam21" for OWLv2 + SAM 2.1).
        SPENDS CREDITS.

        Takes the same `splits` and `dataset_id` arguments, with the same
        meaning. v89 — `dataset_id` was missing here and present on
        auto_label; it was never a deliberate difference.

        Whole-image classification projects refuse polygon masks and auto-seg
        with HTTP 409 `task_mismatch` (0 credits held, 0 jobs created).
        """
        return self._job(self._post(
            f"/projects/{project_id}/auto-seg/",
            self._bulk_body(threshold, scope, pipeline, prompt, splits,
                            dataset_id, extra), headers=self._idem_headers(idempotency_key))["job"])

    # =======================================================================
    #  V102 P3 — every key-reachable route has a library method (R-PARITY)
    #  Thin wrappers: one REST call each, named after the route. `replace=True`
    #  means the PUT form of a route that also takes PATCH (the whole object).
    # =======================================================================
    def _kind_path(self, kind: str) -> str:
        return "/auto-seg-suggestions" if str(kind).startswith("seg") else "/auto-label-suggestions"

    def suggestion(self, suggestion_id: int, kind: str = "label") -> dict:
        """One auto-label / auto-segment suggestion (`kind` label | segment)."""
        if str(kind).startswith("seg"):
            return self._get(f"/auto-seg-suggestions/{int(suggestion_id)}/")
        return self._get(f"/auto-label-suggestions/{int(suggestion_id)}/")

    def replace_suggestion(self, suggestion_id: int, fields: dict, kind: str = "label") -> dict:
        """PUT: the whole suggestion (label, box, status) — update_suggestion() is the PATCH form."""
        if str(kind).startswith("seg"):
            return self._request("PUT", f"/auto-seg-suggestions/{int(suggestion_id)}/", json_body=fields) or {}
        return self._request("PUT", f"/auto-label-suggestions/{int(suggestion_id)}/", json_body=fields) or {}

    def delete_suggestion(self, suggestion_id: int, kind: str = "label") -> None:
        if str(kind).startswith("seg"):
            self._request("DELETE", f"/auto-seg-suggestions/{int(suggestion_id)}/")
        else:
            self._request("DELETE", f"/auto-label-suggestions/{int(suggestion_id)}/")

    def pending_images(self, project_id: int, kind: str = "label", **params) -> dict:
        """Pictures with pending suggestions (`kind` label | segment); paged like /images/."""
        if str(kind).startswith("seg"):
            return self._get("/auto-seg-suggestions/pending-images/", project=int(project_id), **params)
        return self._get("/auto-label-suggestions/pending-images/", project=int(project_id), **params)

    def pending_summary(self, project_id: int, kind: str = "label", **params) -> dict:
        """Counts of pending suggestions per dataset / class."""
        if str(kind).startswith("seg"):
            return self._get("/auto-seg-suggestions/pending-summary/", project=int(project_id), **params)
        return self._get("/auto-label-suggestions/pending-summary/", project=int(project_id), **params)

    def approve_all_suggestions(self, project_id: int, *, kind: str = "label", **body) -> dict:
        """Approve every pending suggestion of the project (train split; held-out splits need per-image review)."""
        payload = {"project_id": int(project_id), **body}
        if str(kind).startswith("seg"):
            return self._post("/auto-seg-suggestions/approve-bulk/", payload) or {}
        return self._post("/auto-label-suggestions/approve-all/", payload) or {}

    def approve_bulk_suggestions(self, project_id: int, suggestion_ids: List[int], *, kind: str = "segment", **body) -> dict:
        """Approve the listed pending suggestions (`kind='segment'` default)."""
        payload = {"project_id": int(project_id), "ids": [int(i) for i in suggestion_ids], **body}
        return self._post("/auto-seg-suggestions/approve-bulk/", payload) or {}

    def reject_all_suggestions(self, project_id: int, kind: str = "label", **body) -> dict:
        payload = {"project_id": int(project_id), **body}
        if str(kind).startswith("seg"):
            return self._post("/auto-seg-suggestions/reject-all/", payload) or {}
        return self._post("/auto-label-suggestions/reject-all/", payload) or {}

    def reject_all_pending_suggestions(self, project_id: int, **body) -> dict:
        """Auto-segment: reject every PENDING suggestion (approved ones stay)."""
        return self._post("/auto-seg-suggestions/reject-all-pending/", {"project_id": int(project_id), **body}) or {}

    def delete_dataset(self, dataset_id: int) -> None:
        """Delete an EMPTY dataset (409 dataset_not_empty otherwise — move or trash its pictures first)."""
        self._request("DELETE", f"/datasets/{int(dataset_id)}/")

    def update_dataset(self, dataset_id: int, fields: dict, replace: bool = False) -> dict:
        if replace:
            return self._request("PUT", f"/datasets/{int(dataset_id)}/", json_body=fields) or {}
        return self._request("PATCH", f"/datasets/{int(dataset_id)}/", json_body=fields) or {}

    def download_dataset_images(self, dataset_id: int, out_path: str) -> str:
        """The dataset's pictures as one zip, streamed to `out_path` (SPENDS: a `run` key)."""
        r = self._request("GET", f"/datasets/{int(dataset_id)}/download-images/", stream=True)
        with open(out_path, "wb") as fh:
            for chunk in r.iter_content(1024 * 1024):
                fh.write(chunk)
        return out_path

    def update_image(self, image_id: int, fields: dict, replace: bool = False) -> dict:
        if replace:
            return self._request("PUT", f"/images/{int(image_id)}/", json_body=fields) or {}
        return self._request("PATCH", f"/images/{int(image_id)}/", json_body=fields) or {}

    def locate_image(self, project_id: int, image_id: int, **filters) -> dict:
        """Which page of the filtered list a picture sits on ({"index", "page", "count"}; 404 = not in that list)."""
        return self._get("/images/locate/", project=int(project_id), image=int(image_id), **filters)

    def replace_image_status(self, image_id: int, status: str, *, comment: str = "") -> dict:
        """PUT form of the label status (set_image_status() is the PATCH form)."""
        return self._request("PUT", f"/images/{int(image_id)}/status/", json_body={"status": status, "comment": comment}) or {}

    def label(self, label_id: int) -> dict:
        return self._get(f"/labels/{int(label_id)}/")

    def replace_label(self, label_id: int, fields: dict) -> dict:
        """PUT: the whole label (class + box / polygons) — update_label() is the PATCH form."""
        return self._request("PUT", f"/labels/{int(label_id)}/", json_body=fields) or {}

    def labels_by_images(self, project_id: int, dataset_id: int, image_ids: List[int]):
        """The labels of many pictures in one call (query + body params for cross-version server compatibility)."""
        pid, did = int(project_id), int(dataset_id)
        res = self._request(
            "POST",
            "/labels/bulk-by-images/",
            params={"project": pid, "dataset": did},
            json_body={"project": pid, "dataset": did, "image_ids": [int(i) for i in image_ids]},
        )
        return res if res is not None else []

    def class_label(self, class_id: int) -> dict:
        return self._get(f"/class-labels/{int(class_id)}/")

    def replace_class(self, class_id: int, fields: dict) -> dict:
        """PUT: the whole class (name, color) — rename_class() is the PATCH form."""
        return self._request("PUT", f"/class-labels/{int(class_id)}/", json_body=fields) or {}

    def replace_project(self, project_id: int, fields: dict) -> dict:
        """PUT: the whole project row — update_project() is the PATCH form."""
        return self._request("PUT", f"/projects/{int(project_id)}/", json_body=fields) or {}

    def project_terms(self, project_id: int) -> dict:
        """The research-use terms a medical project asks for and whether this account accepted them."""
        return self._get(f"/projects/{int(project_id)}/terms/")

    def accept_project_terms(self, project_id: int, **body) -> dict:
        return self._post(f"/projects/{int(project_id)}/terms/", {"accept": True, **body}) or {}

    def heldout_integrity(self, project_id: int) -> dict:
        """Were val / test pictures ever bulk-labelled? The held-out guard's own report."""
        return self._get(f"/projects/{int(project_id)}/heldout-integrity/")

    def scope_preview_get(self, project_id: int, **params) -> dict:
        """GET form of the scope preview (scope_preview() posts a body)."""
        return self._get(f"/projects/{int(project_id)}/scope-preview/", **params)

    def active_runs(self, project_id: int, **params) -> dict:
        """The active-learning runs of a project (label next / label mistakes)."""
        return self._get(f"/projects/{int(project_id)}/active/", **params)

    def archive_summary(self) -> dict:
        return self._get("/archive/summary/")

    def archive_jobs(self) -> dict:
        return self._get("/archive/jobs/")

    def archive_images_scope(self, **params) -> dict:
        """What a restore-all would touch (counts per project)."""
        return self._get("/archive/images/scope/", **params)

    def restore_all_images(self, **body) -> dict:
        return self._post("/archive/images/restore-all/", body) or {}

    def restore_all_projects(self, **body) -> dict:
        return self._post("/archive/projects/restore-all/", body) or {}

    def replace_profile(self, fields: dict) -> dict:
        """PUT: the whole profile (display_name, …) — update_profile() is the PATCH form."""
        return self._request("PUT", "/auth/profile/", json_body=fields) or {}

    def replace_notification_prefs(self, fields: dict) -> dict:
        """PUT: every notification preference at once."""
        return self._request("PUT", "/notifications/prefs/", json_body=fields) or {}

    def credit_requests(self) -> dict:
        """This account's pay-by-invoice requests."""
        return self._get("/billing/credit-requests/")

    def model_upload_limits(self) -> dict:
        return self._get("/billing/models/upload-limits/")

    def artifact_download_url(self, artifact_id: Optional[int] = None, *, job_id: Optional[int] = None) -> dict:
        """A short-lived link to a model's weights.

        Pass `artifact_id` (ModelArtifact ID, matching `models` / `download_model`) to query
        `/billing/models/<id>/download/`, or `job_id` (training Job ID) to query
        `/billing/artifacts/<job_id>/download/`.
        """
        if artifact_id is not None and job_id is not None:
            raise TrainoxError("Pass either artifact_id or job_id, not both.", code=Code.BAD_REQUEST, status=400)
        if artifact_id is None and job_id is None:
            raise TrainoxError("Pass artifact_id (or job_id).", code=Code.BAD_REQUEST, status=400)
        if job_id is not None:
            return self._get(f"/billing/artifacts/{int(job_id)}/download/")
        return self._get(f"/billing/models/{int(artifact_id)}/download/")

    def cancel_preview(self, job_id: int) -> dict:
        """What a cancel would cost / refund, before cancelling."""
        return self._get(f"/jobs/{int(job_id)}/cancel-preview/")

    def results_preview(self, job_id: int, *, kind: str = "", out_path: Optional[str] = None) -> dict:
        """Read a prediction's preview through the server (handles JSON and binary ZIP/CSV/media cleanly)."""
        params = {"kind": kind} if kind else None
        r = self._request("GET", f"/jobs/{int(job_id)}/results/preview/", params=params, stream=True)
        try:
            ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            raw = r.content
        finally:
            try:
                r.close()
            except Exception:
                pass

        if "json" in ct:
            try:
                doc = json.loads(raw.decode("utf-8", "replace")) if raw else {}
            except ValueError:
                raise self._not_json(r)
            if out_path:
                target = os.path.expanduser(str(out_path))
                parent = os.path.dirname(os.path.abspath(target))
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(target, "wb") as fh:
                    fh.write(raw)
                if isinstance(doc, dict):
                    doc = {**doc, "out_path": os.path.abspath(target), "bytes_written": len(raw)}
            return doc if isinstance(doc, dict) else {"result": doc}

        entries: Optional[List[str]] = None
        if ct == "application/zip" or raw[:4] == b"PK\x03\x04":
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                    entries = list(zf.namelist())
            except zipfile.BadZipFile:
                entries = None

        eff_kind = kind or ("per_second_csv" if ct == "text/csv" else "annotated_zip")
        if out_path:
            target = os.path.expanduser(str(out_path))
            parent = os.path.dirname(os.path.abspath(target))
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(target, "wb") as fh:
                fh.write(raw)
            out: Dict[str, Any] = {
                "job_id": int(job_id),
                "kind": eff_kind,
                "content_type": ct or "application/octet-stream",
                "bytes_written": len(raw),
                "out_path": os.path.abspath(target),
            }
            if entries is not None:
                out["entries_count"] = len(entries)
                out["entries"] = entries[:100]
            return out

        out = {
            "job_id": int(job_id),
            "kind": eff_kind,
            "content_type": ct or "application/octet-stream",
            "size_bytes": len(raw),
            "next_action": f"python trainox_cli.py runs preview {int(job_id)} -o preview.zip",
        }
        if entries is not None:
            out["entries_count"] = len(entries)
            out["entries"] = entries[:100]
        elif ct.startswith("text/"):
            lines = raw.decode("utf-8", "replace").splitlines()
            out["lines_count"] = len(lines)
            out["preview_lines"] = lines[:20]
        return out

    def medical_import_job(self, n: int) -> dict:
        """A medical import as it appears in Activity (jobs/medical-<n>/)."""
        return self._get(f"/jobs/medical-{int(n)}/")

    def predict_run(self, run_id: int) -> dict:
        return self._get(f"/predict-runs/{int(run_id)}/")

    def resumable_imports(self) -> dict:
        """Picture imports that stopped and can be continued."""
        return self._get("/image-imports/resumable/")

    def storage_status(self, **target) -> dict:
        return self._get("/billing/storage/", **target)

    def upload_status(self, upload_id: str) -> dict:
        if not re.fullmatch(r"[a-f0-9]{32,64}", upload_id):
            raise TrainoxError("Invalid upload ID.", code=Code.LOCAL)
        return self._get(f"/uploads/{upload_id}/")

    def abort_upload(self, upload_id: str) -> dict:
        if not re.fullmatch(r"[a-f0-9]{32,64}", upload_id):
            raise TrainoxError("Invalid upload ID.", code=Code.LOCAL)
        return self._request("DELETE", f"/uploads/{upload_id}/") or {}

    @staticmethod
    def _zip_image_count(path):
        with zipfile.ZipFile(path) as archive:
            return sum(1 for entry in archive.infolist()
                       if entry.filename.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"))
                       and not any(p.startswith(".") or p == "__MACOSX" for p in entry.filename.replace(chr(92), "/").split("/")))

    def _checked_multipart(self, path, **target):
        allowance = self.storage_status(**target)
        try:
            count = self._zip_image_count(path)
        except (OSError, zipfile.BadZipFile) as exc:
            raise TrainoxError("Could not inspect the selected ZIP.", code=Code.LOCAL) from exc
        used, limit = allowance["images_count"], allowance["image_limit"]
        if not allowance["metered_storage_active"] and (
            (limit and (used >= limit or used + count > limit)) or
            (allowance["free_storage_bytes"] and allowance["storage_bytes_used"] >= allowance["free_storage_bytes"])
        ):
            raise TrainoxError("This ZIP exceeds the project owner's free allowance.", code=Code.LOCAL)
        body = _MultipartZip(path)
        return {"data": body, "headers": {"Content-Type": f"multipart/form-data; boundary={body.boundary}"}}

    def import_dataset_multipart(self, path, project_id):
        body = self._checked_multipart(path, project_id=int(project_id))
        return self._request("POST", f"/projects/{int(project_id)}/import-dataset/", **body)

    def import_images_multipart(self, path, dataset_id):
        body = self._checked_multipart(path, dataset_id=int(dataset_id))
        return self._request("POST", f"/datasets/{int(dataset_id)}/import-images/", **body)

    def enable_storage(self) -> dict:
        return self._post("/billing/storage/", {"enabled": True}) or {}

    def continue_import(self, job_id: int) -> dict:
        return self._post(f"/image-imports/{int(job_id)}/continue/", {}) or {}

    def import_images_zip(self, dataset_id: int, path: str, idempotency_key: Optional[str] = None,
                          chunk_mb: int = 0, parallel: int = 1, on_progress=None) -> dict:
        """A zip of pictures straight into one dataset, sent in resumable parts.

        Run it again after a crash and only the missing parts go. The
        idempotency key is kept for callers that pass one; the chunked route
        is idempotent on its own (same file, same session, same job).
        """
        if not os.path.isfile(path):
            raise TrainoxError(f"No such file: {path}", code=Code.LOCAL)
        return self._transfer_zip(path, purpose="images_zip",
                                  dataset_id=int(dataset_id), chunk_mb=chunk_mb,
                                  parallel=parallel, on_progress=on_progress) or {}

    def cancel_model_try(self, request_id: int) -> dict:
        return self._post(f"/model-try/{int(request_id)}/cancel/", {}) or {}

    def medical_import_presign(self, project_id: int, *, kind: str, filename: str, size_bytes: int,
                               content_type: str = "application/octet-stream") -> dict:
        """A presigned PUT for a large medical file: {url, key, headers}; upload the bytes there, then
        medical_import(..., input_key=key)."""
        return self._post(f"/projects/{int(project_id)}/medical/imports/presign/",
                          {"kind": kind, "filename": filename, "size_bytes": int(size_bytes), "content_type": content_type}) or {}

    def predict(self, image_path: str, project_id: int, artifact_id: int,
                confidence: float = 0.25, poll_seconds: int = 2,
                timeout_seconds: int = 300, idempotency_key: Optional[str] = None) -> dict:
        """Run one of your trained models over ONE image from your disk.

        Returns coordinates, not a picture:

            {"task": "detect" | "segment",
             "detections": [
                 {"class_id": 0, "name": "dog", "conf": 0.91,
                  "box": {"x1": .., "y1": .., "x2": .., "y2": ..},   # 0..1
                  "polygon": [[x, y], ...]}                          # segment only
             ],
             "width": 1920, "height": 1080, "ms": 231}

        Every coordinate is 0..1 of the image, so drawing them means
        multiplying by the width and height you already have. Nothing is
        rendered server-side; the picture is yours to draw.

        Costs no credits, but it does lease a GPU, so it needs a `run` key.
        One at a time per account, and the image must be under 12 MB.
        """
        path = os.path.expanduser(str(image_path))
        if not os.path.isfile(path):
            raise TrainoxError(f"No such image: {path}", code=Code.LOCAL)
        size = os.path.getsize(path)
        if size > 12 * 1024 * 1024:
            raise TrainoxError(
                f"That image is {size / 1048576:.1f} MB; the limit is 12 MB.",
                hint="Resize it, or save it as JPEG instead of PNG.",
                code=Code.LOCAL)

        with open(path, "rb") as fh:
            started = self._request(
                "POST", "/model-try/", headers=self._idem_headers(idempotency_key),
                files={"image": (os.path.basename(path), fh)},
                data={"project": str(int(project_id)),
                      "artifact_id": str(int(artifact_id)),
                      "conf": str(float(confidence))})

        request_id = (started or {}).get("id")
        if not request_id:
            raise TrainoxError("The server did not start the run.",
                               code=Code.SERVER_ERROR, detail=started)

        deadline = time.time() + timeout_seconds
        while True:
            row = self._get(f"/model-try/{request_id}/") or {}
            state = str(row.get("status") or "")
            if state == "succeeded":
                result = dict(row.get("result") or {})
                result["width"] = row.get("width")
                result["height"] = row.get("height")
                result["request_id"] = request_id
                return result
            if state in ("failed", "canceled", "expired"):
                raise TrainoxError(
                    row.get("error") or f"The run {state}.",
                    hint="Try another image, or check the model is still "
                         "stored with trained_models().",
                    code=Code.JOB_FAILED, detail=row)
            if time.time() > deadline:
                raise TrainoxError(
                    f"The run is still {state or 'queued'} after "
                    f"{timeout_seconds} seconds.",
                    hint="A GPU may be busy. Try again in a moment.",
                    code=Code.TIMED_OUT)
            time.sleep(poll_seconds)

    #: What the server can build. Mirrors the server's export formats; a value
    #: this list does not have is refused by the endpoint with the same list
    #: in the message, so keeping them in step is not load-bearing — it is
    #: what lets the CLI offer choices before a round trip.
    #: V102 P4.5 — nifti_masks and dicom_seg export the SERIES of a medical project as mask volumes (one NIfTI
    #: per class per series, or one DICOM Segmentation object per series), not the pictures.
    EXPORT_FORMATS = ("yolo", "yolo_seg", "coco", "voc", "manifest", "nifti_masks", "dicom_seg")

    def export_dataset(self, project_id: int, fmt: str = "yolo",
                       include_images: bool = True,
                       boxes_as_polygons: bool = False,
                       dataset_version_id: Optional[int] = None, idempotency_key: Optional[str] = None,
                       include_rejected: bool = False) -> Job:
        """Queue a dataset export on the server. Free — nothing is charged.

        v83 — THIS USED TO POST TO `/projects/<id>/export-yolo/`, which is a
        different, older endpoint: it makes a job of kind `export_yolo`, and
        the whole v21 export flow the web app uses — the five formats, the
        presigned download, the retention policy that rotates old archives —
        hangs off kind `export_dataset` instead. So the CLI and the UI were
        producing two different artefacts from the same words, and
        `/jobs/<id>/export-download/` (which filters on kind) answered 404 for
        everything the CLI had ever made.

        A `run` key is needed: it starts a server-side job, and at most two
        exports per user run at once. An identical export already queued is
        handed back rather than duplicated, so a repeated call is cheap.

        fmt:
            yolo        images + labels/*.txt + data.yaml
            yolo_seg    the same, with polygons — needs real masks in the
                        project, unless boxes_as_polygons turns each box into
                        a 4-corner shape
            coco        one annotations.json
            voc         one .xml per image
            manifest    no images: just the geometry and signed URLs

        Download it with download_export() once it succeeds.
        backup_project() does a comparable job locally and needs only `read`.
        """
        fmt = (fmt or "yolo").strip().lower()
        if fmt not in self.EXPORT_FORMATS:
            raise TrainoxError(
                f"Unknown export format: {fmt}",
                hint=f"Use one of: {', '.join(self.EXPORT_FORMATS)}",
                code=Code.LOCAL)
        body = {"format": fmt, "include_images": bool(include_images),
                "boxes_as_polygons": bool(boxes_as_polygons)}
        if include_rejected:
            # V102.14.8 — this ONE export also takes the pictures of Rejected series; the archive's
            # rejected_series.json records that, so the zip says what is in it
            body["include_rejected"] = True
        if dataset_version_id:
            # V101 F3 — exactly one dataset version (byte-reproducible archive named after it)
            body["dataset_version_id"] = int(dataset_version_id)
        d = self._post(f"/projects/{project_id}/export-dataset/", body, headers=self._idem_headers(idempotency_key))
        # 202 {"job": {...}} — and {"deduplicated": true} when an identical
        # export was already on its way.
        return self._job(d.get("job") if isinstance(d, dict) and "job" in d else d)

    def export_download_url(self, job_id: int) -> dict:
        """A fresh, short-lived link to a finished export: {url, file_name}.

        Minted per call and never stored. Only `export_dataset` jobs have one.
        """
        return self._get(f"/jobs/{job_id}/export-download/")

    def download_export(self, job_id: int, save_to: str,
                        on_progress: Optional[Callable[[int, int], None]] = None
                        ) -> str:
        """Save a finished export, straight from storage.

        Prefers the presigned link over `/jobs/<id>/download/`, which streams
        the archive through Django. For a dataset zip that is the difference
        between the web server holding a connection open for gigabytes and
        not being in the path at all.

        Falls back to the streaming route when the link is unavailable — an
        older server, or a job that is not an `export_dataset`.
        """
        name = ""
        try:
            d = self.export_download_url(job_id)
            url, name = d.get("url") or "", d.get("file_name") or ""
        except TrainoxError:
            url = ""
        # _destination, not _split_destination: it also creates the folder and
        # joins the two halves. The split version returns a (folder, name)
        # tuple, and open(tuple) is a TypeError several frames away from here.
        dest = self._destination(save_to, name or f"export-{job_id}.zip")
        if not url:
            return self.download_job(job_id, dest)
        self._download_to(url, dest, on_progress)
        return dest

    # =======================================================================
    #  8. Jobs
    # =======================================================================
    def jobs(self, status: str = "", kind: str = "", project_id: int = 0,
             limit: int = 50) -> List[Job]:
        """Your jobs. status can be "active" or a specific status."""
        p = {"limit": limit}
        if status:
            p["status"] = status
        if kind:
            p["kind"] = kind
        if project_id:
            p["project"] = project_id
        return [self._job(j) for j in self._list("/jobs/my/", **p)]

    def job(self, job_id) -> Job:
        s = str(job_id).strip()
        if re.fullmatch(r"medical-\d+", s):
            return self._job(self._get(f"/jobs/{s}/"))
        return self._job(self._get(f"/jobs/{int(s)}/"))

    # ---- V100 T9 — parity: everything the studios and the pages do with pictures, labels, classes and
    # ---- models, scriptable. Each method is one endpoint the UI calls; the parity matrix
    # ---- (run by the maintainers) checks that none is missing.

    def delete_image(self, image_id: int, *, confirm_heldout: bool = False) -> None:
        """Delete one picture (and its labels). A val/test picture needs confirm_heldout=True — the held-out
        guard refuses otherwise, so a score stays comparable."""
        self._request("DELETE", f"/images/{int(image_id)}/", params={"confirm_heldout": 1} if confirm_heldout else None)

    def delete_images(self, image_ids: List[int], *, dataset_id: int = 0, project_id: int = 0) -> dict:
        """Move many pictures to the project owner's trash at once (restorable from the archive; the activity log
        records one row with the count). Deleting for good happens in the trash (the owner)."""
        body: Dict[str, Any] = {"ids": [int(i) for i in image_ids]}
        if dataset_id:
            body["dataset"] = int(dataset_id)
        if project_id:
            body["project"] = int(project_id)
        return self._post("/images/bulk-delete/", body) or {}

    def move_images(self, image_ids: List[int], dataset_id: int, *, confirm: bool = False) -> dict:
        """Move pictures to another dataset of the same project. Crossing a held-out split needs confirm=True."""
        return self._post("/images/bulk-move/", {"ids": [int(i) for i in image_ids], "dataset": int(dataset_id),
                                                  "confirm": bool(confirm)}) or {}

    def clear_dataset(self, dataset_id: int) -> dict:
        """Remove every picture from a dataset (the dataset stays)."""
        return self._post(f"/datasets/{int(dataset_id)}/clear-images/", {}) or {}

    def labels(self, image_id: int) -> List[dict]:
        """The labels of one picture: boxes (x_center, y_center, width, height, all 0–1) and polygons (`extra.polygons`)."""
        return self._list("/labels/", image=int(image_id))

    def add_labels(self, image_id: int, labels: List[dict]) -> dict:
        """Several labels for one picture in one call. Each item: {label: class_id, x_center, y_center, width,
        height} in 0–1 coordinates, plus `extra: {"polygons": [[[x, y], …], …]}` for a mask outline."""
        return self._post("/labels/bulk-create/", {"image": int(image_id), "labels": labels}) or {}

    def add_polygon(self, image_id: int, class_id: int, points: List[List[float]]) -> dict:
        """One outline (a polygon of [x, y] points in 0–1 coordinates) as a segmentation label. The box fields are
        the polygon's bounds, the way the Seg studio writes them."""
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
        if len(points) < 3:
            raise TrainoxError("A polygon needs at least three points.", code="bad_polygon")
        x0, x1, y0, y1 = max(0.0, min(xs)), min(1.0, max(xs)), max(0.0, min(ys)), min(1.0, max(ys))
        item = {"label": int(class_id), "x_center": (x0 + x1) / 2, "y_center": (y0 + y1) / 2,
                "width": x1 - x0, "height": y1 - y0,
                "extra": {"polygons": [[[float(p[0]), float(p[1])] for p in points]]}}
        return self.add_labels(image_id, [item])

    def update_label(self, label_id: int, **fields) -> dict:
        """Change a label's class (`label=`) or geometry (`x_center=`, `y_center=`, `width=`, `height=`, `extra=`)."""
        return self._request("PATCH", f"/labels/{int(label_id)}/", json_body=fields) or {}

    def delete_label(self, label_id: int) -> None:
        self._request("DELETE", f"/labels/{int(label_id)}/")

    def relabel(self, *, to_class: int, from_class: int = 0, dataset_id: int = 0,
                image_ids: Optional[List[int]] = None, label_ids: Optional[List[int]] = None) -> dict:
        """Change the class of many labels at once: every label of `from_class` in a dataset, or the labels of
        given pictures, or given label ids → `to_class`."""
        body: Dict[str, Any] = {"to_class": int(to_class)}
        if from_class:
            body["from_class"] = int(from_class)
        if dataset_id:
            body["dataset"] = int(dataset_id)
        if image_ids:
            body["image_ids"] = [int(i) for i in image_ids]
        if label_ids:
            body["label_ids"] = [int(i) for i in label_ids]
        return self._post("/labels/bulk-relabel/", body) or {}

    def delete_classes(self, class_ids: List[int], project_id: Optional[int] = None) -> dict:
        """Delete several classes at once (their labels go with them)."""
        body: Dict[str, Any] = {"ids": [int(i) for i in class_ids]}
        if project_id:
            body["project"] = int(project_id)
        return self._post("/class-labels/bulk-delete/", body) or {}

    def set_active_model(self, project_id: int, artifact_id: Optional[int]) -> dict:
        """Make a trained model the project default for Auto-Label, Auto-Seg, and /detect/ (None clears it)."""
        return self._post(f"/projects/{int(project_id)}/set-active-model/",
                          {"artifact_id": int(artifact_id) if artifact_id else None}) or {}

    def set_default_model(self, project_id: int, artifact_id: Optional[int]) -> dict:
        """Make a trained model the project default for Auto-Label, Auto-Seg, and /detect/ (None clears it)."""
        return self._post(f"/projects/{int(project_id)}/set-active-model/",
                          {"artifact_id": int(artifact_id) if artifact_id else None}) or {}

    def upload_model(self, path: str, *, project_id: int = 0) -> dict:
        """Upload your own permissive .safetensors weights as a model of a project (billed against storage)."""
        with open(path, "rb") as fh:
            data = {"project": str(int(project_id))} if project_id else None
            return self._request("POST", "/billing/models/upload/",
                                 files={"file": (os.path.basename(path), fh)}, data=data) or {}

    def restore_image(self, image_id: int) -> dict:
        return self._post(f"/archive/images/{int(image_id)}/restore/", {}) or {}

    def restore_images(self, image_ids: List[int]) -> dict:
        return self._post("/archive/images/bulk-restore/", {"ids": [int(i) for i in image_ids]}) or {}

    def restore_projects(self, project_ids: List[int]) -> dict:
        return self._post("/archive/projects/bulk-restore/", {"ids": [int(i) for i in project_ids]}) or {}

    def archived_images(self, project_id: int = 0) -> List[dict]:
        params = {"project": int(project_id)} if project_id else {}
        return self._list("/archive/images/", **params)

    def discard_image_import(self, job_id: int) -> dict:
        """Throw away the kept archive of a stopped zip import."""
        return self._post(f"/image-imports/{int(job_id)}/discard/", {}) or {}

    def reject_image(self, image_id: int, kind: str = "label") -> dict:
        """Throw away every pending suggestion on ONE picture."""
        return self._post(f"{self._queue_path(kind)}/reject-image/", {"image_id": int(image_id)}) or {}

    def update_suggestion(self, suggestion_id: int, kind: str = "label", **fields) -> dict:
        """Edit a pending suggestion before approving it (geometry or class), as the review page does."""
        return self._request("PATCH", f"{self._queue_path(kind)}/{int(suggestion_id)}/", json_body=fields) or {}

    def image(self, image_id: int) -> dict:
        """One picture's row: dataset, project, file name, size, labels count."""
        return self._get(f"/images/{int(image_id)}/") or {}

    @staticmethod
    def _canonical_app_base(base_url: str, app_base: str = "") -> str:
        """Derive the SPA origin for `label open` / `seg open` links (G2.7 6A):
        explicit `app_base` > `TRAINOX_APP_URL` > canonical host mapping
        (`api.trainox.ai` / `trainox.ai` -> `https://app.trainox.ai`;
        loopback -> `http://localhost:5173`)."""
        raw = str(app_base or "").strip() or str(os.environ.get("TRAINOX_APP_URL") or "").strip()
        if raw:
            return raw.rstrip("/")
        import ipaddress
        from urllib.parse import urlparse

        parsed = urlparse(str(base_url or "").strip())
        host = (parsed.hostname or "").strip().lower()
        if host in ("api.trainox.ai", "trainox.ai", "www.trainox.ai"):
            return "https://app.trainox.ai"
        if host == "localhost":
            return "http://localhost:5173"
        try:
            if host and ipaddress.ip_address(host).is_loopback:
                return "http://localhost:5173"
        except ValueError:
            pass
        return str(base_url or "").replace("/api/v1", "").rstrip("/")

    def studio_url(self, image_id: int, studio: str = "label", app_base: str = "") -> str:
        """The exact studio page for one picture — the only thing that needs a browser. `studio` is "label"
        (boxes) or "seg" (masks); `app_base` is the web app's origin (default: canonical SPA origin)."""
        row = self.image(image_id)
        dataset = row.get("dataset") if not isinstance(row.get("dataset"), dict) else row["dataset"].get("id")
        project = row.get("project") if not isinstance(row.get("project"), dict) else row["project"].get("id")
        if not project and dataset:
            project = (self._get(f"/datasets/{int(dataset)}/") or {}).get("project")
        base = self._canonical_app_base(self.base_url, app_base)
        page = "seg-studio" if str(studio).lower().startswith("seg") else "label-gallery"
        return f"{base}/app/projects/{project}/datasets/{dataset}/{page}?image={int(image_id)}"

    # ---- G2.8 (P2-06): Controlled Smart Select (SAM 2.1) interactive segmentation ----

    def wait_for_seg_request(
        self,
        request_id: int,
        *,
        timeout: float = 45.0,
        poll_initial: float = 0.35,
        poll_max: float = 1.5,
    ) -> Dict[str, Any]:
        """Poll GET /interactive-seg-requests/<id>/ with exponential backoff until terminal or timeout."""
        rid = int(request_id)
        deadline = time.monotonic() + max(0.5, float(timeout or 45.0))
        interval = max(0.05, float(poll_initial))
        while True:
            row = self._get(f"/interactive-seg-requests/{rid}/")
            st = str((row or {}).get("status") or "").strip().lower()
            if st not in ("pending", "processing"):
                return row
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TrainoxError(
                    f"Smart Select request #{rid} timed out after {int(timeout)}s waiting for a GPU worker.",
                    code="request_timeout",
                    status=504,
                    hint="Poll again with `trainox seg status <id> --wait` or cancel/discard with `trainox seg discard <id>`.",
                    detail={"request_id": rid, "next_action": f"python trainox_cli.py seg status {rid} --wait"},
                )
            time.sleep(min(interval, remaining))
            interval = min(float(poll_max), interval * 1.35)

    def seg_preview(
        self,
        image_id: int,
        *,
        points: Optional[List[Dict[str, Any]]] = None,
        box: Any = None,
        project_id: Optional[int] = None,
        dataset_id: Optional[int] = None,
        model_key: str = "sam2.1_hiera_small",
        prompt_type: Optional[str] = None,
        wait: bool = True,
        timeout: float = 45.0,
        idempotency_key: str = "",
    ) -> Dict[str, Any]:
        """Create a SAM 2.1 Smart Select draft preview (Scope.RUN; never writes Label rows)."""
        body: Dict[str, Any] = {"image_id": int(image_id)}
        if project_id is not None:
            body["project_id"] = int(project_id)
        if dataset_id is not None:
            body["dataset_id"] = int(dataset_id)
        if model_key:
            body["model_key"] = str(model_key)
        if prompt_type:
            body["prompt_type"] = str(prompt_type)
        if box is not None:
            body["box"] = box
        if points is not None:
            body["points"] = list(points)
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        res = self._post("/interactive-seg-requests/", body, headers=headers)
        if wait and str((res or {}).get("status") or "").lower() in ("pending", "processing") and res.get("id"):
            return self.wait_for_seg_request(int(res["id"]), timeout=timeout)
        return res

    def seg_status(
        self,
        request_id: int,
        *,
        project_id: Optional[int] = None,
        dataset_id: Optional[int] = None,
        image_id: Optional[int] = None,
        wait: bool = False,
        timeout: float = 45.0,
    ) -> Dict[str, Any]:
        """Fetch status, polygons, bbox, cleanup diagnostics, and provenance of a Smart Select request (Scope.READ)."""
        rid = int(request_id)
        params: Dict[str, Any] = {}
        if project_id is not None:
            params["project_id"] = int(project_id)
        if dataset_id is not None:
            params["dataset_id"] = int(dataset_id)
        if image_id is not None:
            params["image_id"] = int(image_id)
        if wait:
            if params:
                # Validate explicit scope guards upfront before polling.
                first = self._get(f"/interactive-seg-requests/{rid}/", **params)
                if str((first or {}).get("status") or "").lower() not in ("pending", "processing"):
                    return first
            return self.wait_for_seg_request(rid, timeout=timeout)
        return self._get(f"/interactive-seg-requests/{rid}/", **params)

    def seg_refine(
        self,
        request_id: int,
        *,
        points: Optional[List[Dict[str, Any]]] = None,
        box: Any = None,
        replace_points: bool = False,
        project_id: Optional[int] = None,
        dataset_id: Optional[int] = None,
        image_id: Optional[int] = None,
        wait: bool = True,
        timeout: float = 45.0,
        idempotency_key: str = "",
    ) -> Dict[str, Any]:
        """Refine an existing Smart Select draft with additional positive/negative points or a new box (Scope.RUN)."""
        body: Dict[str, Any] = {"previous_request_id": int(request_id)}
        if project_id is not None:
            body["project_id"] = int(project_id)
        if dataset_id is not None:
            body["dataset_id"] = int(dataset_id)
        if image_id is not None:
            body["image_id"] = int(image_id)
        if box is not None:
            body["box"] = box
        if points is not None:
            if replace_points:
                body["points"] = list(points)
                body["replace_points"] = True
            else:
                body["add_points"] = list(points)
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        res = self._post("/interactive-seg-requests/", body, headers=headers)
        if wait and str((res or {}).get("status") or "").lower() in ("pending", "processing") and res.get("id"):
            return self.wait_for_seg_request(int(res["id"]), timeout=timeout)
        return res

    def seg_assign(
        self,
        request_id: int,
        *,
        class_id: Optional[int] = None,
        class_name: str = "",
        project_id: Optional[int] = None,
        dataset_id: Optional[int] = None,
        image_id: Optional[int] = None,
        create_class: bool = False,
        expected_labels_version: Optional[int] = None,
        idempotency_key: str = "",
    ) -> Dict[str, Any]:
        """Explicitly commit a succeeded Smart Select draft to ground-truth Label rows (Scope.WRITE)."""
        rid = int(request_id)
        body: Dict[str, Any] = {}
        if class_id is not None:
            body["class_id"] = int(class_id)
        if class_name:
            body["class_name"] = str(class_name)
        if project_id is not None:
            body["project_id"] = int(project_id)
        if dataset_id is not None:
            body["dataset_id"] = int(dataset_id)
        if image_id is not None:
            body["image_id"] = int(image_id)
        if create_class:
            body["create_class"] = True
        if expected_labels_version is not None:
            body["expected_labels_version"] = int(expected_labels_version)
        headers: Dict[str, str] = {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if expected_labels_version is not None:
            headers["X-Labels-Version"] = str(int(expected_labels_version))
        return self._post(
            f"/interactive-seg-requests/{rid}/assign-label/",
            body,
            headers=headers or None,
        )

    def seg_discard(
        self,
        request_id: int,
        *,
        project_id: Optional[int] = None,
        dataset_id: Optional[int] = None,
        image_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Cancel an active request or discard an uncommitted Smart Select draft (Scope.WRITE)."""
        rid = int(request_id)
        body: Dict[str, Any] = {}
        if project_id is not None:
            body["project_id"] = int(project_id)
        if dataset_id is not None:
            body["dataset_id"] = int(dataset_id)
        if image_id is not None:
            body["image_id"] = int(image_id)
        return self._post(f"/interactive-seg-requests/{rid}/discard/", body)

    # V100 T8 — is the server there? One GET to the public /health/ route, a short timeout, NO retry
    # ladder: the answer is wanted now. Raises TrainoxError(code="unreachable") when it is not.
    def health(self, timeout: float = 3.0) -> dict:
        started = time.time()
        try:
            r = self._s.get(f"{self.base_url}/health/", timeout=timeout)
        except requests.RequestException as exc:
            raise TrainoxError(f"Could not reach the server at {self.base_url}.",
                               hint="Check your connection and the address. Jobs already running are not cancelled "
                                    "by this; retry in a minute.",
                               code=Code.UNREACHABLE, detail=str(exc))
        if r.status_code >= 500:
            raise TrainoxError(f"The server at {self.base_url} answered {r.status_code} to the health probe.",
                               hint="It is up but unwell; retry in a minute.", code=Code.UNREACHABLE, status=r.status_code)
        body: Any = None
        malformed = False
        if r.content:
            try:
                body = r.json()
            except ValueError:
                malformed = True
        if malformed or not isinstance(body, dict):
            return {"ok": False, "status": r.status_code, "malformed": True,
                    "latency_ms": int((time.time() - started) * 1000), "time": None,
                    "cli_version": None, "support_contact": {}}
        raw_ok = body.get("ok")
        is_ok = (r.status_code == 200) and (raw_ok is True if "ok" in body else False)
        return {"ok": bool(is_ok), "status": r.status_code,
                "latency_ms": int((time.time() - started) * 1000), "time": body.get("time"),
                "cli_version": body.get("cli_version"),   # V102 P3.3 — the CLI the server ships (version skew)
                # V102.14.14 — {"available": bool}: whether this deployment has a contact address at all.
                # A boolean, never the address itself.
                "support_contact": body.get("support_contact") or {}}

    # V100 T3 — imports of every kind through one door. `import_id` is a job id (dataset zip,
    # images zip) or "medical-<n>" (a medical import); the answer is the job shape the Activity
    # page reads: status, progress, message, counters, queue {position, ahead, eta_seconds},
    # next_actions, and for a medical import cancel_url / detail_url.
    def import_status(self, import_id) -> dict:
        return self._get(f"/jobs/{import_id}/") or {}

    def wait_for_import(self, import_id, *, poll_seconds: int = 2, timeout_seconds: int = 6 * 3600,
                        on_progress: Optional[Callable[[dict], None]] = None) -> dict:
        """Poll an import until it is finished. Returns the last status dict."""
        started, last = time.time(), None
        while True:
            d = self.import_status(import_id)
            finished = str(d.get("status") or "") in ("succeeded", "failed", "canceled")
            stamp = (d.get("progress"), d.get("message"), (d.get("queue") or {}).get("position"))
            if on_progress and (finished or stamp != last):
                on_progress(d)
                last = stamp
            if finished:
                return d
            if time.time() - started > timeout_seconds:
                raise TrainoxError(f"import {import_id} did not finish within {timeout_seconds}s", code="timeout")
            time.sleep(max(1, int(poll_seconds)))

    def cancel_job(self, job_id) -> Job:
        """Ask a job (or medical-<n> import) to stop. Held credits come back when it actually stops;
        GPU time already used is still charged."""
        s = str(job_id).strip()
        if re.fullmatch(r"medical-\d+", s):
            n = int(s.split("-", 1)[1])
            res = self._post(f"/jobs/medical-{n}/cancel/")
            if isinstance(res, dict) and res.get("id"):
                return self._job(res)
            return self.job(f"medical-{n}")
        self._post(f"/jobs/{int(s)}/cancel/")
        return self.job(int(s))

    def wait_for(self, job_id: int, poll_seconds: int = 10,
                 timeout_seconds: int = 6 * 3600,
                 on_progress: Optional[Callable[[Job], None]] = None,
                 max_transient_errors: int = 4) -> Job:
        """Block until a job stops, then return it.

        on_progress is called with the Job whenever the progress or message
        changes — use it to print a bar.

        Retries transient poll failures (502/503/504/408/429 or temporary network loss)
        up to `max_transient_errors` consecutive times with bounded backoff, and attaches
        `last_job` to any timeout/transport `TrainoxError` so callers preserve the accepted job.
        """
        started, last = time.time(), None
        last_job: Optional[Job] = None
        transient_streak = 0
        while True:
            try:
                j = self.job(job_id)
                last_job = j
                transient_streak = 0
            except TrainoxError as exc:
                is_transient = (
                    int(getattr(exc, "status", 0) or 0) in (408, 429, 500, 502, 503, 504)
                    or str(getattr(exc, "code", "") or "") in (Code.UNREACHABLE, Code.TIMED_OUT)
                )
                transient_streak += 1
                elapsed = time.time() - started
                if not is_transient or transient_streak > max(0, int(max_transient_errors)) or elapsed >= timeout_seconds:
                    exc.last_job = last_job  # type: ignore[attr-defined]
                    raise
                backoff = min(float(max(1, poll_seconds)), 1.0 * (2 ** (transient_streak - 1)))
                remaining = max(0.0, float(timeout_seconds) - elapsed)
                if remaining <= 0.0:
                    err = TrainoxError(
                        f"Job #{job_id} is still {getattr(last_job, 'status', 'running')} after {timeout_seconds} seconds.",
                        hint=f"It may still finish. Check it later with job({job_id}), or cancel it.",
                        code=Code.TIMED_OUT,
                    )
                    err.last_job = last_job  # type: ignore[attr-defined]
                    raise err from exc
                time.sleep(min(backoff, remaining))
                continue

            if j.finished:
                if on_progress:
                    on_progress(j)
                return j
            stamp = (j.progress, j.message, (j.current_step or {}).get("index"))
            if on_progress and stamp != last:
                on_progress(j)
                last = stamp
            if time.time() - started >= timeout_seconds:
                err = TrainoxError(
                    f"Job #{job_id} is still {j.status} after "
                    f"{timeout_seconds} seconds.",
                    hint="It may still finish. Check it later with "
                         f"job({job_id}), or cancel it.",
                    code=Code.TIMED_OUT)
                err.last_job = last_job  # type: ignore[attr-defined]
                raise err
            time.sleep(poll_seconds)

    def download_job(self, job_id: int, save_to: str) -> str:
        """Save a finished job's output file (trained weights, an export zip)."""
        r = self._request("GET", f"/jobs/{job_id}/download/", stream=True)
        try:
            with open(save_to, "wb") as fh:
                for chunk in r.iter_content(1 << 20):
                    fh.write(chunk)
        except OSError as exc:
            raise TrainoxError(f"Could not write {save_to}: {exc}",
                               code=Code.LOCAL)
        return save_to

    # =======================================================================
    #  9. The review queue
    # =======================================================================
    # -- one place that turns "label"/"segment" into a URL prefix ----------
    @staticmethod
    def _queue_path(kind: str) -> str:
        return ("/auto-label-suggestions" if str(kind).lower().startswith("label")
                else "/auto-seg-suggestions")

    def review_queue(self, project_id: int, kind: str = "label") -> ReviewQueue:
        """Suggestions waiting for a human. kind is "label" or "segment".

        The server returns only PENDING rows, so `total` is what is left to
        review, not everything the run produced.
        """
        rows = self._list(f"{self._queue_path(kind)}/", project=project_id)
        subs = [Suggestion(id=s.get("id", 0),
                           confidence=float(s.get("confidence")
                                            or s.get("score") or 0),
                           image_id=int(s.get("image") or 0),
                           dataset_id=int(s.get("dataset") or 0), raw=s)
                for s in rows]
        return ReviewQueue(project_id=project_id, total=len(subs),
                           suggestions=subs)

    def queue_counts(self, project_id: int) -> Dict[str, int]:
        """How many suggestions are pending in EACH queue.

        Two queues exist and they are easy to confuse: an auto-seg run fills
        the segment one, and asking the label one then reports "empty" — a
        true sentence about the wrong queue, which reads as a false one about
        your work. Anything that reports an empty queue should call this and
        say what is in the other.
        """
        out = {}
        for kind in ("label", "segment"):
            try:
                out[kind] = len(self._list(f"{self._queue_path(kind)}/",
                                           project=project_id))
            except TrainoxError:
                out[kind] = 0
        return out

    def approve_image(self, image_id: int, kind: str = "label",
                      mode: str = "merge", reviewed_one_by_one: bool = True
                      ) -> dict:
        """Approve EVERY pending suggestion on one image, writing real labels.

        Approval is per IMAGE, not per suggestion. There is no endpoint that
        approves one box and leaves its neighbour: the server takes an image
        and turns all of its pending suggestions into labels in one
        transaction. To drop individual boxes first, reject() them.

        mode  "merge"   keep the labels already on the image (default)
              "replace" delete them first

        reviewed_one_by_one says whether a HUMAN LOOKED AT THIS IMAGE. It is
        recorded on every label written, and the held-out integrity report
        reads it to decide whether a val/test score means anything. Pass False
        only when this is one step of a bulk loop — and expect the server to
        refuse on a val or test split, which is the whole point of the flag.
        """
        body = {"image_id": int(image_id), "mode": mode,
                "review": "per_image" if reviewed_one_by_one else "bulk"}
        return self._post(f"{self._queue_path(kind)}/approve-image/", body) or {}

    def approve_images(self, image_ids: List[int], kind: str = "label",
                       mode: str = "merge") -> dict:
        """Approve many images in ONE request. Always counts as a bulk review.

        Refused outright — not partially applied — if any image is in a val or
        test split. A plural endpoint that approved the train half and refused
        the rest would leave you with a result nobody asked for.
        """
        body = {"image_ids": [int(i) for i in image_ids], "mode": mode,
                "review": "bulk"}
        return self._post(f"{self._queue_path(kind)}/approve-images/", body) or {}

    def approve(self, suggestion_id: int, kind: str = "label") -> None:
        """Deprecated: approval cannot be done one suggestion at a time.

        This used to PATCH the suggestion's status to "approved". The server
        accepted it with a 200 and wrote NO LABEL — the row was marked
        approved, it left the queue (which filters on pending), and the box
        was never added to the dataset. Silent, and it looked like success.

        Use approve_image(image_id) instead.
        """
        raise TrainoxError(
            "approve() cannot approve a single suggestion.",
            hint="Approval is per image: every pending suggestion on an image "
                 "becomes a label together. Call "
                 "approve_image(suggestion.image_id, kind). To drop one box "
                 "first, reject(suggestion_id) it, then approve the image.",
            code=Code.LOCAL)

    def reject(self, suggestion_id: int, kind: str = "label") -> None:
        """Throw one suggestion away. This one really is per suggestion."""
        self._request("PATCH", f"{self._queue_path(kind)}/{suggestion_id}/",
                      json_body={"status": "rejected"})

    def reject_images(self, image_ids: List[int], kind: str = "label") -> dict:
        """Throw away every pending suggestion on these images, in one call."""
        return self._post(f"{self._queue_path(kind)}/reject-images/",
                          {"image_ids": [int(i) for i in image_ids]}) or {}

    def heldout_splits(self, project_id: int) -> Dict[int, str]:
        """{dataset_id: "train"|"val"|"test"} for one project.

        Needed before any bulk approve, because val and test are refused and
        the caller should say so BEFORE spending a round trip on a refusal.
        """
        out = {}
        for d in self.datasets(project_id):
            split = str(d.get("split") or "").strip().lower()
            if not split:
                name = str(d.get("name") or "").strip().lower()
                split = name if name in ("train", "val", "test") else "train"
            out[int(d.get("id", 0))] = split
        return out

    def approve_above(self, project_id: int, confidence: float,
                      kind: str = "label", mode: str = "merge",
                      include_heldout: bool = False) -> dict:
        """Take the confident work; leave the rest for a person.

        Approval is per image, so "everything above 0.8" cannot mean "these
        boxes". It means: on each image, throw away the suggestions below the
        line, then approve what is left. That is what a person does by hand,
        and it is what this does — reject first, approve after.

        An image whose every suggestion is below the line is left completely
        alone: nothing is rejected and nothing is approved, because deleting
        someone's whole queue is not what "approve the good ones" means.

        val and test are SKIPPED and reported, not approved. Bulk approval on
        a held-out split is refused by the server on purpose: those splits
        exist to be looked at, and a rubber-stamped test set makes the score
        it produces worthless. include_heldout=True does not override that —
        nothing here can — it only makes the attempt so you see the refusal.

        Returns
        -------
        {"approved": n, "labels_created": n, "images": n, "rejected": n,
         "skipped_heldout": n, "untouched_images": n}
        """
        queue = self.review_queue(project_id, kind=kind)
        if not queue.suggestions:
            return {"approved": 0, "labels_created": 0, "images": 0,
                    "rejected": 0, "skipped_heldout": 0, "untouched_images": 0}

        splits = self.heldout_splits(project_id)
        by_image: Dict[int, List[Suggestion]] = {}
        for s in queue.suggestions:
            by_image.setdefault(s.image_id, []).append(s)

        to_approve, to_reject, skipped, untouched = [], [], 0, 0
        for image_id, subs in by_image.items():
            good = [s for s in subs if s.confidence >= confidence]
            if not good:
                untouched += 1          # leave the whole image alone
                continue
            ds = subs[0].dataset_id
            if splits.get(ds, "train") in ("val", "test") and not include_heldout:
                skipped += 1
                continue
            to_reject += [s.id for s in subs if s.confidence < confidence]
            to_approve.append(image_id)

        for sid in to_reject:
            try:
                self.reject(sid, kind=kind)
            except TrainoxError:
                pass

        result = {"approved": 0, "labels_created": 0, "images": 0}
        if to_approve:
            result = self.approve_images(to_approve, kind=kind, mode=mode)
        result.setdefault("images", len(to_approve))
        result["rejected"] = len(to_reject)
        result["skipped_heldout"] = skipped
        result["untouched_images"] = untouched
        return result

    # =======================================================================
    #  10. Whole tasks — the reason this library exists
    # =======================================================================
    UPLOAD_LEDGER = ".trainox-upload.json"
    _OK_EXT = {".jpg", ".jpeg", ".png", ".webp"}
    _MAX_BYTES = 15 * 1024 * 1024

    # -- looking at a folder and working out what it is ---------------------

    SPLIT_NAMES = {"train": "train", "val": "val", "valid": "val",
                   "validation": "val", "test": "test"}

    def detect_dataset(self, path: str) -> "Layout":
        """Work out what is in a folder, without asking the user.

        The brief for this is one sentence: "the user should not have to tell
        the CLI whether labels exist when the structure can be detected".

        Four shapes cover essentially every YOLO export in the wild:

            images/train/a.jpg + labels/train/a.txt     split folders
            train/images/a.jpg + train/labels/a.txt     the other nesting
            images/a.jpg       + labels/a.txt           no splits
            a.jpg              + a.txt                  everything loose

        and the fifth shape is "a pile of pictures", which is not a YOLO
        dataset at all and must still import — that is what the server-side
        change in v83 made possible.

        Pairing is by STEM, the same rule the importer uses, so what this
        promises and what the server does cannot drift: `a.jpg` pairs with
        `a.txt` wherever either one sits.
        """
        path = os.path.expanduser(str(path or "").strip().strip('"'))
        if not os.path.isdir(path):
            raise TrainoxError(f"No such folder: {path}", code=Code.LOCAL)

        images: List[str] = []
        labels: Dict[str, str] = {}
        class_file = ""
        for root, _dirs, files in os.walk(path):
            for name in files:
                full = os.path.join(root, name)
                ext = os.path.splitext(name)[1].lower()
                if ext in self._OK_EXT:
                    images.append(full)
                elif ext == ".txt":
                    labels[os.path.splitext(name)[0]] = full
                    if name.lower() in ("classes.txt", "obj.names"):
                        class_file = full
                elif ext in (".yaml", ".yml") and not class_file:
                    class_file = full

        if not images:
            raise TrainoxError(
                f"No images in {path}",
                hint="Looked for " + ", ".join(sorted(self._OK_EXT))
                     + " in that folder and everything under it.",
                code=Code.LOCAL)

        paired = {im for im in images
                  if os.path.splitext(os.path.basename(im))[0] in labels}

        # The split each image belongs to, from its path. Unknown -> train,
        # which is what the server does with an unlabelled folder too.
        by_split: Dict[str, int] = {}
        for im in images:
            by_split[self._split_of(path, im)] = by_split.get(
                self._split_of(path, im), 0) + 1

        kind = "none"
        if paired:
            kinds = set()
            for im in list(paired)[:40]:
                stem = os.path.splitext(os.path.basename(im))[0]
                try:
                    with open(labels[stem], encoding="utf-8", errors="replace") as fh:
                        text = fh.read(_LABEL_PEEK)
                except OSError:
                    continue
                for line in text.splitlines():
                    row = self._parse_yolo_line(line)
                    if row:
                        kinds.add("polygons" if row[5] else "boxes")
            kind = "mixed" if len(kinds) > 1 else (kinds.pop() if kinds else "none")

        return Layout(root=path, images=len(images), labeled=len(paired),
                      annotations=kind, splits=by_split,
                      class_names_file=class_file,
                      total_bytes=sum(_size_of(p) for p in images))

    def _split_of(self, root: str, image_path: str) -> str:
        """train/val/test from the path, or "train" when it says nothing."""
        rel = os.path.relpath(image_path, root).replace("\\", "/")
        for seg in rel.split("/")[:-1]:
            hit = self.SPLIT_NAMES.get(seg.strip().lower())
            if hit:
                return hit
        return "train"

    #: Server default is DATASET_IMPORT_MAX_ZIP_MB (2 GB). Staying under it
    #: here means a big dataset is split into several imports instead of being
    #: refused after the whole thing has been uploaded.
    _ZIP_CHUNK_BYTES = 1500 * 1024 * 1024

    def import_dataset(self, project_id: int, folder: str,
                       split: str = "", layout: Optional["Layout"] = None,
                       on_progress=None, chunk_mb: int = 0,
                       parallel: int = 1) -> List[Job]:
        """Send a folder to the server's importer: images AND annotations.

        This is the good path, and it is worth saying why it beats posting
        images one at a time to /images/ the way upload_folder does:

          * the server reads labels/, data.yaml and the split folders, so
            annotations and classes arrive with the images rather than in a
            second pass the user has to remember;
          * it is ONE request instead of N, over a link that may be slow;
          * the work then runs in the always-on import thread, concurrently
            (DATASET_IMPORT_IMAGE_WORKERS), and survives the CLI being closed.

        `split` narrows to one of train/val/test. Without it everything goes,
        each image landing in the split its path implies.

        Returns one Job per archive — more than one only when the dataset is
        too big for a single upload.
        """
        # A .zip is the dataset: send it as it is. Re-zipping it would spend
        # another 10 GB of disk and CPU to produce a different file.
        if os.path.isfile(folder) and folder.lower().endswith(".zip"):
            return [self._post_zip(project_id, folder, on_progress, 1, 1,
                                   chunk_mb=chunk_mb, parallel=parallel)]

        layout = layout or self.detect_dataset(folder)
        picked = [
            p for p in _walk_images(layout.root, self._OK_EXT)
            if not split or self._split_of(layout.root, p) == split
        ]
        if not picked:
            known = ", ".join(sorted(layout.splits)) or "none"
            raise TrainoxError(
                f"No images in the '{split}' split of {layout.root}.",
                hint=f"Splits found there: {known}. The split comes from the "
                     f"folder names in the path (images/train/…, train/…).",
                code=Code.LOCAL)

        # One archive, uploaded in parts. The old 1.5 GB re-zip split existed
        # only because one POST had to stay under DATASET_IMPORT_MAX_ZIP_MB;
        # the chunked route has no such reason to cut the dataset up.
        zip_path = self._build_zip(layout, picked, split)
        try:
            return [self._post_zip(project_id, zip_path, on_progress, 1,
                                   len(picked), chunk_mb=chunk_mb,
                                   parallel=parallel)]
        finally:
            try:
                os.remove(zip_path)
            except OSError:
                pass

    def _chunk(self, images: List[str], layout: "Layout"):
        """Group images into archives that fit under the server's zip cap."""
        batch: List[str] = []
        size = 0
        for path in images:
            n = _size_of(path)
            if batch and size + n > self._ZIP_CHUNK_BYTES:
                yield batch
                batch, size = [], 0
            batch.append(path)
            size += n
        if batch:
            yield batch

    def _build_zip(self, layout: "Layout", images: List[str],
                   split: str) -> str:
        """Write a temp zip in the layout the importer expects.

        Rewritten into images/<split>/… + labels/<split>/… rather than copied
        verbatim, because the source may use any of the four nestings
        detect_dataset() understands and the server understands one. Doing the
        translation here means a dataset that LOOKS importable to the CLI
        actually is.
        """
        import tempfile
        import zipfile

        fd, zip_path = tempfile.mkstemp(prefix="trainox-upload-", suffix=".zip")
        os.close(fd)
        labels = _label_index(layout.root)
        # V102 P7.2 — FOLDER-PER-CLASS survives the rewrite. The normalisation below flattens every
        # picture into images/<split>/<name>, which destroys exactly the structure a classification
        # archive carries (its directory names ARE the labels). Detected with the server's own rule:
        # no label files, no yaml, every picture one level under >= 2 non-YOLO sibling directories.
        cls_dir_of: Dict[str, str] = {}
        if not labels and not layout.class_names_file:
            yolo_words = {"images", "labels", "train", "val", "valid", "test"}
            dirs = set()
            for path in images:
                rel = os.path.relpath(path, layout.root).replace(os.sep, "/")
                parts = rel.split("/")
                if len(parts) < 2 or parts[0].lower() in yolo_words:
                    cls_dir_of = {}
                    break
                dirs.add(parts[0])
                cls_dir_of[path] = parts[0]
            if len(dirs) < 2:
                cls_dir_of = {}
        try:
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED,
                                 compresslevel=1) as zf:
                # compresslevel=1: JPEGs and PNGs are already compressed, so
                # anything higher spends CPU to save almost nothing and makes
                # the upload start later.
                if layout.class_names_file:
                    zf.write(layout.class_names_file,
                             os.path.basename(layout.class_names_file))
                for path in images:
                    if cls_dir_of:
                        zf.write(path, f"{cls_dir_of[path]}/{os.path.basename(path)}")
                        continue
                    stem = os.path.splitext(os.path.basename(path))[0]
                    where = split or self._split_of(layout.root, path)
                    zf.write(path, f"images/{where}/{os.path.basename(path)}")
                    lbl = labels.get(stem)
                    if lbl:
                        zf.write(lbl, f"labels/{where}/{stem}.txt")
        except OSError as exc:
            try:
                os.remove(zip_path)
            except OSError:
                pass
            raise TrainoxError(f"Could not build the upload archive: {exc}",
                               code=Code.LOCAL)
        return zip_path

    def _post_zip(self, project_id: int, zip_path: str, on_progress,
                  part: int, total_images: int, chunk_mb: int = 0,
                  parallel: int = 1, purpose: str = "dataset_import",
                  dataset_id: int = 0) -> Job:
        """Send an archive in parts and queue the import.

        The parts are idempotent, so retrying one is correct — unlike the
        legacy single request, which is why `_request` still never retries a
        `files=` upload. `complete` is idempotent too and returns the same job.
        """
        r = self._transfer_zip(zip_path, purpose=purpose,
                               project_id=project_id, dataset_id=dataset_id,
                               chunk_mb=chunk_mb, parallel=parallel,
                               on_progress=on_progress)
        job = self._job(r.get("job") if isinstance(r, dict) and "job" in r else r)
        job.summary = (r or {}).get("summary") or {}
        return job

    _CHUNK_ATTEMPTS = 5

    def _transfer_zip(self, zip_path: str, *, purpose: str,
                      project_id: int = 0, dataset_id: int = 0,
                      chunk_mb: int = 0, parallel: int = 1,
                      on_progress=None) -> dict:
        """init → missing parts → complete. Returns the server's 202 body."""
        import hashlib
        import threading

        size = _size_of(zip_path)
        name = os.path.basename(zip_path)
        st = os.stat(zip_path)
        body = {
            "purpose": purpose,
            "filename": name,
            "size": int(size),
            "fingerprint": f"{name}:{int(size)}:{int(st.st_mtime)}",
        }
        try:
            body["declared_image_count"] = self._zip_image_count(zip_path)
        except zipfile.BadZipFile:
            pass  # The server also validates the assembled archive.
        if purpose == "dataset_import":
            body["project_id"] = int(project_id)
        else:
            body["dataset_id"] = int(dataset_id)
        if int(chunk_mb or 0) > 0:
            body["chunk_mb"] = int(chunk_mb)
        # Hashing 10 GB before the first byte arrives delays the upload for
        # no gain: the server hashes every part it stores and the assembled
        # file. Below half a gigabyte the whole-file check is cheap, so use it.
        if size <= 512 * 1024 * 1024:
            h = hashlib.sha256()
            with open(zip_path, "rb") as fh:
                for piece in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(piece)
            body["sha256"] = h.hexdigest()

        init = self._request("POST", "/uploads/", json_body=body) or {}
        upload_id = str(init.get("upload_id") or "")
        chunk = int(init.get("chunk_size") or 0)
        total = int(init.get("total_chunks") or 0)
        if not upload_id or chunk <= 0 or total <= 0:
            raise TrainoxError(
                "The server did not open an upload session.",
                hint="Check that this server has the chunked-upload routes "
                     "(POST /api/v1/uploads/).",
                code=Code.BAD_REQUEST, detail=init)

        have = set(int(i) for i in (init.get("received") or []))
        done_bytes = 0
        for i in have:
            done_bytes += min(chunk, max(0, int(size) - i * chunk))
        lock = threading.Lock()
        started = time.time()
        sent = 0

        def emit() -> None:
            if not on_progress:
                return
            elapsed = max(0.001, time.time() - started)
            speed = done_bytes / elapsed
            info = {
                "bytes": done_bytes,
                "total_bytes": int(size),
                "parts_done": len(have),
                "parts_total": total,
                "speed_bps": speed,
                "eta_seconds": ((int(size) - done_bytes) / speed) if speed else 0,
                "resumed": bool(have),
            }
            try:
                on_progress("upload", len(have), total, info)
            except TypeError:
                # A callback written against the old three arguments.
                on_progress("upload", 1, int(size))

        def send_part(index: int) -> None:
            nonlocal done_bytes, sent
            offset = index * chunk
            want = min(chunk, max(0, int(size) - offset))
            with open(zip_path, "rb") as fh:
                fh.seek(offset)
                piece = fh.read(want)
            if len(piece) != want:
                raise TrainoxError(
                    f"Could not read part {index} of {zip_path}.",
                    hint="The file changed while it was being uploaded.",
                    code=Code.LOCAL)
            headers = {
                "Content-Type": "application/zip",
                "X-Chunk-SHA256": hashlib.sha256(piece).hexdigest(),
            }
            last = None
            for attempt in range(self._CHUNK_ATTEMPTS):
                try:
                    r = requests.put(
                        f"{self.base_url}/uploads/{upload_id}/chunks/{index}/",
                        data=piece, headers={**dict(self._s.headers), **headers},
                        timeout=max(self.timeout, 300),
                    )
                except requests.RequestException as exc:
                    last = exc
                    if attempt < self._CHUNK_ATTEMPTS - 1:
                        time.sleep(min(30.0, 1.5 * (attempt + 1)))
                        continue
                    raise TrainoxError(
                        "The connection dropped while sending a part.",
                        hint=f"The upload session {upload_id} is kept on the "
                             "server: run the same command again and only the "
                             "missing parts are sent.",
                        code=Code.UNREACHABLE, detail=str(exc))
                if r.status_code in (429, 500, 502, 503, 504) and attempt < self._CHUNK_ATTEMPTS - 1:
                    try:
                        wait = float(r.headers.get("Retry-After") or (1.5 * (attempt + 1)))
                    except ValueError:
                        wait = 1.5 * (attempt + 1)
                    time.sleep(min(60.0, wait))
                    continue
                if r.status_code >= 400:
                    raise self._explain(r, "PUT", f"/uploads/{upload_id}/chunks/{index}/")
                with lock:
                    done_bytes += want
                    sent += 1
                    have.add(index)
                emit()
                return
            raise TrainoxError("A part could not be sent.", code=Code.SERVER_ERROR,
                               detail=str(last))

        missing = [i for i in range(total) if i not in have]
        emit()
        if int(parallel or 1) > 1 and len(missing) > 1:
            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(max_workers=min(8, int(parallel))) as pool:
                list(pool.map(send_part, missing))
        else:
            for i in missing:
                send_part(i)

        out = self._request("POST", f"/uploads/{upload_id}/complete/") or {}
        if on_progress:
            try:
                on_progress("upload", total, total,
                            {"bytes": int(size), "total_bytes": int(size),
                             "parts_done": total, "parts_total": total,
                             "speed_bps": 0, "eta_seconds": 0,
                             "resumed": bool(have), "sent": sent})
            except TypeError:
                on_progress("upload", 1, int(size))
        return out

    def upload_folder(self, folder: str, project: str, dataset: str = "train",
                      split: str = "", on_progress=None) -> UploadResult:
        """Upload a folder of images. Finds or creates the project. Needs `write`.

        Safe to run again: a small ledger (.trainox-upload.json) is written
        beside your images, and files already sent are skipped.

        It has to be a local ledger because THE API DOES NOT KEEP YOUR
        FILENAME — a direct upload is stored under a generated uuid, so the
        server cannot answer "do you already have img_0042.jpg?". The ledger
        is also the filename -> image-id map that import_labels_csv() needs.
        """
        if not os.path.isdir(folder):
            raise TrainoxError(f"No such folder: {folder}", code=Code.LOCAL)

        p = self.find_project(project) or self.create_project(project)
        ds = self.create_dataset(p["id"], dataset, split=split or dataset)

        path = os.path.join(folder, self.UPLOAD_LEDGER)
        book = {}
        if os.path.exists(path):
            try:
                book = json.load(open(path, encoding="utf-8"))
            except (ValueError, OSError):
                book = {}
        scope = f"{self.base_url}|{ds['id']}"
        done_map = book.setdefault(scope, {})

        def save():
            try:
                tmp = path + ".tmp"
                json.dump(book, open(tmp, "w", encoding="utf-8"), indent=1)
                os.replace(tmp, path)      # atomic: ctrl-c cannot half-write it
            except OSError:
                pass

        files = sorted(f for f in os.listdir(folder)
                       if os.path.splitext(f)[1].lower() in self._OK_EXT)
        todo = [f for f in files if f not in done_map]

        sent = big = failed = 0
        stopped = ""

        # v83 — this loop used to be one POST after another, waiting out a
        # full round trip per image. Over a link with 200 ms of latency that
        # is 200 ms of nothing per photo, and a 5,000-image folder spends
        # seventeen minutes idle.
        #
        # TRAINOX_UPLOAD_WORKERS sets the width; 1 restores the old behaviour
        # exactly, including the order. It is an env var rather than an
        # argument because the right number depends on the link, not on the
        # program — the same script runs from a laptop on hotel wifi and from
        # a machine in a datacentre.
        #
        # The LEDGER is what makes this safe to parallelise: it is written
        # only by this thread, from completed results, so a Ctrl-C can leave
        # uploads unrecorded (they upload again next run) but can never record
        # an upload that did not happen.
        import concurrent.futures as _cf

        workers = _env_int("TRAINOX_UPLOAD_WORKERS", 4, 1, 16)
        done_count = 0

        def _send(name: str):
            full = os.path.join(folder, name)
            if os.path.getsize(full) > self._MAX_BYTES:
                return name, None, None
            return name, self.upload_image(ds["id"], full), None

        try:
            with _cf.ThreadPoolExecutor(max_workers=workers) as pool:
                # Submitted in windows rather than all at once: on a storage
                # limit the run has to stop, and there is no point uploading
                # 4,000 more images while finding that out.
                queue = list(todo)
                inflight = {}
                while queue or inflight:
                    while queue and len(inflight) < workers * 2 and not stopped:
                        nm = queue.pop(0)
                        inflight[pool.submit(_send, nm)] = nm
                    if not inflight:
                        break
                    finished, _ = _cf.wait(list(inflight),
                                           return_when=_cf.FIRST_COMPLETED)
                    for fut in finished:
                        inflight.pop(fut, None)
                        try:
                            name, img, _ = fut.result()
                        except TrainoxError as exc:
                            if exc.code in (Code.STORAGE_FULL, Code.IMAGE_LIMIT):
                                stopped = exc.message
                                queue = []
                            else:
                                failed += 1
                            continue
                        if img is None:
                            big += 1
                            continue
                        done_map[name] = img["id"]
                        sent += 1
                        done_count += 1
                        if on_progress and (done_count % 10 == 0
                                            or done_count == len(todo)):
                            on_progress(done_count, len(todo))
                        if done_count % 25 == 0:
                            save()
        finally:
            save()

        return UploadResult(project_id=p["id"], dataset_id=ds["id"],
                            uploaded=sent, skipped=len(files) - len(todo),
                            too_big=big, failed=failed,
                            total_in_project=self.count_images(p["id"]),
                            stopped_early=stopped)

    # -- reading YOLO .txt labels -------------------------------------------
    CLASS_FILES = ("classes.txt", "obj.names", "data.yaml", "data.yml")

    def _class_names(self, folder: str,
                     given: Optional[List[str]]) -> Tuple[List[str], str]:
        """Work out what the class INDEXES in the .txt files mean.

        This is the first place a YOLO import loses meaning, and it is worth
        being explicit about. A .txt line starts with a NUMBER:

            0 0.51 0.44 0.30 0.62

        The word "dog" is not in that file. It lives in a sidecar —
        classes.txt, obj.names, or the `names:` block of data.yaml — and if
        that sidecar is missing there is no way to recover it. Everything
        becomes class_0, class_1, and someone has to rename them by hand
        later, guessing which was which.

        Order matters as much as spelling: the index IS the position in the
        list. A names file whose order differs from the one used at labelling
        time silently relabels the whole dataset.
        """
        if given:
            return [str(n).strip() for n in given if str(n).strip()], "the class_names argument"

        for name in self.CLASS_FILES:
            p = os.path.join(folder, name)
            if not os.path.isfile(p):
                continue
            try:
                text = open(p, encoding="utf-8").read()
            except OSError:
                continue
            if name.endswith((".yaml", ".yml")):
                names = self._names_from_yaml(text)
                if names:
                    return names, name
            else:
                names = [l.strip() for l in text.splitlines() if l.strip()]
                if names:
                    return names, name

        # also look one level up — the usual layout is
        #   dataset/data.yaml, dataset/labels/train/*.txt
        parent = os.path.dirname(os.path.abspath(folder))
        for up in (parent, os.path.dirname(parent)):
            for name in self.CLASS_FILES:
                p = os.path.join(up, name)
                if os.path.isfile(p):
                    try:
                        text = open(p, encoding="utf-8").read()
                    except OSError:
                        continue
                    names = (self._names_from_yaml(text)
                             if name.endswith((".yaml", ".yml"))
                             else [l.strip() for l in text.splitlines() if l.strip()])
                    if names:
                        return names, os.path.join(os.path.basename(up), name)
        return [], ""

    @staticmethod
    def _names_from_yaml(text: str) -> List[str]:
        """`names:` out of a data.yaml, without a yaml dependency.

        Both shapes in the wild are handled:
            names: ['dog', 'cat']            (a flow list, older Ultralytics)
            names:                           (a block map, current)
              0: dog
              1: cat
        The map form is read by index, not by order of appearance, because
        nothing guarantees they are written in order.
        """
        flow = re.search(r"^\s*names\s*:\s*\[(.*?)\]", text, re.S | re.M)
        if flow:
            return [p.strip().strip("'\"") for p in flow.group(1).split(",")
                    if p.strip().strip("'\"")]
        block = re.search(r"^\s*names\s*:\s*$", text, re.M)
        if not block:
            return []
        found: Dict[int, str] = {}
        for line in text[block.end():].splitlines():
            if line.strip() and not line.startswith((" ", "\t")):
                break            # dedent — the names block ended
            m = re.match(r"\s+(\d+)\s*:\s*(.+?)\s*$", line)
            if m:
                found[int(m.group(1))] = m.group(2).strip().strip("'\"")
            elif re.match(r"\s+-\s*(.+)", line):
                found[len(found)] = re.match(r"\s+-\s*(.+)", line).group(1).strip().strip("'\"")
        return [found[i] for i in sorted(found)] if found else []

    @staticmethod
    def _parse_yolo_line(line: str):
        """One .txt row -> (class_index, x, y, w, h, polygon_or_None).

        Two shapes share the file format and are told apart by how many
        numbers follow the class index:

            5 numbers      a box:      cls xc yc w h
            >= 6, even     a polygon:  cls x1 y1 x2 y2 x3 y3 ...

        Everything is normalised 0..1. For a polygon the bounding box is
        computed from the points' extent, because this API stores a box on
        every label and hangs the outline off it in `extra`.

        A 6th number after a box is YOLO's prediction confidence. It is read
        and dropped — this API has no field for it, and inventing one would
        make an imported prediction look like a human's work.
        """
        parts = line.replace(",", " ").split()
        if len(parts) < 5:
            return None
        try:
            cls = int(float(parts[0]))
            nums = [float(p) for p in parts[1:]]
        except ValueError:
            return None

        if len(nums) in (4, 5):                       # box (+ optional conf)
            x, y, w, h = nums[:4]
            return cls, x, y, w, h, None

        if len(nums) >= 6 and len(nums) % 2 == 0:     # polygon
            pts = [[nums[i], nums[i + 1]] for i in range(0, len(nums), 2)]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
            return (cls, (x1 + x2) / 2, (y1 + y2) / 2,
                    max(x2 - x1, 1e-6), max(y2 - y1, 1e-6), pts)
        return None

    def import_label_rows(self, rows: List[dict], project_id: int, *, dataset_id: int = 0) -> dict:
        """Bulk-import JSON label rows (boxes and/or polygons) strictly scoped to `project_id` (and optional `dataset_id`).

        Each row accepts:
          - `image` or `image_id` (int, must belong to `project_id` and `dataset_id` when given)
          - `label` / `class_id` (int id in `project_id`) OR `class` / `class_name` (str name in `project_id`)
          - box coordinates (`x_center`, `y_center`, `width`, `height` in 0..1) and/or polygon coordinates
            (`extra.polygons`, `polygons`, `polygon`, or `points` as normalized [x, y] pairs).
        """
        if not isinstance(rows, list):
            raise TrainoxError("Label import JSON must be a list of label objects.", code="bad_input")
        pid = int(project_id)
        did = int(dataset_id) if dataset_id else 0
        if not rows:
            return {
                "ok": True,
                "project_id": pid,
                "dataset_id": did or None,
                "images": 0,
                "created": 0,
                "boxes": 0,
                "polygons": 0,
            }

        # Collect active image IDs belonging to this project (and dataset, if scoped)
        valid_images = set()
        page = 1
        while True:
            pg = self.images(pid, page=page, page_size=200, dataset_id=did or None)
            batch = pg.get("results") if isinstance(pg, dict) else (pg if isinstance(pg, list) else [])
            for im in batch:
                if isinstance(im, dict) and im.get("id") is not None:
                    valid_images.add(int(im["id"]))
            if not isinstance(pg, dict) or not pg.get("next") or not batch:
                break
            page += 1

        # Build class lookup within this project
        cls_rows = self.classes(pid)
        valid_class_ids = {int(c["id"]) for c in cls_rows if isinstance(c, dict) and c.get("id") is not None}
        class_by_name = {
            str(c.get("name") or "").strip().casefold(): int(c["id"])
            for c in cls_rows
            if isinstance(c, dict) and c.get("id") is not None
        }

        by_image: Dict[int, List[dict]] = {}
        box_count = 0
        poly_count = 0
        for idx, raw in enumerate(rows):
            if not isinstance(raw, dict):
                raise TrainoxError(f"Row #{idx} is not a JSON object.", code="bad_input")
            raw_img = raw.get("image") if raw.get("image") is not None else raw.get("image_id")
            if raw_img is None or isinstance(raw_img, bool):
                raise TrainoxError(f"Row #{idx} is missing required 'image' / 'image_id'.", code="bad_input")
            try:
                img_id = int(raw_img)
            except (TypeError, ValueError):
                raise TrainoxError(f"Row #{idx} has invalid image id {raw_img!r}.", code="bad_input")
            if img_id not in valid_images:
                scope_desc = f"project #{pid}" + (f" / dataset #{did}" if did else "")
                raise TrainoxError(
                    f"Image #{img_id} does not belong to {scope_desc}.",
                    hint="Every imported label row must target an active image inside the selected project.",
                    code="cross_project_image",
                )

            raw_cls = raw.get("label")
            if raw_cls is None:
                raw_cls = raw.get("class_id")
            if raw_cls is None:
                raw_cls = raw.get("class") if raw.get("class") is not None else raw.get("class_name")
            if raw_cls is None or isinstance(raw_cls, bool):
                raise TrainoxError(f"Row #{idx} is missing 'label' / 'class_id' / 'class_name'.", code="bad_input")
            if isinstance(raw_cls, int) or (isinstance(raw_cls, str) and raw_cls.strip().isdigit()):
                cid = int(raw_cls)
                if cid not in valid_class_ids:
                    raise TrainoxError(
                        f"Class id {cid} in row #{idx} does not exist in project #{pid}.",
                        hint=f"List classes with: classes -p #{pid}",
                        code="bad_input",
                    )
            else:
                cname = str(raw_cls).strip()
                ckey = cname.casefold()
                if ckey not in class_by_name:
                    created_cls = self.create_class(pid, cname)
                    class_by_name[ckey] = int(created_cls["id"])
                    valid_class_ids.add(int(created_cls["id"]))
                cid = class_by_name[ckey]

            extra = dict(raw.get("extra")) if isinstance(raw.get("extra"), dict) else {}
            polys = None
            if isinstance(extra.get("polygons"), list) and extra["polygons"]:
                polys = extra["polygons"]
            elif isinstance(raw.get("polygons"), list) and raw["polygons"]:
                polys = raw["polygons"]
            elif isinstance(raw.get("polygon"), list) and raw["polygon"]:
                p0 = raw["polygon"]
                polys = [p0] if (p0 and isinstance(p0[0], (list, tuple)) and len(p0[0]) == 2 and not isinstance(p0[0][0], (list, tuple))) else p0
            elif isinstance(raw.get("points"), list) and raw["points"]:
                polys = [raw["points"]]

            if polys:
                norm_polys = []
                all_x: List[float] = []
                all_y: List[float] = []
                for ring in polys:
                    if not isinstance(ring, (list, tuple)) or len(ring) < 3:
                        raise TrainoxError(f"Row #{idx} polygon must have at least 3 [x, y] points.", code="bad_input")
                    pts = [[max(0.0, min(1.0, float(pt[0]))), max(0.0, min(1.0, float(pt[1])))] for pt in ring]
                    norm_polys.append(pts)
                    all_x.extend(p[0] for p in pts)
                    all_y.extend(p[1] for p in pts)
                extra["polygons"] = norm_polys
                x0, x1 = min(all_x), max(all_x)
                y0, y1 = min(all_y), max(all_y)
                xc = float(raw.get("x_center")) if raw.get("x_center") is not None else (x0 + x1) / 2.0
                yc = float(raw.get("y_center")) if raw.get("y_center") is not None else (y0 + y1) / 2.0
                bw = float(raw.get("width")) if raw.get("width") is not None else max(x1 - x0, 1e-4)
                bh = float(raw.get("height")) if raw.get("height") is not None else max(y1 - y0, 1e-4)
                poly_count += 1
            else:
                try:
                    xc = float(raw["x_center"])
                    yc = float(raw["y_center"])
                    bw = float(raw["width"])
                    bh = float(raw["height"])
                except (KeyError, TypeError, ValueError):
                    raise TrainoxError(
                        f"Row #{idx} needs x_center, y_center, width, height (or polygon points).",
                        code="bad_input",
                    )
                box_count += 1

            by_image.setdefault(img_id, []).append({
                "label": cid,
                "x_center": xc,
                "y_center": yc,
                "width": bw,
                "height": bh,
                "extra": extra,
            })

        total_created = 0
        for img_id, items in by_image.items():
            for i in range(0, len(items), 500):
                res = self.add_labels(img_id, items[i:i + 500])
                total_created += int(res.get("created") or len(items[i:i + 500])) if isinstance(res, dict) else len(items[i:i + 500])

        return {
            "ok": True,
            "project_id": pid,
            "dataset_id": did or None,
            "images": len(by_image),
            "created": total_created,
            "boxes": box_count,
            "polygons": poly_count,
        }

    def import_labels(self, path, project_id: int,
                      images_folder: str = "",
                      class_names: Optional[List[str]] = None,
                      allow_duplicates: bool = False,
                      on_progress=None,
                      dataset_id: int = 0):
        """Import labels from YOLO .txt files, a CSV, a JSON file, or a list of JSON label rows. Needs a `write` key.

            tx.import_labels("./labels", 42)          # a folder of .txt files
            tx.import_labels("./data.yaml", 42)       # a YOLO dataset
            tx.import_labels("./boxes.csv", 42)       # a CSV
            tx.import_labels("./labels.json", 42)     # bulk JSON rows (boxes / polygons)
            tx.import_labels(rows_list, 42)           # in-memory JSON label rows
        """
        if isinstance(path, list):
            return self.import_label_rows(path, project_id, dataset_id=dataset_id)

        if not os.path.exists(path):
            raise TrainoxError(f"No such file or folder: {path}", code=Code.LOCAL)

        if os.path.isfile(path) and path.lower().endswith(".json"):
            with open(path, encoding="utf-8") as fh:
                rows = json.load(fh)
            return self.import_label_rows(rows, project_id, dataset_id=dataset_id)

        if os.path.isfile(path) and path.lower().endswith(".csv"):
            return self.import_labels_csv(path, project_id,
                                          images_folder=images_folder,
                                          allow_duplicates=allow_duplicates,
                                          on_progress=on_progress)
        return self._import_yolo(path, project_id, images_folder=images_folder,
                                 class_names=class_names,
                                 allow_duplicates=allow_duplicates,
                                 on_progress=on_progress)

    def _import_yolo(self, path: str, project_id: int, images_folder: str,
                     class_names: Optional[List[str]],
                     allow_duplicates: bool, on_progress) -> ImportResult:
        # ---- where are the .txt files -----------------------------------
        if os.path.isfile(path):                       # pointed at data.yaml
            root = os.path.dirname(os.path.abspath(path)) or "."
            given = self._names_from_yaml(open(path, encoding="utf-8").read())
            names, names_from = ((given, os.path.basename(path)) if given
                                 else self._class_names(root, class_names))
            folder = root
        else:
            folder = path
            names, names_from = self._class_names(folder, class_names)

        txts: List[str] = []
        for dirpath, _dirs, files in os.walk(folder):
            for f in files:
                if f.lower().endswith(".txt") and f not in self.CLASS_FILES:
                    txts.append(os.path.join(dirpath, f))
        txts.sort()
        if not txts:
            raise TrainoxError(
                f"No .txt label files found under {folder}",
                hint="Point this at the folder holding your YOLO .txt files, "
                     "at the dataset's data.yaml, or at a .csv file.",
                code=Code.LOCAL)

        # ---- stem -> image id --------------------------------------------
        by_stem: Dict[str, int] = {}
        ledger_dir = images_folder or folder
        for cand in (ledger_dir, os.path.dirname(os.path.abspath(folder)),
                     os.path.join(os.path.dirname(os.path.abspath(folder)), "images")):
            lp = os.path.join(cand, self.UPLOAD_LEDGER)
            if os.path.isfile(lp):
                try:
                    for mapping in json.load(open(lp, encoding="utf-8")).values():
                        for fname, img_id in mapping.items():
                            by_stem.setdefault(os.path.splitext(fname)[0], img_id)
                except (ValueError, OSError):
                    pass
        if not by_stem:
            for img in self.all_images(project_id):
                url = img.get("image")
                if url:
                    tail = str(url).split("?")[0].rsplit("/", 1)[-1]
                    by_stem.setdefault(os.path.splitext(tail)[0], img["id"])

        # ---- classes ------------------------------------------------------
        existing = {c["name"].lower(): c["id"] for c in self.classes(project_id)}
        created: List[str] = []

        def class_id_for(index: int) -> int:
            name = (names[index] if 0 <= index < len(names)
                    else f"class_{index}").strip().lower()
            if name not in existing:
                existing[name] = self.create_class(project_id, name)["id"]
                created.append(name)
            return existing[name]

        # ---- what is already there ---------------------------------------
        already = set()
        if not allow_duplicates:
            per_ds: Dict[int, List[int]] = {}
            for img in self.all_images(project_id):
                per_ds.setdefault(img["dataset"], []).append(img["id"])
            for ds_id, ids in per_ds.items():
                for i in range(0, len(ids), 500):
                    for img_id, boxes in self.labels_of(
                            project_id, ds_id, ids[i:i + 500]).items():
                        for b in boxes:
                            already.add(self._fingerprint(
                                int(img_id), b["label"], b["x_center"],
                                b["y_center"], b["width"], b["height"],
                                (b.get("extra") or {}).get("polygons")))

        # ---- import -------------------------------------------------------
        added = dup = missing = bad = refused = 0
        boxes = polys = empty = unreadable = 0
        for n, txt in enumerate(txts, 1):
            stem = os.path.splitext(os.path.basename(txt))[0]
            try:
                rows = [l for l in open(txt, encoding="utf-8").read().splitlines()
                        if l.strip()]
            except (OSError, UnicodeDecodeError):
                unreadable += 1
                continue
            if not rows:
                empty += 1                 # a negative sample; nowhere to put it
                continue
            image_id = by_stem.get(stem)
            if image_id is None:
                missing += len(rows)
                continue
            for line in rows:
                parsed = self._parse_yolo_line(line)
                if parsed is None:
                    bad += 1
                    continue
                cls, x, y, w, h, poly = parsed
                if not all(0.0 <= v <= 1.0 for v in (x, y, w, h)) or w <= 0 or h <= 0:
                    bad += 1
                    continue
                cid = class_id_for(cls)
                fp = self._fingerprint(image_id, cid, x, y, w, h,
                                       [poly] if poly else None)
                if fp in already:
                    dup += 1
                    continue
                try:
                    self.add_box(image_id, cid, x, y, w, h,
                                 extra={"polygons": [poly]} if poly else None)
                    already.add(fp)
                    added += 1
                    polys += 1 if poly else 0
                    boxes += 0 if poly else 1
                except TrainoxError:
                    refused += 1
            if on_progress and (n % 25 == 0 or n == len(txts)):
                on_progress(n, len(txts))

        # An empty `class_names_from` is the quiet version of a real problem,
        # so it does not stay empty. If no names file was found the classes
        # arrived as class_0/class_1 and somebody has to fix them by hand —
        # that has to be visible in the result, not inferred from a blank.
        if not names_from:
            names_from = ("NONE FOUND — classes imported as class_0, class_1, "
                          "... Put a classes.txt or data.yaml beside the "
                          "labels, or pass class_names=[...], and re-import "
                          "into a fresh project.")

        return ImportResult(
            added=added, duplicates=dup, no_such_image=missing, bad_numbers=bad,
            refused=refused, classes_created=created, boxes=boxes,
            polygons=polys, source="yolo", class_names_from=names_from,
            files_read=len(txts), empty_files=empty,
            unreadable_files=unreadable)

    @staticmethod
    def _fingerprint(image_id, class_id, x, y, w, h, polygons):
        """Identity of a label, for skipping re-imports.

        The outline is part of it: the same rectangle with and without a mask
        are different labels, and treating them as one would silently drop
        every polygon on a second pass over a dataset that was first imported
        as boxes.
        """
        poly_key = None
        if polygons:
            poly_key = tuple(tuple(round(float(c), 4) for c in pt)
                             for poly in polygons for pt in poly)
        return (int(image_id), class_id, round(float(x), 4), round(float(y), 4),
                round(float(w), 4), round(float(h), 4), poly_key)

    def import_labels_csv(self, csv_path: str, project_id: int,
                          images_folder: str = "",
                          allow_duplicates: bool = False,
                          on_progress=None) -> ImportResult:
        """Import boxes from a CSV. Needs a `write` key.

        Columns (header required):
            filename,class,x_center,y_center,width,height

        x/y are the CENTRE and every number is a fraction of the image (0..1).

        Safe to run again: an identical box on the same image is skipped, so
        importing the same file twice does not double your labels. Without
        that check, a second run silently doubles every box — which is worse
        than a duplicate image, because a duplicated box quietly reweights the
        training data.
        """
        import csv as _csv

        if not os.path.isfile(csv_path):
            raise TrainoxError(f"No such file: {csv_path}", code=Code.LOCAL)
        folder = images_folder or os.path.dirname(csv_path) or "."

        # filename -> image id, from the ledger the uploader wrote
        by_name: Dict[str, int] = {}
        ledger = os.path.join(folder, self.UPLOAD_LEDGER)
        if os.path.exists(ledger):
            try:
                for mapping in json.load(open(ledger, encoding="utf-8")).values():
                    by_name.update(mapping)
            except (ValueError, OSError):
                pass
        if not by_name:
            # Fallback: match on the stored name. Works for zip-imported
            # images; for direct uploads it is comparing your filename against
            # a uuid and will match nothing.
            for img in self.all_images(project_id):
                url = img.get("image")
                if url:
                    by_name.setdefault(
                        str(url).split("?")[0].rsplit("/", 1)[-1], img["id"])

        try:
            rows = list(_csv.DictReader(
                open(csv_path, newline="", encoding="utf-8")))
        except OSError as exc:
            raise TrainoxError(f"Could not read {csv_path}: {exc}",
                               code=Code.LOCAL)
        if not rows:
            return ImportResult(0, 0, 0, 0, 0, [])
        need = {"filename", "class", "x_center", "y_center", "width", "height"}
        missing = need - set(rows[0])
        if missing:
            raise TrainoxError(
                f"The CSV is missing columns: {sorted(missing)}",
                hint="Header must be: filename,class,x_center,y_center,width,height",
                code=Code.LOCAL)

        existing = {c["name"].lower(): c["id"] for c in self.classes(project_id)}
        created = []
        for nm in sorted({r["class"].strip().lower() for r in rows}):
            if nm not in existing:
                existing[nm] = self.create_class(project_id, nm)["id"]
                created.append(nm)

        already = set()
        if not allow_duplicates:
            per_ds: Dict[int, List[int]] = {}
            for img in self.all_images(project_id):
                per_ds.setdefault(img["dataset"], []).append(img["id"])
            for ds_id, ids in per_ds.items():
                for i in range(0, len(ids), 500):
                    got = self.labels_of(project_id, ds_id, ids[i:i + 500])
                    for img_id, boxes in got.items():
                        for b in boxes:
                            already.add((int(img_id), b["label"],
                                         round(float(b["x_center"]), 4),
                                         round(float(b["y_center"]), 4),
                                         round(float(b["width"]), 4),
                                         round(float(b["height"]), 4)))

        added = dup = missing_img = bad = refused = 0
        for i, r in enumerate(rows, 1):
            image_id = by_name.get(r["filename"].strip())
            if image_id is None:
                missing_img += 1
                continue
            try:
                x, y = float(r["x_center"]), float(r["y_center"])
                w, h = float(r["width"]), float(r["height"])
            except ValueError:
                bad += 1
                continue
            if not all(0.0 <= v <= 1.0 for v in (x, y, w, h)) or w <= 0 or h <= 0:
                bad += 1
                continue
            cid = existing[r["class"].strip().lower()]
            fp = (image_id, cid, round(x, 4), round(y, 4), round(w, 4), round(h, 4))
            if fp in already:
                dup += 1
                continue
            try:
                self.add_box(image_id, cid, x, y, w, h)
                already.add(fp)
                added += 1
            except TrainoxError:
                refused += 1
            if on_progress and (i % 100 == 0 or i == len(rows)):
                on_progress(i, len(rows))

        return ImportResult(added=added, duplicates=dup,
                            no_such_image=missing_img, bad_numbers=bad,
                            refused=refused, classes_created=created,
                            boxes=added, polygons=0, source="csv",
                            class_names_from="the CSV's class column",
                            files_read=1)

    def train_and_wait(self, project_id: int, epochs: int = 50,
                       variant: str = "n", task: str = "detect",
                       imgsz: int = 640, save_weights_to: str = "",
                       max_credits: int = 0, on_progress=None,
                       **extra) -> Job:
        """Quote, start, wait, and optionally save the weights. SPENDS CREDITS.

        max_credits is a safety belt: if the quote comes back above it, this
        refuses to start rather than spending. 0 means no limit.

        Raises TrainoxError before spending anything if the project is not
        ready, the balance is short, or the price is over max_credits.
        """
        est = self.estimate(project_id, epochs=epochs, variant=variant,
                            task=task, imgsz=imgsz)
        if not est.ready:
            raise TrainoxError("This project is not ready to train yet.",
                               hint=" ".join(est.reasons),
                               code=Code.NOT_READY)
        if max_credits and est.credits > max_credits:
            raise TrainoxError(
                f"This run costs {est.credits} credits, over your limit of "
                f"{max_credits}.",
                hint="Raise max_credits, or use a smaller variant / fewer "
                     "epochs.", code=Code.NO_CREDITS)
        if not est.can_afford:
            raise TrainoxError(
                f"Not enough credits: this needs {est.credits} and you have "
                f"{est.credits_available}.",
                hint="Top up in Billing.", code=Code.NO_CREDITS)

        job = self.train(project_id, epochs=epochs, variant=variant, task=task,
                         imgsz=imgsz, **extra)
        final = self.wait_for(job.id, on_progress=on_progress)
        if not final.ok:
            raise TrainoxError(
                f"The training job {final.status}.",
                hint=final.error or final.message or "No reason was given.",
                code=Code.JOB_FAILED, detail=final.raw)
        if save_weights_to and final.can_download:
            self.download_job(final.id, save_weights_to)
        return final

    def backup_project(self, project_id: int, folder: str,
                       with_images: bool = True,
                       on_progress=None) -> BackupResult:
        """Download a whole project in YOLO layout. Needs only a `read` key.

            <folder>/project_<id>/
                data.yaml  classes.txt  manifest.json
                images/train/…   labels/train/….txt

        Safe to run again — files already on disk are skipped, so a broken
        connection just means running it once more.
        """
        mf = self._get(f"/projects/{project_id}/export-yolo-manifest/",
                       include_urls="1" if with_images else "0")
        root = os.path.join(folder, f"project_{project_id}")
        try:
            os.makedirs(root, exist_ok=True)
        except OSError as exc:
            raise TrainoxError(f"Could not create {root}: {exc}", code=Code.LOCAL)

        classes = mf.get("classes", [])
        images = mf.get("images", [])

        json.dump(mf, open(os.path.join(root, "manifest.json"), "w",
                           encoding="utf-8"), indent=2, ensure_ascii=False)
        open(os.path.join(root, "classes.txt"), "w",
             encoding="utf-8").write("\n".join(classes) + "\n")

        splits = sorted({(im.get("split") or "train") for im in images})
        with open(os.path.join(root, "data.yaml"), "w", encoding="utf-8") as fh:
            fh.write(f"path: {os.path.abspath(root)}\n")
            for s in ("train", "val", "test"):
                if s in splits:
                    fh.write(f"{s}: images/{s}\n")
            fh.write(f"nc: {len(classes)}\nnames:\n")
            for i, name in enumerate(classes):
                fh.write(f"  {i}: {name}\n")

        boxes = 0
        for im in images:
            split = im.get("split") or "train"
            os.makedirs(os.path.join(root, "labels", split), exist_ok=True)
            stem = os.path.splitext(im.get("filename") or f"{im['id']}.jpg")[0]
            with open(os.path.join(root, "labels", split, f"{stem}.txt"),
                      "w", encoding="utf-8") as fh:
                for b in im.get("labels", []):
                    fh.write(f"{b['class']} {b['x']:.6f} {b['y']:.6f} "
                             f"{b['w']:.6f} {b['h']:.6f}\n")
                    boxes += 1

        got = had = failed = 0
        if with_images:
            origin = "{0}://{1}".format(*urlsplit(self.base_url)[:2])
            for i, im in enumerate(images, 1):
                split = im.get("split") or "train"
                d = os.path.join(root, "images", split)
                os.makedirs(d, exist_ok=True)
                dest = os.path.join(d, im.get("filename") or f"{im['id']}.jpg")
                if os.path.exists(dest) and os.path.getsize(dest) > 0:
                    had += 1
                    continue
                for url in (im.get("url"), None):
                    try:
                        if url is None:
                            # The manifest was fetched once and its signed URLs
                            # expire; on a long backup they all die at the same
                            # moment. This mints a fresh one per image.
                            url = self.image_url(im["id"])
                        self._download(url, dest, origin)
                        got += 1
                        break
                    except Exception:                      # noqa: BLE001
                        if os.path.exists(dest):
                            os.remove(dest)
                else:
                    failed += 1
                if on_progress and (i % 25 == 0 or i == len(images)):
                    on_progress(i, len(images))

        return BackupResult(folder=root, images=len(images), boxes=boxes,
                            classes=classes, downloaded=got, already_had=had,
                            failed=failed)

    def _download(self, url: str, dest: str, origin: str) -> None:
        """Fetch one file. Relative URLs are resolved against the API host, and
        the key is sent ONLY to that host — never to a storage bucket, which
        does not need it and should not see it."""
        absolute = urljoin(origin + "/", url)
        same = urlsplit(absolute).netloc == urlsplit(origin).netloc
        headers = {"Authorization": f"Api-Key {self.api_key}"} if same else {}
        with requests.get(absolute, headers=headers, stream=True,
                          timeout=self.timeout) as r:
            r.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in r.iter_content(1 << 20):
                    fh.write(chunk)
