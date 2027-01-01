#!/usr/bin/env python3
"""
Trainox command line — Windows, macOS and Linux.

Open a terminal, name a project, and go:

    python trainox_cli.py train     -p test -m s -e 50 -o D:\\models
    python trainox_cli.py autolabel -p test
    python trainox_cli.py autoseg   -p test
    python trainox_cli.py download  -p test -o D:\\models

The first command you run asks for your API key and remembers it, so you only
type it once. Nothing else needs setting up: no environment variables, no
config file to write by hand.

Needs trainox.py (the library) next to this file, and `pip install requests`.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from typing import Optional
import sys
import time

# ===========================================================================
#  Settings
# ===========================================================================

# The API this tool talks to: the shipped default is the PUBLIC server, so a downloaded copy works for a real
# account out of the box. To point it elsewhere pass --base-url URL once to `login` (it is remembered with the
# key), or set TRAINOX_BASE_URL in the environment.
BASE_URL = "https://trainox.ai/api/v1"

# Where the key is remembered. Path.home() is C:\Users\<you> on Windows and
# /home/<you> or /Users/<you> everywhere else, so this one line is correct on
# all three systems.
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".trainox")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

# Exit codes, so this can be used inside a script:
OK, FAILED, BAD_USAGE, JOB_FAILED = 0, 1, 2, 3
# V100 T8 — the server could not be reached (network, timeout, 502–504): a distinct code, so a script
# can wait and retry instead of treating it as a wrong command. `status` prints since when.
# 7, not 4: `medical import --wait` already uses 2 / 4 / 5 / 6 for partial / cancelled / over a cap / terms.
UNREACHABLE = 7
#: V101 F1 — `health show|refresh` exits 2 when the report has a HIGH finding (0 = no high finding)
HEALTH_HIGH = 2

# V102 P3.3 — ONE exit-code table for every command (V102-A1: 7 = unreachable). The docs page, the command table
# (commands.json) and the MCP server read it through the CLI probe; `exit_for()` is the only place an error
# becomes an exit code. 2 also means "partial / findings" (health HIGH, medical import partial).
CANCELED, OVER_CAP, FORBIDDEN = 4, 5, 6
EXIT_CODES = {
    0: "success",
    1: "the request was refused or failed (the error catalog has the code)",
    2: "bad usage, or partial / not finished (health: a HIGH finding; medical import --wait: partial; "
       "search text --wait: the timeout ran out while the job was still queued)",
    3: "the job ran and failed",
    4: "the job was cancelled",
    5: "a quota or a limit (credits, caps, 429)",
    6: "permission or terms (role, scope, research-use terms)",
    7: "the server could not be reached (network, timeout, 502–504)",
}
EXIT_BY_STATUS = {402: OVER_CAP, 403: FORBIDDEN, 429: OVER_CAP}
EXIT_BY_CODE = {
    "unreachable": UNREACHABLE, "job_failed": JOB_FAILED, "job_canceled": CANCELED,
    "insufficient_credits": OVER_CAP, "credit_cap_reached": OVER_CAP, "owner_balance_insufficient": OVER_CAP,
    "api_key_limit_reached": OVER_CAP, "storage_quota_exceeded": OVER_CAP, "storage_quota": OVER_CAP,
    "image_limit_reached": OVER_CAP, "rate_limited": OVER_CAP, "daily_limit": OVER_CAP, "too_many_imports": OVER_CAP,
    "too_many_models": OVER_CAP, "too_many_open": OVER_CAP, "over_cap": OVER_CAP, "storage_pool_full": OVER_CAP,
    "spending_not_allowed": FORBIDDEN, "role_forbidden": FORBIDDEN, "needs_bigger_scope": FORBIDDEN, "key_scope": FORBIDDEN,
    "not_available_to_keys": FORBIDDEN, "terms_not_accepted": FORBIDDEN, "consent_required": FORBIDDEN,
    "deid_attestation_required": FORBIDDEN, "research_terms_required": FORBIDDEN, "key_project_mismatch": FORBIDDEN,
    # V102.11.8 — a wait that ran out is NOT a failure: the job is still queued and will finish. 2 is the
    # documented "partial / not finished" code (`medical import --wait` already means it that way), and
    # leaving it to fall through to 1 told a script "refused" about work that is still coming.
    "timed_out": BAD_USAGE,
}


def exit_for(exc) -> int:
    """The exit code for a refusal: by its code first, then by its HTTP status, else 1."""
    code = str(getattr(exc, "code", "") or "")
    if code in EXIT_BY_CODE:
        return EXIT_BY_CODE[code]
    try:
        status = int(getattr(exc, "status", 0) or 0)
    except (TypeError, ValueError):
        status = 0
    return EXIT_BY_STATUS.get(status, FAILED)


def _idem(args):
    """--idempotency-key as the library wants it (None = the library mints one where the route needs it)."""
    return (str(getattr(args, "idempotency_key", "") or "").strip() or None)


try:
    from trainox import Trainox, TrainoxError, Code
except ImportError:
    sys.exit("trainox.py must sit next to this file.\n"
             "Put both in the same folder and run this one.")


# ===========================================================================
#  Terminal
# ===========================================================================

def _make_console_safe() -> None:
    """Stop a non-Latin project name from crashing the Windows console.

    A classic Windows console is cp1252 or cp437, and several of this
    account's projects have Persian names. print() of one of those raises
    UnicodeEncodeError there, so the whole command dies with a traceback
    while the actual work was fine. Asking the streams to replace what they
    cannot encode turns that crash into a few question marks, which is the
    right trade at a command line.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:  # noqa: BLE001 — older Python, or a redirected pipe
            pass


#: V100 T9 — under --json every human line goes to stderr, so stdout is exactly one JSON document.
JSON_MODE = False


def say(text: str = "") -> None:
    print(text, file=sys.stderr if JSON_MODE else sys.stdout)


def warn(text: str) -> None:
    print(text, file=sys.stderr)


def interactive() -> bool:
    """Is a human actually there to answer a question?"""
    try:
        return sys.stdin.isatty()
    except Exception:  # noqa: BLE001
        return False


def live_output() -> bool:
    """Is anyone watching a line redraw itself?

    A progress bar is carriage returns. Sent to a terminal that is a moving
    bar; sent to a log file it is one enormous line of every frame the bar
    ever drew. So bars are only drawn when stdout is a terminal.
    """
    try:
        return sys.stdout.isatty()
    except Exception:  # noqa: BLE001
        return False


YES, NO, CANNOT_ASK = "yes", "no", "cannot-ask"


def confirm(question: str, assume_yes: bool) -> str:
    """Ask before spending credits. Returns YES, NO or CANNOT_ASK.

    Three answers, not two, because "the user said no" and "there was nobody
    to ask" have to end the program with different exit codes — a script that
    silently succeeds after doing nothing is worse than one that fails.
    """
    if assume_yes:
        return YES
    if not interactive():
        # V104.10 — true for every caller: some spend credits, some cancel or delete (it said "spend credits" to a
        # `cancel` that costs nothing)
        warn("Not done: this needs a confirmation and there is nobody here to answer it. "
             "Add --yes if you meant it.")
        return CANNOT_ASK
    try:
        answer = input(f"{question} [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        say()
        return NO
    return YES if answer in ("y", "yes") else NO


def stopped(answer: str) -> int:
    """The exit code for a confirm() that did not say yes."""
    say("Nothing was started, nothing was charged.")
    return OK if answer == NO else BAD_USAGE


def human_size(n: int) -> str:
    step = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if step < 1024 or unit == "GB":
            return f"{step:.0f} {unit}" if unit == "B" else f"{step:.1f} {unit}"
        step /= 1024
    return f"{step:.1f} GB"


def _is_zip(path: str) -> bool:
    return bool(path) and os.path.isfile(path) and path.lower().endswith(".zip")


def _chunk_progress():
    """One redrawn line (a terminal) or one line per ~10% (a log): parts,
    MB/s and ETA. ASCII only."""
    state = {"last_pct": -10}

    def show(stage, done, total, info=None):
        if stage != "upload" or not isinstance(info, dict):
            return
        size = int(info.get("total_bytes") or 0)
        got = int(info.get("bytes") or 0)
        pct = int(got * 100 / size) if size else 100
        speed = float(info.get("speed_bps") or 0.0)
        eta = int(info.get("eta_seconds") or 0)
        eta_s = f"{eta // 60}m{eta % 60:02d}s" if eta else "-"
        line = (f"  {bar(pct)} {pct:3d}%  parts {done}/{total}  "
                f"{speed / (1024 * 1024):.1f} MB/s  ETA {eta_s}")
        if info.get("resumed") and done and state["last_pct"] < 0:
            say(f"  resuming: the server already has {done} of {total} parts")
        if live_output():
            sys.stdout.write("\r" + line)
            sys.stdout.flush()
            if done >= total:
                sys.stdout.write("\n")
        elif pct - state["last_pct"] >= 10 or done >= total:
            say(line)
        state["last_pct"] = max(state["last_pct"], pct)

    return show


def bar(percent: int, width: int = 24) -> str:
    """ASCII only, on purpose.

    Block-drawing characters look better and are exactly what breaks on a
    Windows console that is not in UTF-8 mode.
    """
    filled = max(0, min(width, round(width * (percent or 0) / 100)))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def row(label: str, value) -> None:
    # v83 — a label at or past the column width used to print flush against
    # its value ("quote accuracy9% of what was held"). Pad to the column, and
    # when the label is already wider, fall back to a single space — never to
    # none. Every label that existed before this is shorter than 12, so no
    # output moves.
    say(f"  {label:<12}{value}" if len(label) < 12 else f"  {label} {value}")


# ===========================================================================
#  The API key, asked for once and remembered
# ===========================================================================

def read_config() -> dict:
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_config(data: dict) -> None:
    """Save the key, readable only by this user where the system allows it."""
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        if os.name != "nt":
            # Windows has no chmod worth the name; NTFS inherits the user's
            # profile permissions, which already keep other users out.
            os.chmod(CONFIG_FILE, 0o600)
    except OSError as exc:
        warn(f"Could not save the key to {CONFIG_FILE}: {exc}")
        warn("It will be asked for again next time.")


def ask_for_key() -> str:
    say("Trainox needs your API key.")
    say("Get one in the web app: Settings -> API keys -> New key.")
    say("Pick the 'run' scope if you want to train from here.")
    say()
    try:
        from getpass import getpass
        key = getpass("Paste your API key (it will not be shown): ").strip()
    except Exception:  # noqa: BLE001 — some terminals have no hidden input
        key = input("Paste your API key: ").strip()
    if not key:
        raise SystemExit("No key entered.")
    if not key.startswith("tx_"):
        warn("Warning: a Trainox key normally starts with 'tx_'. "
             "Carrying on with what you typed.")
    return key


def get_key(args) -> str:
    """--key, then the environment, then the saved file, then ask."""
    if getattr(args, "key", ""):
        return args.key.strip()
    from_env = os.environ.get("TRAINOX_API_KEY", "").strip()
    if from_env:
        return from_env
    saved = read_config().get("api_key", "").strip()
    if saved:
        return saved
    if not interactive():
        raise TrainoxError(
            "No Trainox API key is configured.",
            hint="Set TRAINOX_API_KEY=tx_live_... in your environment (or MCP config), "
                 "create a key at https://app.trainox.ai/app/settings, or run `trainox login` once.",
            code=Code.NO_KEY,
            detail={
                "next_action": "Create an API key at https://app.trainox.ai/app/settings (Settings -> API keys), set TRAINOX_API_KEY, and retry.",
            },
        )
    # Check it BEFORE saving. Saving first and finding out later is how a key
    # that never worked ends up on disk, used silently by every command after
    # it, under a message that promised it was set up.
    key = ask_for_key()
    say("Checking the key with the server ...")
    try:
        me = Trainox(api_key=key, base_url=get_base_url(args)).whoami()
    except TrainoxError as exc:
        show_error(exc)
        raise SystemExit("The key was not saved.")
    cfg = read_config()
    cfg["api_key"] = key
    write_config(cfg)
    say(f"Signed in as {me.email}. Saved to {CONFIG_FILE}; "
        "you will not be asked again.")
    say()
    return key


def get_base_url(args) -> str:
    # precedence: --base-url on the command > the remembered login > TRAINOX_BASE_URL > the shipped default
    return (getattr(args, "base_url", "") or read_config().get("base_url")
            or os.environ.get("TRAINOX_BASE_URL", "").strip() or BASE_URL)


def client(args) -> Trainox:
    return Trainox(api_key=get_key(args), base_url=get_base_url(args))


# ===========================================================================
#  Watching a job
# ===========================================================================

def _created_classes_line(names) -> str:
    """The one sentence that says what a run added to the project.

    Same wording as the worker prints and the web app shows — a person who
    reads it in a terminal and a person who reads it in a dialog are being told
    the same thing, which is the only way either of them can trust it.
    """
    listed = ", ".join(str(n) for n in names)
    if len(names) == 1:
        return f"1 class was missing and has been added: {listed}."
    return f"{len(names)} classes were missing and have been added: {listed}."


def watch(tx: Trainox, job_id: int, title: str, *, emit_result_json: bool = True,
          poll_seconds: Optional[int] = None, timeout_seconds: Optional[int] = None,
          reraise_errors: bool = False) -> int:
    """Follow a job to the end. Returns an exit code.

    Ctrl+C stops the WATCHING, not the job — that distinction is the whole
    reason this prints what it prints when you press it. A training run that
    kept going while the user believed they had cancelled it would be a very
    expensive misunderstanding.
    """
    say(f"{title} started as job #{job_id}.")
    say("Ctrl+C stops watching; the job keeps running on the server.")
    say()

    state = {"line": "", "step": -1, "why": "", "silent": False}
    try:
        no_signal = max(10, int(os.environ.get("TRAINOX_NO_SIGNAL_SECONDS", "45") or 45))
    except ValueError:
        no_signal = 45

    def alive(job) -> str:
        state["status"] = job.status
        """V104.10 — the elapsed time and the age of the last heartbeat; a queued job's reason once; a running
        job silent for longer than `no_signal` seconds is said to be possibly stuck, with the command to stop it."""
        why = job.waiting_reason if job.status == "queued" else {}
        if why and why.get("code") != state["why"]:
            state["why"] = why.get("code") or ""
            if not JSON_MODE and state["line"]:
                sys.stdout.write("\r" + " " * len(state["line"]) + "\r")
            say(f"  waiting: {why.get('message') or ''} (code: {why.get('code')})")
            state["line"] = ""
        live = job.liveness
        if live.get("seconds_since_heartbeat") is None:
            return ""
        quiet = live["seconds_since_heartbeat"] > no_signal
        if quiet and not state["silent"]:
            if not JSON_MODE and state["line"]:
                sys.stdout.write("\r" + " " * len(state["line"]) + "\r")
            warn(f"  no signal for {int(live['seconds_since_heartbeat'])} s — the worker may be stuck. "
                 f"Stop it with:  python trainox_cli.py cancel {job_id}")
            state["line"] = ""
        state["silent"] = quiet
        return f" · {int(live['elapsed_seconds'] or 0)} s · last update {int(live['seconds_since_heartbeat'])} s ago"

    def redraw(job) -> None:
        # V104.10 — no step while the job is QUEUED: no worker has it (it said "[1/4] Preparing…" while queued);
        # the last step still prints when the job has finished
        cur = (job.current_step or {}) if job.status != "queued" else {}
        if cur and (cur.get("index"), cur.get("detail")) != state.get("stepkey"):
            # V102 P3.3 — a job with steps prints each step on its own line, even on a live terminal
            state["stepkey"] = (cur.get("index"), cur.get("detail"))
            sys.stdout.write("\r" + " " * len(state["line"]) + "\r")
            say(f"  [{cur.get('index')}/{cur.get('total')}] {cur.get('detail') or cur.get('label') or ''}".rstrip())
            state["line"] = ""
        line = (f"\r{bar(job.progress)} {job.progress:>3}%  "
                f"{job.status:<9} {(job.message or '')[:44]}{alive(job)}")
        # Pad to wipe whatever the previous, longer line left behind.
        sys.stdout.write(line.ljust(len(state["line"])))
        sys.stdout.flush()
        state["line"] = line

    def log(job) -> None:
        """One line every 10%, for when this is running into a log file — and one per step for a job with steps."""
        tail = alive(job)
        cur = (job.current_step or {}) if job.status != "queued" else {}
        if cur and (cur.get("index"), cur.get("detail")) != state.get("stepkey"):
            state["stepkey"] = (cur.get("index"), cur.get("detail"))
            say(f"  [{cur.get('index')}/{cur.get('total')}] {cur.get('detail') or cur.get('label') or ''}{tail}".rstrip())
            return
        step = (job.progress or 0) // 10
        if step != state["step"]:
            state["step"] = step
            say(f"  {job.progress:>3}%  {job.status}  {job.message or ''}".rstrip())

    # V102 P3.4 — under --json, `log` writes progress lines via `say()` to stderr so MCP `pump_stderr` emits
    # progress notifications while stdout remains strictly one pure JSON document.
    show = redraw if (live_output() and not JSON_MODE) else log

    try:
        # V102 P3.4 — TRAINOX_POLL_SECONDS lets a test or an agent poll faster than the default 10 s (1 at least)
        if poll_seconds is not None and int(poll_seconds) > 0:
            poll = int(poll_seconds)
        else:
            try:
                poll = max(1, int(os.environ.get("TRAINOX_POLL_SECONDS", "10") or 10))
            except ValueError:
                poll = 10
        wait_kw: Dict[str, Any] = {"poll_seconds": poll, "on_progress": show}
        if timeout_seconds is not None and int(timeout_seconds) > 0:
            wait_kw["timeout_seconds"] = int(timeout_seconds)
        job = tx.wait_for(job_id, **wait_kw)
    except KeyboardInterrupt:
        if reraise_errors:
            raise
        say("\n")
        say(f"Stopped watching. Job #{job_id} is still {state.get('status') or 'on the server'} — watching stopped, the job did not.")
        say(f"  check it:  python trainox_cli.py status --job {job_id}")
        say(f"  stop it:   python trainox_cli.py cancel {job_id}")
        return OK
    except TrainoxError as exc:
        if reraise_errors:
            raise
        say()
        return show_error(exc)

    say("\n")
    if JSON_MODE:
        # V102 P3.3 — `wait ID --json`: the finished job (with its steps) as the one document; the exit code says how
        if emit_result_json:
            print(json.dumps(_jsonable(job), indent=2, default=str, ensure_ascii=False), file=sys.stdout)
        return OK if job.ok else (CANCELED if job.status == "canceled" else JOB_FAILED)
    if job.training_end:
        # V101 F4 — why a training run ended ("Finished early at epoch 72 of 100: …"), before the verdict
        say(job.training_end.get("text", ""))
    if job.ok:
        say(f"Done. Job #{job_id} succeeded.")
        # v90 — a run that had to invent classes changed your project's
        # schema. Say which, here, rather than leaving it to be discovered in
        # the class list later. See Job.created_classes.
        created = job.created_classes
        if created:
            say()
            say(_created_classes_line(created))
            say("  They were taken from the model's own class names, and each "
                "one got its own colour.")
        return OK
    if job.status == "canceled":
        say(f"Job #{job_id} was canceled. Credits held for the unused part "
            "have been returned.")
        return CANCELED
    say(f"Job #{job_id} failed.")
    if job.error:
        say(f"  {job.error}")
    say("  Held credits are released automatically when a job fails.")
    return JOB_FAILED


# The library's hints are written for someone calling it from Python, so they
# say "run train() first". At a command line that is the wrong instruction:
# the reader has no train() to call, they have a prompt. These replace the
# hint with the command to type. {p} becomes the project as it was typed.
CLI_HINTS = {
    Code.NO_CLASS_NAMES:
        'Add your classes in the web app first, then run it again. '
        'Nothing was charged.\n'
        '  Or use a prompt model and say what to look for:  --prompt "dog,cat"',
    Code.NO_MODEL_YET:
        'Train one first:  python trainox_cli.py train -p "{p}" -m s -e 50',
    Code.MODEL_EXPIRED:
        'Train again:  python trainox_cli.py train -p "{p}" -m s -e 50',
    Code.MODEL_UNAVAILABLE:
        'See what you still have:  python trainox_cli.py models -p "{p}"',
    Code.NEEDS_BIGGER_SCOPE:
        "Make a 'run' key in the web app (Settings -> API keys), then save "
        "it:  python trainox_cli.py login",
    # Not "run login" alone: that is often the command that just failed, and
    # telling someone to re-run what they are running is a dead end. The step
    # they are missing is making a key in the web app first.
    Code.BAD_KEY:
        "Make a new key in the web app (Settings -> API keys), then save it: "
        " python trainox_cli.py login",
    Code.NO_KEY:
        "Make a key in the web app (Settings -> API keys), then save it: "
        " python trainox_cli.py login",
    Code.NOTHING_TO_DO:
        "Add --scope all to run over images that already have labels.",
}


DEBUG = False


OUTAGE_FILE = os.path.join(CONFIG_DIR, "outage.json")


def first_unreachable_at() -> Optional[str]:
    """V100 T8 — when this machine first failed to reach the server (ISO), or None."""
    try:
        with open(OUTAGE_FILE, encoding="utf-8") as fh:
            return (json.load(fh) or {}).get("first_unreachable_at") or None
    except (OSError, ValueError):
        return None


def note_unreachable() -> str:
    """Remember the FIRST failure; later failures keep that time."""
    first = first_unreachable_at()
    if first:
        return first
    first = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(OUTAGE_FILE, "w", encoding="utf-8") as fh:
            json.dump({"first_unreachable_at": first}, fh)
    except OSError:
        pass
    return first


def note_reachable() -> None:
    """The server answered: the outage clock is cleared."""
    try:
        os.remove(OUTAGE_FILE)
    except OSError:
        pass


def _since_text(first: str) -> str:
    try:
        then = datetime.fromisoformat(first)
        mins = int((datetime.now(timezone.utc) - then).total_seconds() // 60)
        return f"since {first} ({mins} min)" if mins < 120 else f"since {first} ({mins // 60} h)"
    except ValueError:
        return f"since {first}"


def _jsonable(obj):
    import dataclasses
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {k: _jsonable(v) for k, v in dataclasses.asdict(obj).items()}
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_jsonable(v) for v in obj]
    if hasattr(obj, "__dict__") and not isinstance(obj, (str, int, float, bool)):
        return {k: _jsonable(v) for k, v in vars(obj).items() if not k.startswith("_")}
    return obj


def emit_json(args, payload) -> bool:
    """V100 T9 — when --json was given, print `payload` as JSON and return True (the caller returns OK)."""
    if not getattr(args, "json", False):
        return False
    print(json.dumps(_jsonable(payload), indent=2, default=str, ensure_ascii=False), file=sys.stdout)
    return True


def show_error(exc: TrainoxError, project: str = "") -> int:
    """One blank line, one sentence, one thing to do about it. No traceback."""
    if JSON_MODE:
        # V100 T9 — under --json the refusal is the R-AGENT body on stdout (the exit code is unchanged)
        body = exc.detail if isinstance(exc.detail, dict) else {}
        rc = exit_for(exc)
        next_action = str(body.get("next_action") or "")
        hint = exc.hint or str(body.get("hint") or "")
        if not next_action:
            if exc.code in (Code.NO_KEY, Code.BAD_KEY, "invalid_key"):
                next_action = "Set TRAINOX_API_KEY from https://app.trainox.ai/app/settings (Settings -> API keys) or run `trainox login`, then retry."
            elif exc.code in (Code.NEEDS_BIGGER_SCOPE, "key_scope", Code.NOT_FOR_KEYS) or rc == FORBIDDEN:
                next_action = "Create an API key with the required scope at https://app.trainox.ai/app/settings (GET /api/v1/api-keys/self/ shows current scope)."
            elif exc.code in (Code.NO_CREDITS, Code.KEY_CEILING) or exc.status == 402:
                next_action = "Check your balance with `trainox whoami` (GET /api/v1/billing/me/), reduce run size, or top up credits."
            elif exc.code == Code.RATE_LIMITED or exc.status == 429 or rc == OVER_CAP:
                next_action = "Wait for retry.after_seconds and repeat the request (reuse Idempotency-Key on write/run calls)."
        if not hint and exc.code == Code.NO_KEY:
            hint = "Set TRAINOX_API_KEY=tx_live_... or create a key at https://app.trainox.ai/app/settings."
        err = {"code": exc.code or "", "message": exc.message, "hint": hint,
               "next_action": next_action, "status": exc.status or 0}
        # V102 P4 / G2.7 — preserve scalar and structured refusal fields (findings, warnings, reasons, series_diagnostics)
        _STRUCTURED_ERR_KEYS = {
            "findings", "blocks", "open_warnings", "unacknowledged_warnings",
            "recommended_ack", "reasons", "series_diagnostics", "series",
            "defaults", "inherit", "parent", "checks",
        }
        for key, value in (body or {}).items():
            if key in err or key in ("detail", "message", "code", "hint"):
                continue
            if isinstance(value, (int, float, bool, str)) or (
                key in _STRUCTURED_ERR_KEYS and isinstance(value, (list, dict))
            ):
                err[key] = value
        print(json.dumps({"error": err}, indent=2, ensure_ascii=False, default=str), file=sys.stdout)
        return rc
    warn("")
    warn(exc.message)
    replacement = CLI_HINTS.get(exc.code)
    if replacement:
        warn(f"  -> {replacement.format(p=project or '<project>')}")
    elif exc.hint:
        warn(f"  -> {exc.hint}")
    # V104.10 — the code a script branches on, in the words output too (it was only in --json)
    if exc.code and exc.code != Code.UNREACHABLE:
        warn(f"  code: {exc.code}")
    if exc.code == Code.UNREACHABLE:
        # V100 T8 — R-AGENT shape in words, a distinct exit code, and the clock
        first = note_unreachable()
        warn(f"  code: unreachable · {_since_text(first)}")
        warn("  next: wait and retry (idempotent calls are safe to repeat); jobs already running are not cancelled.")
    if DEBUG:
        warn("")
        warn(f"  [debug] code={exc.code or '-'} status={exc.status or '-'}")
        if exc.detail:
            warn(f"  [debug] {str(exc.detail)[:1200]}")
    return exit_for(exc)


def local_refusal(code: str, message: str, hint: str = "", next_action: str = "") -> bool:
    """V100 T9 — a refusal the CLI decides BEFORE asking the server (nothing started, nothing charged).

    Under --json it is printed as the same R-AGENT body a server refusal gets ({"error": {code, message, hint,
    next_action, status: 0}}) and the caller returns FAILED; otherwise it returns False and the caller prints its
    human lines as before. The codes are listed on /guide/errors/ with the server's."""
    if not JSON_MODE:
        return False
    print(json.dumps({"error": {"code": code, "message": " ".join(message.split()), "hint": " ".join(hint.split()),
                                "next_action": next_action, "status": 0}}, indent=2, ensure_ascii=False), file=sys.stdout)
    return True


def show_crash(exc: BaseException) -> int:
    """The last resort, for a failure this program did not anticipate.

    Everything expected raises TrainoxError and is handled above. This exists
    because one that was NOT expected reached a real user as a traceback
    ending in `'bytes' object has no attribute 'get'` — a sentence that told
    him nothing and made the tool look broken beyond use. A program that
    promises it never shows a traceback has to mean every path, including the
    ones it did not think of.
    """
    warn("")
    warn("Something went wrong inside this tool, which is a bug in the tool "
         "and not in what you typed.")
    warn(f"  {type(exc).__name__}: {str(exc)[:200]}")
    warn("")
    warn("  -> Run the same command with --debug to see the full details, "
         "and send that.")
    if DEBUG:
        import traceback
        warn("")
        traceback.print_exc()
    return FAILED


# ===========================================================================
#  Commands
# ===========================================================================

def cmd_login(args) -> int:
    """Store the API key, then prove it works before saying it is stored.

    The order matters. It used to save first and check afterwards, so a key
    that did not work was still written to disk and every later command used
    it. Now a key that the server refuses is never saved: the old one is left
    alone, and there is no half-configured state to untangle.
    """
    key = args.key.strip() if args.key else ask_for_key()

    say("Checking the key with the server ...")
    try:
        me = Trainox(api_key=key, base_url=get_base_url(args)).whoami()
    except TrainoxError as exc:
        warn("")
        warn("That key was NOT saved — the server did not accept it.")
        return show_error(exc)
    except Exception as exc:  # noqa: BLE001 — a crash here must not save a key
        warn("")
        warn("That key was NOT saved — the check did not complete.")
        return show_crash(exc)

    cfg = read_config()
    cfg["api_key"] = key
    if args.base_url:
        cfg["base_url"] = args.base_url
    write_config(cfg)

    say(f"Signed in as {me.email}.")
    row("key", f"{me.key_name} ({me.key_masked})")
    row("scope", f"{me.scope}   {_scope_note(me.scope)}")
    row("credits", me.credits_available)
    row("saved in", CONFIG_FILE)
    return OK


def _scope_note(scope: str) -> str:
    return {"read": "-- read only; train and auto-label will be refused",
            "write": "-- can upload and label, but not spend credits",
            "run": "-- can train, auto-label and download"}.get(scope, "")


def cmd_logout(args) -> int:
    """Forget the saved key."""
    cfg = read_config()
    if "api_key" not in cfg:
        say("No key was saved.")
        return OK
    cfg.pop("api_key", None)
    write_config(cfg)
    say(f"Key removed from {CONFIG_FILE}.")
    return OK


def cmd_projects(args) -> int:
    """List your projects, so you know what to pass to --project."""
    tx = client(args)
    rows = tx.projects()
    if emit_json(args, rows):
        return OK
    if not rows:
        # "You have no projects yet" was a claim about his account that this
        # command has no way to check. He has four. Say only what is known.
        say("This key can see no projects.")
        say()
        say("If you know you have some, the key may belong to another account "
            "or have been revoked:")
        say("  python trainox_cli.py whoami")
        return OK
    say(f"{'ID':<7}{'IMAGES':<9}{'LABELED':<9}{'CLASSES':<9}NAME")
    for p in rows:
        say(f"{p.get('id', ''):<7}"
            f"{p.get('total_images', 0):<9}"
            f"{p.get('labeled_images', 0):<9}"
            f"{p.get('total_classes', 0):<9}"
            f"{p.get('name', '')}")
    say()
    say("Use the NAME with -p, e.g.  python trainox_cli.py train -p test")
    return OK


# ===========================================================================
#  Making and unmaking projects
# ===========================================================================
#
# THE VOCABULARY PROBLEM THESE COMMANDS EXIST TO SOLVE
#
# The web app has one button, labelled "Delete", which archives. The API has
# DELETE, which archives. And it has purge, which actually destroys and which
# no API key may call.
#
# So there are two operations and three names for them, and the dangerous one
# is the name nobody uses. `project delete` therefore does NOT archive
# quietly: it says which of the two the user is about to get, every time.

def cmd_project_create(args) -> int:
    """Make a project, the same way the web app's New-project dialog does."""
    tx = client(args)

    existing = tx.find_project(args.name)
    if existing:
        # Names are not unique server-side, so this is a warning and not a
        # refusal — but two projects called "test" make every later -p
        # ambiguous, and that is worth one sentence now instead of an
        # "ambiguous name" error on some later command.
        warn(f"You already have a project called '{args.name}' "
             f"(#{existing['id']}).")
        if confirm("Make a second one with the same name?", args.yes) != YES:
            say("Nothing was created.")
            return OK

    p = tx.create_project(args.name, task_type=args.task_type,
                          description=args.description)
    if emit_json(args, p):
        return OK
    say(f"Created '{p.get('name')}' as project #{p.get('id')}.")
    if args.description:
        row("description", args.description)
    row("task", p.get("task_type", args.task_type))
    say()
    say("Next:")
    say(f'  python trainox_cli.py upload -p "{p.get("name")}" ./images')
    say(f'  python trainox_cli.py estimate -p "{p.get("name")}"')
    return OK


def cmd_project_archive(args) -> int:
    """Archive a project. Reversible."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    name, pid = project.get("name"), project["id"]

    images = project.get("total_images", 0)
    say(f"Archiving '{name}' (#{pid}) — {images} images go with it.")
    say("This is reversible:  python trainox_cli.py project restore -p "
        f'"{name}"')

    # v86 — ask BEFORE the confirmation prompt, not after. Making somebody
    # type `y` to a question whose answer is already "no" is the rudest
    # possible ordering, and with -y there is no prompt to carry the news at
    # all. The server still refuses on its own; this is only the early word.
    blockers = []
    try:
        blockers = (tx.active_work(pid) or {}).get("blockers") or []
    except TrainoxError:
        # A pre-check that fails must not block the action: the real guard is
        # the 409 below, and an older server has no such endpoint.
        pass
    if blockers:
        names = ", ".join(f"{b['kind']} #{b['id']}" if b.get("id") else b["kind"] for b in blockers)
        if local_refusal("project_busy", f"'{name}' cannot be archived while {names} is active.",
                         "Cancel the job or wait for it to finish, then archive again.", "python trainox_cli.py status -p NAME"):
            return FAILED
        warn(f"'{name}' still has work running on it, so it cannot be archived:")
        for b in blockers:
            count = b.get("count")
            ident = f"#{b['id']} " if b.get("id") else ""
            extra = f" x{count}" if count and count > 1 else ""
            warn(f"  - {ident}{b.get('kind') or b.get('label')}{extra}"
                 f"  [{b.get('status')}]")
        if any(b.get("cancelable") for b in blockers):
            warn("  -> Cancel it with  python trainox_cli.py cancel <JOB ID>  ,"
                 " or wait for it to finish.")
        else:
            warn("  -> These finish on their own in a few seconds. Try again "
                 "shortly.")
        return FAILED

    if confirm(f"Archive '{name}'?", args.yes) != YES:
        if emit_json(args, {"archived": False, "id": pid, "name": name, "message": "The project was left alone."}):
            return OK
        say("The project was left alone.")
        return OK

    tx.archive_project(pid)
    if emit_json(args, {"archived": True, "id": pid, "name": name, "images": images,
                        "next_actions": ["python trainox_cli.py project archived", f'python trainox_cli.py project restore -p "{name}"']}):
        return OK
    say(f"'{name}' is archived. It no longer appears in `projects`.")
    say(f"  see it:      python trainox_cli.py project archived")
    say(f"  bring back:  python trainox_cli.py project restore -p \"{name}\"")
    return OK


def cmd_project_restore(args) -> int:
    """Bring an archived project back."""
    tx = client(args)

    rows = tx.archived_projects()
    if not rows:
        if emit_json(args, {"restored": None, "archived": [], "message": "The archive is empty."}):
            return OK
        say("The archive is empty.")
        return OK

    p = tx._resolve_project_from_rows(rows, args.project, scope_label="archived project", allow_numeric_name_fallback=True)
    tx.restore_project(p["id"])
    if emit_json(args, {"restored": {"id": p["id"], "name": p.get("name")}, "images": p.get("total_images", 0)}):
        return OK
    say(f"'{p.get('name')}' (#{p['id']}) is back, with the images that were "
        "archived with it.")
    return OK


def cmd_project_archived(args) -> int:
    """What is in the archive."""
    rows = client(args).archived_projects()
    if emit_json(args, {"archived": rows, "count": len(rows)}):
        return OK
    if not rows:
        say("The archive is empty.")
        return OK
    say(f"{'ID':<7}{'IMAGES':<9}{'ARCHIVED':<12}NAME")
    for p in rows:
        say(f"{p.get('id', ''):<7}"
            f"{p.get('total_images', 0):<9}"
            f"{str(p.get('archived_at') or '')[:10]:<12}"
            f"{p.get('name', '')}")
    say()
    say('  restore:  python trainox_cli.py project restore -p "NAME"')
    return OK


def _name_anywhere(tx: Trainox, wanted: str):
    # Returns the display name, archive state and id if the project exists.
    """The project's real name whether it is live, archived, or neither.

    resolve_project() searches the LIVE list and raises when it finds nothing.
    For `delete` that is the wrong shape twice over: the project a user wants
    to destroy is usually one they archived first, and the answer here does
    not depend on finding it at all — no key may purge anything. Failing to
    resolve would replace "you cannot do this" with "no such project", which
    sends the reader to fix the wrong problem.
    """
    try:
        p = tx.resolve_project(wanted)
        return str(p.get("name") or wanted), False, p["id"]
    except TrainoxError:
        pass
    try:
        p = tx.resolve_archived_project(wanted)
        return str(p.get("name") or wanted), True, p["id"]
    except TrainoxError:
        pass
    return str(wanted), False, None


def cmd_project_delete(args) -> int:
    """Permanent deletion — which a key cannot do. Say so, precisely."""
    tx = client(args)
    name, archived, pid = _name_anywhere(tx, args.project)
    if pid is not None:
        try:
            blockers = tx.active_work(pid).get("blockers", [])
        except TrainoxError as exc:
            warn(f"Could not check active work for '{name}': {exc}")
            blockers = []
        if blockers:
            names = ", ".join(f"{b['kind']} #{b['id']}" if b.get("id") else b["kind"] for b in blockers)
            cancelable = [b for b in blockers if b.get("cancelable")]
            hint = ("Cancel the blocking job first, or wait for it to finish." if cancelable
                    else "Wait for the active work to finish.")
            action = f"python trainox_cli.py cancel {cancelable[0]['id']}" if cancelable else "Check Activity."
            if local_refusal("project_busy", f"'{name}' has active work: {names}.", hint, action):
                return FAILED
            warn(f"'{name}' has active work: {names}. {hint}")
            warn(action)

    if local_refusal("not_available_to_keys", "Permanent project deletion requires a signed-in user.",
                     "Sign in to the web app, then open Archive.", "Open Archive and choose Delete forever."):
        return FAILED

    warn("")
    warn("Permanent deletion is not available to API keys — at any scope.")
    warn("")
    warn("  Why:  purge is the only operation here that nobody can undo, so "
         "an")
    warn("        unattended credential is not allowed to end an account's "
         "work")
    warn("        in one request. A bigger key will be refused identically.")
    warn("")
    if archived:
        # Telling someone to archive what they already archived is the same
        # kind of dead-end advice as "run login" after login just failed.
        warn(f"  '{name}' is ALREADY archived — it is out of your way and its")
        warn("  images are not in any training run. If that is enough, there "
             "is")
        warn("  nothing more to do here.")
    else:
        warn("  Archive it instead (reversible, and a key may do it):")
        warn(f'      python trainox_cli.py project archive -p "{name}"')
    warn("")
    warn("  To destroy it for good: sign in to the web app, Archive page, "
         "Purge.")
    return FAILED


# What /trained-models/ returns when no project narrows it. Printing the
# count without saying there is a ceiling would make a truncated list read as
# the whole account.
ACCOUNT_MODEL_LIMIT = 100


def model_label(model: dict) -> str:
    """The name a person types back at us -- `download -m`, `train --from`."""
    return model.get("display_name") or model.get("name", "")


def map50(model: dict) -> str:
    """Accuracy as text. A run that recorded none prints '-', not '0.000'."""
    value = model.get("map50")
    return f"{float(value):.3f}" if value is not None else "-"


def model_score_cell(model: dict) -> str:
    """Split-attributed primary metric across all 4 tasks (`0.812 (test)` / `Dice 0.84 (val)` / `-`)."""
    pm = model.get("primary_metric")
    if isinstance(pm, dict) and pm.get("value") is not None:
        val = float(pm["value"])
        split = str(pm.get("split") or "").strip().lower()
        key = str(pm.get("key") or "")
        short = {
            "mAP50": "mAP50",
            "mean_dice": "Dice",
            "accuracy": "Acc",
        }.get(key, key or "score")
        tag = f" ({split})" if split in ("test", "val") else ""
        return f"{short} {val:.3f}{tag}"
    return map50(model)


def column(text, width: int) -> str:
    """Pad to width, cutting with a marker so the columns never slide.

    Project names are typed by people and have no length limit, so the one
    long name in an account would otherwise push every later column of every
    row out of line.
    """
    text = str(text)
    if len(text) >= width:
        return text[:width - 2] + "~ "
    return text.ljust(width)


# V131B / G2.7 -- 100% permissive 4-task stack.
TASK_LEGEND = (
    "TASK -- what the model predicts:\n"
    "  detect                boxes (D-FINE Apache-2.0 .safetensors); works in autolabel & autoseg (D-FINE + SAM 2.1).\n"
    "  segment               outlines (Mask R-CNN v2 BSD-3-Clause .safetensors); single-pass autoseg.\n"
    "  classification        whole-image class (MobileNetV3 / ConvNeXt / Scratch CNN .safetensors).\n"
    "  segmentation-medical  2D/2.5D slice masks (UNet2D / ResNet34-UNet .safetensors, RUO); single-pass autoseg."
)



def _finetune_lines(model_row: dict) -> list:
    """The lineage and the "did it work?" verdict of one model row, or [] when it is not a fine-tune."""
    parent = model_row.get("fine_tuned_from")
    rep = model_row.get("finetune_report") if isinstance(model_row.get("finetune_report"), dict) else {}
    if not parent and not rep.get("ran"):
        return []
    out = []
    if parent:
        out.append(f"       fine-tuned from #{parent}")
    if rep.get("ran"):
        out.append(f"       {rep.get('verdict_text')}: {rep.get('metric')} "
                   f"{rep.get('parent')} -> {rep.get('child')} (same test pictures)")
        for f in rep.get("forgot") or []:
            out.append(f"       forgot \"{f.get('name')}\": {f.get('was')} -> {f.get('now')}")
    elif parent:
        out.append(f"       not compared: {rep.get('why') or 'no comparison was recorded'}")
    return out


def cmd_models(args) -> int:
    """List trained models: one project with -p, the whole account without. `models compare A B …` compares."""
    tx = client(args)
    if getattr(args, "verb", None) == "compare":
        return _models_compare(tx, args)
    if getattr(args, "verb", None) == "zoo":
        rows = tx.model_zoo("both")
        if emit_json(args, {"pipelines": rows}):
            return OK
        for z in rows:
            say(f"  {str(z.get('key') or z.get('id') or ''):<28} {z.get('task', ''):<14} {z.get('name') or z.get('label') or ''}")
        return OK
    # V100 T9 — parity flags: choose the project's active model / upload your own weights
    if getattr(args, "activate", None) is not None or getattr(args, "upload", None):
        if not args.project:
            warn("-p/--project is needed with --activate / --upload")
            return BAD_USAGE
        project = tx.resolve_project(args.project)
        if getattr(args, "upload", None):
            out = tx.upload_model(args.upload, project_id=project["id"])
            if emit_json(args, out):
                return OK
            say(f"Uploaded {os.path.basename(args.upload)} as model #{out.get('id', '?')} of {project.get('name', '')}.")
            return OK
        aid = None if str(args.activate).lower() in ("none", "0", "off") else int(args.activate)
        out = tx.set_default_model(project["id"], aid)
        if emit_json(args, out):
            return OK
        say(f"Project default model of {project.get('name', '')}: {aid if aid else 'none'} (used by Auto-Label, Auto-Seg, and /detect/ when no model is specified).")
        return OK

    if args.project:
        project = tx.resolve_project(args.project)
        rows = tx.trained_models(project["id"])
        if emit_json(args, rows):
            return OK
        if not rows:
            say(f"No models trained in '{project['name']}' yet.")
            return OK

        say(f"Models in '{project['name']}':")
        say()
        say(f"{'ID':<7}{'TASK':<21}{'METRIC (SPLIT)':<19}{'SIZE':<10}{'READY':<7}NAME")
        for m in rows:
            say(f"{m.get('id', ''):<7}"
                f"{m.get('model_task', ''):<21}"
                f"{model_score_cell(m):<19}"
                f"{human_size(m.get('size_bytes', 0)):<10}"
                f"{('yes' if m.get('download_available') else 'no'):<7}"
                f"{model_label(m)}")
            # V102.14.22 — a fine-tune says where it came from and whether it worked, measured on the
            # SAME pictures as its parent. `ran: False` prints the reason and never a verdict.
            for line in _finetune_lines(m):
                say(line)
            # V102.9.8 — the exported files of this model: an exported file has no row of its own
            for e in m.get("exports") or []:
                until = ("expired - export again" if e.get("state") == "expired" else
                         "no end date" if e.get("no_end_date") else f"ready until {str(e.get('ready_until'))[:16]}")
                say(f"       {e.get('label')} file #{e.get('artifact_id')}: {until}")
        say()
        say(TASK_LEGEND)
        say()
        say("Download the newest:  python trainox_cli.py download -p "
            f"\"{project['name']}\" -o .")
        # The list is on screen right now, so name one the way it is printed --
        # an id is a second lookup the person has just been shown past.
        say("Download a specific one:  ... download -p "
            f"\"{project['name']}\" -m \"<NAME>\" -o .")
        return OK

    # No -p: every model the account owns, newest first. The PROJECT column is
    # what makes this list usable rather than merely long -- `download -m NAME`
    # still wants -p, so a name on its own would send the person back to
    # `projects` to guess which one it came from.
    rows = tx.trained_models()
    if emit_json(args, rows):
        return OK
    if not rows:
        say("You have no trained models yet.")
        say('Train one:  python trainox_cli.py train -p "<PROJECT>"')
        return OK

    say(f"Your models ({len(rows)}):")
    say()
    say(f"{'ID':<7}{'PROJECT':<22}{'TASK':<21}{'METRIC (SPLIT)':<19}{'SIZE':<10}"
        f"{'READY':<7}NAME")
    for m in rows:
        # project_name is recorded on the model, so one trained under a
        # project that has since been deleted still says where it came from.
        say(f"{m.get('id', ''):<7}"
            f"{column(m.get('project_name') or '-', 22)}"
            f"{m.get('model_task', ''):<21}"
            f"{model_score_cell(m):<19}"
            f"{human_size(m.get('size_bytes', 0)):<10}"
            f"{('yes' if m.get('download_available') else 'no'):<7}"
            f"{model_label(m)}")
    say()
    say(TASK_LEGEND)
    say()
    if len(rows) >= ACCOUNT_MODEL_LIMIT:
        say(f"Only the newest {ACCOUNT_MODEL_LIMIT} are shown -- narrow it "
            'with  models -p "<PROJECT>".')
    say('One project only:  python trainox_cli.py models -p "<PROJECT>"')
    say('Download one:      python trainox_cli.py download -p "<PROJECT>" '
        '-m "<NAME>" -o .')
    return OK


DEFAULT_VARIANT = "fast"
MODEL_TIER_CHOICES = ["fast", "balanced", "accurate", "n", "s", "m", "l", "x"]


def parser_default_variant() -> str:
    """What -m is when nobody typed it.

    argparse cannot tell "the user typed -m n" from "-m defaulted to n"
    without SUPPRESS, and SUPPRESS would make every other read of args.model
    need a getattr. One constant, compared in one place, is smaller.
    """
    return DEFAULT_VARIANT


def _train_engine_label(task: str, variant: str, arch: str = "") -> str:
    """Truthful engine name printed in `train` confirmation summary for all 4 permissive tasks."""
    a = str(arch or "").strip().lower()
    t = str(task or "detect").strip().lower()
    v = str(variant or "fast").strip().lower()
    if a:
        return a
    if t == "segment":
        return "maskrcnn_v2"
    if t == "classification":
        return "convnext_tiny" if v in ("balanced", "accurate", "s", "m", "l", "x") else "mobilenet_v3_large"
    if t == "segmentation-medical":
        return "resnet34_unet" if v in ("balanced", "accurate", "s", "m", "l", "x") else "unet2d"
    return "dfine"


def cmd_train(args) -> int:
    """Train a model, watch it, and save the weights where you asked."""
    tx = client(args)
    project = tx.resolve_project(args.project)

    base = None
    variant = args.model
    task = args.task

    if args.fine_tune:
        # Fine-tuning continues ONE model. Its size and its task are already
        # decided -- a model trained as `s` cannot be continued as `m`, and a
        # detector cannot be continued as a segmenter. Asking for them again
        # only creates a way to contradict the file being loaded, so they are
        # read off the base and -m is refused rather than quietly ignored.
        base = tx.resolve_model(project["id"], args.fine_tune)
        if not base.get("download_available"):
            if local_refusal("model_expired", f"Model #{base['id']} has expired — its weights are gone, so there is nothing to continue from.",
                             "Pick another with `models`, or train from scratch."):
                return FAILED
            warn(f"Model #{base['id']} "
                 f"({base.get('display_name') or base.get('name')}) has "
                 "expired — its weights are gone, so there is nothing to "
                 "continue from.")
            warn("  -> Pick another with `models`, or train from scratch.")
            return FAILED
        if args.model != parser_default_variant():
            warn("-m/--model sets the size, and a fine-tune takes its size "
                 "from the model it continues.")
            warn(f"  -> #{base['id']} is "
                 f"'{base.get('variant') or '?'}'. Drop -m and it is used.")
            return BAD_USAGE
        if base.get("legacy_readonly"):
            if local_refusal(
                "legacy_ultralytics_retired",
                f"Model #{base['id']} is a retired legacy .pt checkpoint (read-only).",
                "Download it during the 90-day sunset or train a fresh permissive D-FINE model.",
            ):
                return FAILED
            warn(f"Model #{base['id']} is a retired legacy .pt checkpoint (read-only).")
            warn("  -> Download it or start fresh with `-m fast|balanced|accurate`.")
            return FAILED
        variant = str(base.get("size_tier") or base.get("variant") or "").strip()
        # v87.2 -- the task comes from the checkpoint, and SAYING so matters:
        # a user who typed nothing about outlines can otherwise be refused for
        # not having them. Same fact the web app shows as base_task_note.
        # Always printed to stderr (never stdout) so `--json` emits one pure JSON document.
        _CONTINUE_TASK_LABELS = {
            "detect": "BOXES",
            "segment": "OUTLINES",
            "segmentation-medical": "MEDICAL VOLUMES",
            "classification": "CLASSIFICATION",
        }
        inherited = str(base.get("model_task") or "").strip().lower()
        if inherited and inherited != task:
            task_label = _CONTINUE_TASK_LABELS.get(inherited, inherited.upper())
            warn(f"Continuing #{base['id']} trains {task_label}, because "
                 f"that is what it was trained for -- not the default.")
            if inherited == "segment":
                warn("  Outlines need an outline on EVERY object in an image; "
                     "images with a bare box on them are skipped.")
            warn("")
        task = str(base.get("model_task") or task)

    arch = str(getattr(args, "arch", "") or "").strip().lower()
    lr0 = getattr(args, "lr0", None)
    preprocess_arg = getattr(args, "preprocess", "") or None
    acked = [c.strip().upper() for c in str(getattr(args, "ack", "") or "").split(",") if c.strip()]

    # G2.7 (P2-04): `--check` is a dry-run pre-flight inspection (spends nothing); run it BEFORE
    # human spending summaries and readiness/credit gates so `--json` emits one clean structured
    # document carrying all FT_* findings, defaults, and recommended_ack.
    if args.check:
        if not base:
            if local_refusal("bad_usage", "--check needs --from: it checks what continuing from a model would mean.",
                             "Pass --from MODEL_ID alongside --check."):
                return BAD_USAGE
            warn("--check needs --from: it checks what continuing from a model would mean.")
            return BAD_USAGE
        chk = tx.finetune_check(project["id"], base["id"], task=task, epochs=args.epochs,
                                imgsz=args.imgsz, variant=variant, lr0=lr0,
                                augment=getattr(args, "augment", "") or "",
                                preprocess=preprocess_arg,
                                acknowledged=acked)
        return _print_finetune_check(args, chk)

    est_extra = {}
    if base:
        est_extra["base_artifact_id"] = base["id"]
    if arch:
        est_extra["arch"] = arch
    est = tx.estimate(project["id"], epochs=args.epochs, variant=variant,
                      task=task, imgsz=args.imgsz, lr0=lr0, **est_extra)
    est_params = ((est.raw or {}).get("params") or {}) if isinstance(est.raw, dict) else {}
    eff_epochs = (
        args.epochs
        if args.epochs is not None
        else (est_params.get("epochs") or (15 if base else 50))
    )
    eff_imgsz = (
        args.imgsz
        if args.imgsz is not None
        else (
            est_params.get("imgsz")
            or (128 if task == "classification" else 256 if task == "segmentation-medical" else 640)
        )
    )
    eff_variant = variant or est_params.get("model_variant") or DEFAULT_VARIANT

    engine_label = (
        str(base.get("arch_family") or base.get("name") or _train_engine_label(task, eff_variant, arch))
        if base else _train_engine_label(task, eff_variant, arch)
    )
    say(f"Project     {project['name']}  (#{project['id']})")
    row("images", f"{est.images_total} ({est.images_labeled} labeled)")
    row("classes", est.classes)
    if base:
        row("continue", f"{base.get('display_name') or base.get('name')}  "
                        f"(#{base['id']})")
        row("model", f"{engine_label} ({eff_variant}), {eff_epochs} more epochs, "
                     f"{eff_imgsz}px, {task}   — size and task from the "
                     "model above")
    else:
        row("model", f"{engine_label} ({eff_variant}), {eff_epochs} epochs, "
                     f"{eff_imgsz}px, {task}")
    row("gpu time", f"about {est.gpu_minutes:.0f} minutes")
    row("cost", f"{est.credits} credits   (you have {est.credits_available})")
    if args.out:
        row("save to", args.out)
    say()

    if not est.ready:
        if local_refusal("project_not_ready", "This project cannot be trained yet: " + "; ".join(est.reasons or ["(the server gave no reason)"]),
                         "Label more pictures or add classes; `estimate --json` lists the reasons."):
            return FAILED
        warn("This project cannot be trained yet:")
        for reason in est.reasons or ["(the server gave no reason)"]:
            warn(f"  - {reason}")
        return FAILED
    if est.active_job_id and not _idem(args):
        # V102 P3.5 — SKIPPED on purpose when --idempotency-key was given: a retry of the same command after a
        # timeout or a crash must reach the server, which replays the first answer (Idempotent-Replay) instead of
        # this local refusal. Without a key the pre-check still saves a pointless request.
        if local_refusal("job_already_running", f"Job #{est.active_job_id} is already running for this project. Only one at a time.",
                         "Wait for it or cancel it.", f"python trainox_cli.py status --job {est.active_job_id}"):
            return FAILED
        warn(f"Job #{est.active_job_id} is already running for this project. "
             "Only one at a time.")
        return FAILED
    if not est.can_afford:
        if local_refusal("insufficient_credits", f"Not enough credits: this needs {est.credits} and you have {est.credits_available}.",
                         "Top up in Billing, or shorten the run.", "GET /api/v1/billing/me/"):
            return FAILED
        warn(f"Not enough credits: this needs {est.credits} and you have "
             f"{est.credits_available}. Top up in Billing.")
        return FAILED
    # V102.14.22 — THE FINE-TUNE CHECK. One call, the same answer the web page shows and the same
    # answer the start route gates on; `--ack` carries the codes back.
    if base:
        chk = tx.finetune_check(project["id"], base["id"], task=task, epochs=args.epochs,
                                imgsz=args.imgsz, variant=variant, lr0=lr0,
                                augment=getattr(args, "augment", "") or "",
                                preprocess=preprocess_arg,
                                acknowledged=acked)
        if chk.get("blocks"):
            if args.json:
                print(json.dumps({
                    "ok": False,
                    "code": "finetune_blocked",
                    "message": "Fine-tune blocked: " + ", ".join(chk["blocks"]),
                    "hint": "A blocking problem cannot be acknowledged — fix the issue or train from scratch.",
                    "next_action": "Fix what the findings name, or start this run without --from.",
                    **chk,
                }, indent=2))
            else:
                _say_findings(chk, only=chk["blocks"])
                say("Nothing was started. A blocking problem cannot be acknowledged.")
            return FAILED
        if chk.get("open_warnings"):
            if args.json:
                open_w = list(chk["open_warnings"])
                print(json.dumps({
                    "ok": False,
                    "code": "finetune_unacknowledged",
                    "message": "Fine-tune warnings require explicit acknowledgement: " + ", ".join(open_w),
                    "hint": "Review each finding and re-run with --ack " + ",".join(open_w),
                    "next_action": "Re-run with --ack " + ",".join(open_w),
                    "unacknowledged_warnings": open_w,
                    "recommended_ack": open_w,
                    **chk,
                }, indent=2))
            else:
                _say_findings(chk, only=chk["open_warnings"])
                say("Nothing was started. Read the warnings above, then add:")
                say("  --ack " + ",".join(chk["open_warnings"]))
            return FAILED

    answer = confirm("Start training?", args.yes)
    if answer != YES:
        return stopped(answer)

    extra_train = {}
    # V101 F4 — the image-preparation knobs; the server refuses (never adjusts) an out-of-range value
    if getattr(args, "patience", None) is not None:
        extra_train["patience"] = args.patience
    if getattr(args, "augment", ""):
        extra_train["augment"] = args.augment
    if getattr(args, "augment_custom", ""):
        try:
            extra_train["augment_custom"] = json.loads(args.augment_custom)
        except ValueError:
            if local_refusal("bad_augment_value", "--augment-custom must be a JSON object, e.g. '{\"fliplr\": 0.5}'.",
                             "Quote the JSON in single quotes."):
                return FAILED
            warn("--augment-custom must be a JSON object, e.g. '{\"fliplr\": 0.5}'.")
            return BAD_USAGE
    if getattr(args, "preprocess", ""):
        extra_train["preprocess"] = args.preprocess
    if getattr(args, "allow_flips", False) or getattr(args, "allow_anatomical_flips", False):
        extra_train["allow_flips"] = True
        extra_train["allow_anatomical_flips"] = True
    if getattr(args, "dataset_version", ""):
        # V101 F3 — train on exactly one dataset version (number, #id or latest)
        extra_train["dataset_version_id"] = tx.resolve_version(project["id"], args.dataset_version)["id"]
    if getattr(args, "include_rejected", False):
        extra_train["include_rejected"] = True   # V102.14.8 — this run only
    if arch:
        extra_train["arch"] = arch
    job = tx.train(project["id"], epochs=args.epochs, variant=variant, idempotency_key=_idem(args),
                   task=task, imgsz=args.imgsz, lr0=lr0,
                   base_artifact_id=base["id"] if base else 0,
                   acknowledged_warnings=acked, **extra_train)
    if emit_json(args, job):
        return OK  # --json prints the created row and does not wait
    if args.no_wait:
        say(f"Job #{job.id} queued. Follow it with:")
        say(f"  python trainox_cli.py status --job {job.id}")
        return OK

    result = watch(tx, job.id, "Training")
    if result != OK:
        return result
    if not args.out:
        say()
        say("Weights are on the server. Fetch them with:")
        say(f"  python trainox_cli.py download -p \"{project['name']}\" -o .")
        return OK
    return _save_latest(tx, project, args.out)



# ------------------------------------------------------------------- V102.14.22 the fine-tune check

#: The marker printed before each severity. Words, not colour: this is read in pipes and log files.
_FT_MARK = {"block": "BLOCKED", "warn": "WARNING", "info": "note   "}


def _say_findings(chk: dict, only=None) -> None:
    """One finding per line, with its severity, its numbers and what to do about it."""
    codes = set(only) if only else None
    for f in chk.get("findings") or []:
        if codes is not None and f.get("code") not in codes:
            continue
        mark = _FT_MARK.get(str(f.get("severity")), "note   ")
        say(f"{mark}  {f.get('code')}  {f.get('title')}")
        say(f"         {f.get('message')}")
        nums = f.get("numbers") or {}
        if nums:
            say("         numbers: " + ", ".join(f"{k}={_short(v)}" for k, v in nums.items()))
        if f.get("fix"):
            say(f"         what to do: {f['fix']}")
        say()


def _short(v) -> str:
    """A number or a short list, never a wall of ids."""
    if isinstance(v, (list, tuple)):
        if len(v) > 6:
            return f"[{', '.join(str(x) for x in list(v)[:6])}, … {len(v)} in all]"
        return "[" + ", ".join(str(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {_short(x)}" for k, x in list(v.items())[:4]) + "}"
    return str(v)


def _print_finetune_check(args, chk: dict) -> int:
    """`train --from <model> --check`: say what continuing would mean, start nothing.

    0 = nothing to say · 2 = warnings to read · 1 = a blocking problem. 2 is the documented
    "findings" code this CLI already uses for `health` HIGH and a partial medical import.
    """
    blocks_list = list(chk.get("blocks") or [])
    open_w = list(chk.get("open_warnings") or [])
    ft_status = "blocked" if blocks_list else ("warnings_require_ack" if open_w else "ready")
    next_act = (
        "Fix blocking findings or start a fresh run without --from."
        if blocks_list
        else (
            "Review findings and re-run with --ack " + ",".join(open_w)
            if open_w
            else "Start fine-tuning (no warnings require acknowledgement)."
        )
    )
    payload = {
        "ok": not blocks_list,
        "check": True,
        "status": ft_status,
        "recommended_ack": open_w,
        "next_action": next_act,
        **chk,
    }
    if emit_json(args, payload):
        return FAILED if blocks_list else (BAD_USAGE if open_w else OK)
    parent = chk.get("parent") or {}
    say(f"Continuing from #{parent.get('id')} {parent.get('display_name') or ''}".rstrip())
    if not parent.get("known"):
        say(f"  (we have no training record for it: {parent.get('why_unknown')})")
    inherit = chk.get("inherit") or {}
    if inherit:
        say("  inherited: " + ", ".join(f"{k}={_short(v)}" for k, v in sorted(inherit.items())))
    d = chk.get("defaults") or {}
    if d:
        say(f"  fine-tune defaults: {d.get('epochs')} epochs, learning rate {d.get('lr0')}")
    say()
    _say_findings(chk)
    s = chk.get("summary") or {}
    say(f"{s.get('block', 0)} blocking, {s.get('warn', 0)} warning(s), {s.get('info', 0)} note(s).")
    if chk.get("blocks"):
        say("This run cannot start until those are fixed.")
        return FAILED
    if chk.get("open_warnings"):
        say("To start, say you have read them:")
        say("  --ack " + ",".join(chk["open_warnings"]))
        return BAD_USAGE
    say("Nothing to acknowledge — this fine-tune can start as it is.")
    return OK


def ask_scope(total: int, unlabeled: int):
    """Which images should this run touch? Ask, do not assume.

    "unlabeled" is the safe default and stays the default for --scope, but a
    run over the wrong set costs real credits, so when nobody said which, the
    question gets asked rather than answered on their behalf.
    """
    labeled = max(0, total - unlabeled)
    if not interactive():
        return "unlabeled"

    say("Which images should this run over?")
    say(f"  1  only the {unlabeled} with no labels yet   (default)")
    say(f"  2  all {total}, including the {labeled} already labelled")
    say()
    try:
        answer = input("  1 or 2? [1] ").strip()
    except (EOFError, KeyboardInterrupt):
        say()
        return None
    if answer in ("", "1"):
        return "unlabeled"
    if answer == "2":
        return "all"
    warn(f"'{answer}' is neither. Nothing was started.")
    return None


def warn_about_pending(tx, project, args, verb: str) -> bool:
    """A new run over images that still have suggestions waiting wastes them.

    The suggestions from the last run are still sitting in the queue. Running
    again produces a fresh set for the same images; the old ones are still
    pending, still unapproved, and the credits that produced them bought
    nothing. Worse, it is the reason a queue can hold a 0.73 box after a run
    at 0.80 -- the low one is left over from an earlier, lower threshold, and
    it looks like the threshold was ignored.

    Returns False if the user decided to stop.
    """
    counts = tx.queue_counts(project["id"])
    waiting = sum(counts.values())
    if not waiting:
        return True

    say(f"WAIT — {waiting} suggestions from an earlier run are still pending "
        f"({counts.get('label', 0)} label, {counts.get('segment', 0)} "
        "segment).")
    say()
    say("Those were paid for and never approved. This run does not replace")
    say("them: it adds more, for the same images, and the old ones stay in")
    say("the queue. If an old run used a lower threshold, its weaker boxes")
    say("are what you will see mixed in with these.")
    say()
    say("Approve or clear them first:")
    for kind in ("label", "segment"):
        if counts.get(kind):
            say(f"  python trainox_cli.py approve -p \"{args.project}\" "
                f"--kind {kind} --above 0.8")
    say()
    answer = confirm(f"Run {verb.lower()} anyway?", args.yes)
    if answer != YES:
        say("Nothing was started, nothing was charged.")
        return False
    say()
    return True


def _spend_and_watch(args, verb: str, endpoint) -> int:
    """The shared body of autolabel and autoseg.

    Both cost credits, both write into the review queue rather than into your
    dataset, and both need the same warning about that — so they are one
    function with a different verb rather than two that drift apart.
    """
    tx = client(args)
    project = tx.resolve_project(args.project)

    total = project.get("total_images", 0)
    unlabeled = project.get("unlabeled_images", 0)

    scope = args.scope or ask_scope(total, unlabeled)
    if scope is None:
        return BAD_USAGE

    # The project row carries both counts, so scope costs no extra request.
    in_scope, what = ((total, "images")
                      if scope == "all"
                      else (unlabeled, "images with no labels yet"))

    # v89 -- WHICH SPLITS. Ask the server, because the count is the only
    # honest one: "unlabeled" is geometry-aware (an image with outlines is
    # still unlabeled for auto-LABEL, and the project row cannot know which
    # of the two you are running), and the split has to be resolved against
    # this project's datasets. The same queryset backs the preview and the
    # run, so this number IS what you are about to pay for.
    #
    # It also fails EARLY on a split this project does not have -- before the
    # confirmation, before the job, before the credit hold.
    # --model is a NAME or ID. Resolve it BEFORE scope_preview so quote and
    # submit validate the exact same immutable artifact capability (G2.9 P2-03).
    pipeline = args.model_key
    chosen = ""
    resolved_model = None
    if args.model:
        resolved_model = tx.resolve_model(project["id"], args.model)
        pipeline = f"trained:artifact:{resolved_model['id']}"
        chosen = (f"{resolved_model.get('display_name') or resolved_model.get('name')}  "
                  f"(#{resolved_model['id']}, {resolved_model.get('model_task', '?')})")
    args.pipeline = pipeline

    splits = list(getattr(args, "splits", None) or [])
    preview_kind = "auto_seg" if args.kind == "segment" else "auto_label"
    held_out_warning = ""
    class_refusal = None
    capability_refusal = None
    try:
        preview = tx.scope_preview(project["id"], kind=preview_kind,
                                   scope=scope, splits=splits,
                                   pipeline=pipeline or "",
                                   prompt=getattr(args, "prompt", "") or "")
        in_scope = int(preview.get("images_count", in_scope))
        held_out_warning = preview.get("held_out_warning") or ""
        capability_refusal = preview.get("capability_refusal") or None
        class_refusal = preview.get("class_refusal") or None
        if splits:
            what = f"images in {' and '.join(preview.get('splits') or splits)}"
            if scope != "all":
                what += " with no labels yet"
    except TrainoxError as exc:
        if splits or exc.code in ("task_mismatch", "trained_model_unavailable", "legacy_ultralytics_retired", "segment_engine_migrating"):
            return show_error(exc, args.project)
    args.splits = splits

    if capability_refusal:
        ref_code = str(capability_refusal.get("code") or "task_mismatch")
        ref_detail = str(capability_refusal.get("detail") or capability_refusal.get("message") or "Model is incompatible with this run.")
        ref_hint = str(capability_refusal.get("hint") or "Choose a compatible model or workflow.")
        if local_refusal(ref_code, ref_detail, ref_hint):
            return FAILED
        say(ref_detail)
        if ref_hint:
            say(f"  -> {ref_hint}")
        say("  Nothing was started and nothing was charged.")
        return FAILED

    if class_refusal:
        if local_refusal(str(class_refusal.get("code") or "no_classes"), class_refusal.get("detail") or "This project has no classes.",
                         'Add your classes first, or use a prompt model: --prompt "dog,cat".'):
            return FAILED
        say(class_refusal.get("detail") or "")
        say('  -> Add your classes in the web app first, then run it again.')
        say('     Or use a prompt model and say what to look for:  --prompt "dog,cat"')
        say("  Nothing was started and nothing was charged.")
        return FAILED

    if resolved_model is not None:
        _mt = str(resolved_model.get("model_task") or "").strip().lower()
        if str(getattr(args, "kind", "") or "").startswith("auto_seg") or \
           "seg" in str(getattr(args, "command", "") or ""):
            if _mt == "segmentation-medical":
                say("This model predicts medical slice masks directly in a single pass.")
            elif _mt == "segment":
                say("This model predicts outlines directly (Mask R-CNN v2 single-pass).")
            else:
                say("This model predicts boxes -- SAM 2.1 will turn each box into an outline.")
            say()

    say(f"Project     {project['name']}  (#{project['id']})")
    row("run on", f"{in_scope} {what}")
    row("threshold", f"{args.threshold}   (predictions below this are "
                     "discarded by the model)")
    if chosen:
        row("model", chosen)
    elif pipeline:
        row("model", pipeline)
    else:
        row("model", "the project's default — pass --model to choose one")
    if args.prompt:
        row("prompt", args.prompt)
    if splits:
        row("splits", ", ".join(splits))
    say()

    # v89 -- said HERE, at the moment of choosing, not after the bill. Bulk
    # approval of val/test is refused on purpose; finding that out once the
    # run is paid for is the wrong order. See HELD_OUT_RULE for the why.
    if held_out_warning:
        warn(held_out_warning)
        say("  -> `trainox_cli.py rule held-out` explains why.")
        say()

    if in_scope == 0:
        if local_refusal("nothing_to_do", "Nothing to do: no images are in scope.",
                         "Every image already has labels (add --scope all), or the project has no images."):
            return FAILED
        warn("Nothing to do: no images are in scope.")
        if scope != "all":
            warn("  -> Every image already has labels. Add --scope all to "
                 "run over them again.")
        else:
            warn("  -> This project has no images. Upload some first.")
        return FAILED

    if not warn_about_pending(tx, project, args, verb):
        return OK

    say(f"{verb} SPENDS CREDITS, and it does not write labels directly:")
    say("results land in the review queue and become real labels only when")
    say("you approve them.")
    say()
    answer = confirm(f"Run {verb.lower()}?", args.yes)
    if answer != YES:
        return stopped(answer)

    args.scope = scope
    job = endpoint(tx, project["id"])
    if emit_json(args, job):
        return OK  # --json prints the queued job and does not wait
    if args.no_wait:
        say(f"Job #{job.id} queued. Follow it with:")
        say(f"  python trainox_cli.py status --job {job.id}")
        return OK

    result = watch(tx, job.id, verb)
    if result != OK:
        return result

    queue = tx.review_queue(project["id"],
                            kind=args.kind)
    say()
    say(f"{queue.total} suggestions are waiting for review.")
    say("Look at them in the web app, or accept the confident ones here:")
    say(f"  python trainox_cli.py approve -p \"{project['name']}\" --above 0.8")
    return OK


def _print_plan(args, plan: dict) -> int:
    """V102 P2 — `--plan-only`: what the description will do, in plain words (no job, no credits)."""
    if emit_json(args, plan):
        return OK
    say(plan.get("summary") or "")
    for w in plan.get("warnings") or []:
        say(f"  · {w}")
    if plan.get("unsupported"):
        say("Not supported: " + ", ".join(f"'{u['word']}' ({u['why']})" for u in plan["unsupported"]))
    say("Nothing was started. Remove --plan-only to run it.")
    return OK


def _detector_extra(args) -> dict:
    out = {}
    if getattr(args, "text_threshold", None) is not None:
        out["text_threshold"] = float(args.text_threshold)
    if getattr(args, "box_threshold", None) is not None:
        out["box_threshold"] = float(args.box_threshold)
    if getattr(args, "include_rejected", False):
        out["include_rejected"] = True   # V102.14.8 — label the Rejected series too, this run only
    return out


def cmd_autolabel(args) -> int:
    """Have a model draw boxes on your unlabeled images."""
    args.kind = "label"
    if getattr(args, "plan_only", False):
        tx = client(args)
        return _print_plan(args, tx.plan_prompt(tx.resolve_project(args.project)["id"], args.prompt or "", kind="label"))
    return _spend_and_watch(
        args, "Auto-label",
        lambda tx, pid: tx.auto_label(pid, threshold=args.threshold, idempotency_key=_idem(args),
                                      scope=args.scope,
                                      splits=args.splits,
                                      pipeline=args.pipeline,
                                      prompt=args.prompt, **_detector_extra(args)))


def cmd_autoseg(args) -> int:
    """Have a model draw outlines (masks) instead of boxes."""
    args.kind = "segment"
    if getattr(args, "plan_only", False):
        tx = client(args)
        return _print_plan(args, tx.plan_prompt(tx.resolve_project(args.project)["id"], args.prompt or "", kind="segment"))
    return _spend_and_watch(
        args, "Auto-segment",
        lambda tx, pid: tx.auto_segment(pid, threshold=args.threshold, idempotency_key=_idem(args),
                                        scope=args.scope,
                                        splits=args.splits,
                                        pipeline=args.pipeline,
                                        prompt=args.prompt, **_detector_extra(args)))


HELD_OUT_RULE = """
Why val and test are different
------------------------------
  Your val split picks which training checkpoint you keep.
  Your test split is the exam your model sits afterwards.

  Both only mean something if a PERSON looked at the labels. Approving them
  in bulk means accepting boxes a model wrote that nobody checked -- and then
  measuring that same model against them. The score comes out high and means
  nothing.

  So the server refuses bulk approval on val and test. It is not a
  permission; there is no flag here that turns it off.

  Approve them one image at a time in the web app, where you can see each
  picture before you accept it.
"""


def cmd_approve(args) -> int:
    """Turn confident suggestions into real labels."""
    tx = client(args)
    project = tx.resolve_project(args.project)

    counts = tx.queue_counts(project["id"])
    queue = tx.review_queue(project["id"], kind=args.kind)

    if queue.total == 0:
        # Never just "the review queue is empty". There are TWO queues, and
        # saying that about the one he did not fill is a true sentence that
        # reads as a false one -- he ran auto-seg, asked the label queue, and
        # was told his work was gone.
        other = "segment" if args.kind == "label" else "label"
        if emit_json(args, {"approved": 0, "kind": args.kind, "pending": counts, "message": f"Nothing pending in the {args.kind} queue."}):
            return OK
        say(f"Nothing pending in the {args.kind} queue.")
        if counts.get(other):
            say()
            say(f"But the {other} queue has {counts[other]} waiting.")
            say(f"  python trainox_cli.py approve -p \"{args.project}\" "
                f"--kind {other} --above {args.above}")
        else:
            say("The other queue is empty too, so there is nothing to review.")
        return OK

    images = {s.image_id for s in queue.suggestions}
    picked = queue.above(args.above)
    splits = tx.heldout_splits(project["id"])
    held = {s.image_id for s in picked
            if splits.get(s.dataset_id, "train") in ("val", "test")}

    say(f"Project     {project['name']}  (#{project['id']})")
    row("queue", f"{queue.total} suggestions on {len(images)} images "
                 f"({args.kind})")
    row("at >= " + str(args.above), f"{len(picked)} suggestions")
    if held:
        row("of those", f"{len(held)} images are in val/test and will be "
                        "SKIPPED")
    say()

    if not picked:
        best = max((s.confidence for s in queue.suggestions), default=0)
        say(f"Nothing reaches {args.above}. The best one is {best:.2f}.")
        say(f"  lower the bar:  --above {max(0.05, round(best - 0.05, 2))}")
        say("  or look at them yourself in the web app.")
        return OK

    say("On each image this rejects the suggestions below the line, then")
    say("approves what is left. An image with nothing above the line is left")
    say("completely alone.")
    if held:
        say(HELD_OUT_RULE.rstrip())
    say()

    answer = confirm("Go ahead?", args.yes)
    if answer != YES:
        say("Nothing was approved.")
        return OK if answer == NO else BAD_USAGE

    r = tx.approve_above(project["id"], args.above, kind=args.kind,
                         mode=args.mode)
    if emit_json(args, r):
        return OK  # --json prints the created row and does not wait
    say()
    row("approved", f"{r.get('approved', 0)} suggestions on "
                    f"{r.get('images', 0)} images")
    row("labels", f"{r.get('labels_created', 0)} written into the dataset")
    if r.get("rejected"):
        row("rejected", f"{r['rejected']} below {args.above}")
    if r.get("untouched_images"):
        row("untouched", f"{r['untouched_images']} images had nothing above "
                         f"{args.above} — still waiting for you")
    if r.get("skipped_heldout"):
        row("skipped", f"{r['skipped_heldout']} images in val/test — approve "
                       "those in the web app")
    return OK


def cmd_download(args) -> int:
    """Save a trained model to your disk."""
    tx = client(args)

    if args.model_id:
        if not JSON_MODE:
            say(f"Downloading model #{args.model_id} ...")
        return _fetch(tx, args.model_id, args.out, args=args)

    project = tx.resolve_project(args.project)

    # -m names a model the way every other command does. Without it the
    # newest one is meant, which is what _save_latest reports on.
    if args.model:
        model = tx.resolve_model(project["id"], args.model)
        if not JSON_MODE:
            say()
            say(f"Model in '{project['name']}': "
                f"{model.get('display_name') or model.get('name')}")
            if model.get("map50") is not None:
                row("mAP50", f"{float(model['map50']):.3f}")
            if model.get("size_bytes"):
                row("size", human_size(model["size_bytes"]))
        return _fetch(tx, model["id"], args.out, args=args, project_id=project["id"])

    return _save_latest(tx, project, args.out, args=args)


def _save_latest(tx: Trainox, project: dict, out: str, args=None) -> int:
    model = tx.latest_model(project["id"])
    if not JSON_MODE:
        say()
        say(f"Newest model in '{project['name']}': "
            f"{model.get('display_name') or model.get('name')}")
        if model.get("map50") is not None:
            row("mAP50", f"{float(model['map50']):.3f}")
        if model.get("size_bytes"):
            row("size", human_size(model["size_bytes"]))
    return _fetch(tx, model["id"], out, args=args, project_id=project["id"])


def _fetch(tx: Trainox, artifact_id: int, out: str, args=None, project_id: Optional[int] = None) -> int:
    state = {"last": -1}

    def progress(got: int, total: int) -> None:
        if not total or JSON_MODE:
            return
        pct = int(got * 100 / total)
        if pct != state["last"]:
            state["last"] = pct
            sys.stdout.write(f"\r{bar(pct)} {pct:>3}%  {human_size(got)}")
            sys.stdout.flush()

    started = time.time()
    path = tx.download_model(artifact_id, out,
                             on_progress=progress if (live_output() and not JSON_MODE) else None)
    if state["last"] >= 0:
        say("")
    side = None
    # V104.10 — an EXPORTED model is only half a deliverable without its sidecar (the class order, the picture size,
    # the thresholds): it is saved next to the file. A trained .safetensors model has none, and that is not an error.
    try:
        side = tx.download_model_sidecar(artifact_id, os.path.dirname(path) or ".")
    except TrainoxError as exc:
        if exc.code != "no_sidecar" and not JSON_MODE:
            warn(f"  the sidecar could not be saved: {exc.message} (code: {exc.code})")
    payload = {
        "ok": True,
        "artifact_id": int(artifact_id),
        "out_path": os.path.abspath(path),
        "bytes_written": os.path.getsize(path) if os.path.exists(path) else 0,
        "sidecar_path": os.path.abspath(side) if side else None,
    }
    if project_id is not None:
        payload["project_id"] = int(project_id)
    if args is not None and emit_json(args, payload):
        return OK
    say(f"Saved to {path}  ({time.time() - started:.0f}s)")
    if side:
        say(f"Saved the sidecar to {side}")
    return OK


def cmd_upload(args) -> int:
    """Send a folder to a project — images, and annotations if there are any.

    The whole point of this command is that it does not ask. It looks at the
    folder, says what it found, and sends it.
    """
    tx = client(args)
    wanted = str(args.project or "").strip()
    if not wanted:
        if local_refusal("bad_input", "No project name or id was given.", "Pass -p NAME or -p #ID."):
            return BAD_USAGE
        warn("No project name or id was given.")
        return BAD_USAGE

    made = False
    if wanted.startswith("#") or wanted.isdigit():
        # Never silently create a stray project from a numeric or #ID target.
        try:
            project = tx.resolve_project(wanted, allow_numeric_name_fallback=False)
        except TrainoxError as exc:
            hint = (
                f"Project {wanted} was not found. Pass an existing project ID/name, or pass a "
                "non-numeric name (with --create) to create a new project."
            )
            raise TrainoxError(exc.message, hint=hint, code="project_not_found")
    else:
        rows = tx.projects()
        exact = [p for p in rows if p.get("name") == wanted]
        if len(exact) == 1:
            project = exact[0]
        elif len(exact) > 1:
            raise TrainoxError(
                f"{len(exact)} of your projects are named '{wanted}'.",
                hint="Use the id instead: --project "
                     + " or --project ".join(f"#{p.get('id')}" for p in exact),
                code="ambiguous_project",
            )
        else:
            low = wanted.casefold()
            same = [p for p in rows if str(p.get("name", "")).casefold() == low]
            if len(same) == 1:
                project = same[0]
            elif len(same) > 1:
                raise TrainoxError(
                    f"'{wanted}' matches {len(same)} projects that differ only in capitalisation.",
                    hint="Use the id instead: --project "
                         + " or --project ".join(f"#{p.get('id')}" for p in same),
                    code="ambiguous_project",
                )
            else:
                part = [p for p in rows if low in str(p.get("name", "")).casefold()]
                if len(part) > 1 and not getattr(args, "create", False):
                    raise TrainoxError(
                        f"'{wanted}' matches {len(part)} of your projects.",
                        hint="Pass an exact project ID/name, or pass --create to create a new project.",
                        code="ambiguous_project",
                    )
                project = tx.create_project(wanted)
                made = True

    if _is_zip(args.folder):
        say(f"{args.folder}")
        say(f"  zip archive -> project '{project.get('name')}' (#{project['id']})"
            + ("  [created]" if made else ""))
        if args.split:
            warn("  --split is ignored when uploading a .zip directly")
        say()
        ans = confirm("Upload?", args.yes)
        if ans != YES:
            return stopped(ans)
        layout = None
    else:
        layout = tx.detect_dataset(args.folder)
        say(f"{layout.root}")
        say(f"  {layout.describe()}")
        if layout.labeled and not layout.has_labels:
            warn("  Those .txt files are not in YOLO format — the images will "
                 "import without labels.")
        if args.split:
            n = layout.splits.get(args.split, 0)
            say(f"  sending the '{args.split}' split only: {n} images")
        say(f"  -> project '{project.get('name')}' (#{project['id']})"
            + ("  [created]" if made else ""))

        if layout.is_segmentation:
            say("  outlines will be imported as segmentation labels")

        say()
        ans = confirm("Upload?", args.yes)
        if ans != YES:
            return stopped(ans)

    jobs = tx.import_dataset(project["id"], args.folder if _is_zip(args.folder) else layout.root,
                             split=args.split, layout=layout,
                             on_progress=None if JSON_MODE else _chunk_progress(),
                             chunk_mb=int(getattr(args, "chunk_mb", 0) or 0),
                             parallel=int(getattr(args, "parallel", 1) or 1))
    say()

    # What the SERVER found, which is the number that decides what is written.
    # Printed next to ours on purpose: if they disagree, that is worth seeing
    # before the import finishes rather than after.
    for job in jobs:
        s = job.summary or {}
        if s:
            say(f"  server read: {s.get('images', '?')} images, "
                f"{s.get('labeled', 0)} labelled, "
                f"annotations={s.get('annotations', '?')}, "
                f"splits={','.join(s.get('splits') or []) or '-'}")

    if args.no_wait:
        if emit_json(args, {
            "ok": True,
            "waited": False,
            "project_id": project["id"],
            "project_name": project.get("name"),
            "created_project": made,
            "jobs": [{"id": j.id, "status": j.status, "summary": j.summary} for j in jobs],
        }):
            return OK
        say()
        for job in jobs:
            say(f"Queued as job #{job.id}.")
        say(f"  watch:  python trainox_cli.py status --job {jobs[0].id} -f")
        return OK

    say()
    worst = OK
    final_jobs = []
    for job in jobs:
        code = watch(tx, job.id, "Import", emit_result_json=False)
        worst = code if code != OK else worst
        try:
            final_j = tx.job(job.id)
        except Exception:
            final_j = job
        final_jobs.append({
            "id": final_j.id,
            "status": final_j.status,
            "progress": final_j.progress,
            "message": final_j.message,
            "summary": final_j.summary or job.summary,
        })
    if emit_json(args, {
        "ok": worst == OK,
        "waited": True,
        "project_id": project["id"],
        "project_name": project.get("name"),
        "created_project": made,
        "jobs": final_jobs,
    }):
        return worst
    if worst == OK:
        say()
        say("Next:")
        say(f'  python trainox_cli.py estimate -p "{project.get("name")}"')
    return worst


def cmd_export(args) -> int:
    """Build a dataset archive on the server and bring it home."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    existing_job_id = int(getattr(args, "job", 0) or 0)
    should_wait = not bool(getattr(args, "no_wait", False))
    if getattr(args, "wait", False):
        should_wait = True

    if existing_job_id:
        job = tx.job(existing_job_id)
    else:
        say(f"Exporting '{project['name']}' as {args.format}"
            f"{'' if args.images else ' (labels only, no images)'} ...")
        version_id = None
        if getattr(args, "dataset_version", ""):
            version_id = tx.resolve_version(project["id"], args.dataset_version)["id"]   # V101 F3
        job = tx.export_dataset(project["id"], fmt=args.format, idempotency_key=_idem(args),
                                include_rejected=bool(getattr(args, "include_rejected", False)),
                                include_images=args.images,
                                boxes_as_polygons=args.boxes_as_polygons,
                                dataset_version_id=version_id)

    if not should_wait:
        dl_url = f"/api/v1/jobs/{job.id}/export-download/"
        if emit_json(args, {
            "ok": True,
            "job_id": job.id,
            "id": job.id,
            "status": job.status,
            "phase": job.status,
            "completed": job.status == "succeeded",
            "waited": False,
            "downloaded": False,
            "download_url": dl_url,
            "job": _jsonable(job),
        }):
            return OK
        say(f"Queued as job #{job.id}.")
        say(f"  watch it:     python trainox_cli.py status --job {job.id} -f")
        say(f"  fetch it:     python trainox_cli.py export -p \"{args.project}\" "
            f"--job {job.id} -o .")
        return OK

    code = OK if job.status == "succeeded" else watch(tx, job.id, "Export", emit_result_json=False)
    try:
        final_job = tx.job(job.id)
    except Exception:
        final_job = job
    if code != OK:
        if emit_json(args, {
            "ok": False,
            "job_id": job.id,
            "id": job.id,
            "status": final_job.status,
            "phase": final_job.status,
            "completed": False,
            "waited": True,
            "downloaded": False,
            "job": _jsonable(final_job),
        }):
            return code
        return code

    path = _download_export_path(tx, job.id, args.out)
    dl_url = f"/api/v1/jobs/{job.id}/export-download/"
    if emit_json(args, {
        "ok": True,
        "job_id": job.id,
        "id": job.id,
        "status": "succeeded",
        "phase": "completed",
        "completed": True,
        "waited": True,
        "downloaded": True,
        "out_path": os.path.abspath(path),
        "download_url": dl_url,
        "job": _jsonable(final_job),
    }):
        return OK
    return OK


def _download_export_path(tx: Trainox, job_id: int, out: str) -> str:
    state = {"last": -1}

    def progress(got: int, total: int) -> None:
        if not total or JSON_MODE:
            return
        pct = int(got * 100 / total)
        if pct != state["last"]:
            state["last"] = pct
            sys.stdout.write(f"\r{bar(pct)} {pct:>3}%  {human_size(got)}")
            sys.stdout.flush()

    started = time.time()
    path = tx.download_export(job_id, out,
                              on_progress=progress if (live_output() and not JSON_MODE) else None)
    if state["last"] >= 0:
        say("")
    say(f"Saved to {path}  ({time.time() - started:.0f}s)")
    return path


def _fetch_export(tx: Trainox, job_id: int, out: str) -> int:
    _download_export_path(tx, job_id, out)
    return OK


def cmd_backup(args) -> int:
    """Copy a project to disk in YOLO layout, without asking the server to
    build anything. Needs only a `read` key, and can be re-run."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    say(f"Backing up '{project['name']}' to {args.out} ...")

    def progress(done: int, total: int) -> None:
        if live_output():
            sys.stdout.write(f"\r  {done}/{total} images")
            sys.stdout.flush()

    r = tx.backup_project(project["id"], args.out,
                          with_images=args.images, on_progress=progress)
    if emit_json(args, r):
        return OK  # --json prints the created row and does not wait
    if live_output():
        say("")
    say()
    row("folder", r.folder)
    row("images", f"{r.downloaded} downloaded, {r.already_had} already there"
                  + (f", {r.failed} failed" if r.failed else ""))
    row("boxes", r.boxes)
    row("classes", ", ".join(r.classes[:12]) + ("..." if len(r.classes) > 12 else ""))
    # A partial backup that prints like a whole one is how a restore discovers
    # the gap later, so the exit code carries it too.
    return OK if not r.failed else JOB_FAILED


def cmd_usage(args) -> int:
    """Where the credits went."""
    if args.ledger:
        return cmd_ledger(args)
    tx = client(args)
    u = tx.usage(window_days=args.days)
    if emit_json(args, u):
        return OK

    row("available", f"{u.available_credits} credits"
                     + (f"  ({u.held_credits} held)" if u.held_credits else ""))
    row("images", f"{u.images_used} of "
                  f"{u.image_limit if u.image_limit else 'unlimited'}")
    row("storage", f"{human_size(u.storage_bytes_used)} of "
                   f"{human_size(u.storage_bytes_limit)}"
                   + (f"  · {u.storage_per_month_credits:g} credits/month"
                      if u.storage_per_month_credits else ""))
    if u.next_charge_credits:
        row("next rent", f"{u.next_charge_credits} credits "
                         f"in {u.next_charge_in_days} day(s)")
    say()
    say(f"Last {u.window_days} days")
    row("spent", u.spent)
    row("added", u.added)
    if u.reserved:
        # Held-then-returned is normal: every run holds an estimate up front.
        # Printed because a user reading only "reserved" panics at a number
        # many times their balance.
        row("held", f"{u.reserved} reserved, {u.returned} given back")
        say("              (a run holds its estimate up front, then returns "
            "what it did not use)")
    if u.estimate_accuracy:
        row("accuracy", f"{u.estimate_accuracy:.0%} of what was held was "
                        "actually spent")
    if not u.breakdown:
        say()
        say("Nothing spent in this window.")
        return OK

    say()
    width = max(len(b.label) for b in u.breakdown)
    for b in u.breakdown:
        say(f"  {b.label:<{width}}  {b.credits:>7} credits  "
            f"{bar(int(b.share * 100), 12)} {b.share:>5.1%}"
            + (f"   {b.runs} runs" if b.runs else ""))
    say()
    say(f"  full ledger:  python trainox_cli.py usage --ledger")
    return OK


def cmd_ledger(args) -> int:
    """The raw transaction rows."""
    tx = client(args)
    rows = tx.transactions(limit=args.limit)
    if not rows:
        say("No transactions.")
        return OK
    say(f"{'WHEN':<12}{'KIND':<10}{'CREDITS':>9}  {'AFTER':>8}  NOTE")
    for t in rows:
        when = str(t.get("created_at") or "")[:10]
        kind = str(t.get("kind") or "")
        credits = t.get("credits")
        # A CHARGE and a GRANT are both positive integers in the ledger; the
        # sign is in the kind, not the number, and printing them identically
        # is how "spent 22000" reads as "received 22000".
        sign = "-" if kind.upper() in ("CHARGE", "HOLD") else "+"
        # Right-align the SIGNED value as one string; aligning the number and
        # prefixing the sign leaves "-       1", which reads as a column of
        # minus signs rather than as amounts.
        say(f"{when:<12}{kind:<10}{sign + str(credits):>9}  "
            f"{t.get('balance_after_available'):>8}  {str(t.get('note') or '')[:40]}")
    return OK


def cmd_estimate(args) -> int:
    """What a training run would cost, without starting one."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    arch = str(getattr(args, "arch", "") or "").strip().lower()
    lr0 = getattr(args, "lr0", None)
    est = tx.estimate(project["id"], epochs=args.epochs, variant=args.variant,
                      task=args.task, imgsz=args.imgsz, arch=arch, lr0=lr0)
    if emit_json(args, est):
        return OK

    row("project", f"{est.project_name} (#{est.project_id})")
    row("images", f"{est.images_labeled} labeled of {est.images_total}")
    sdiag = (est.raw or {}).get("series_diagnostics") if isinstance(est.raw, dict) else None
    if isinstance(sdiag, dict):
        row("series", f"{sdiag.get('total_imported_series', 0)} imported · "
                      f"{sdiag.get('volumetric_series', 0)} volumetric · "
                      f"{sdiag.get('eligible_labeled_series', 0)} masked")
    row("classes", est.classes)
    # V109 B — a run that cannot start is not priced (the same rule as the /train page): only the reasons below
    row("cost", f"{est.credits} credits  (~{est.gpu_minutes:.0f} GPU minutes)" if est.ready
        else "— (nothing to price: the run cannot start yet, see why below)")
    row("balance", f"{est.credits_available} credits")
    say()
    if est.active_job_id:
        say(f"A job is already running in this project: #{est.active_job_id}.")
    if not est.ready:
        warn("Not ready to train:")
        for reason in est.reasons:
            warn(f"  - {reason}")
        return JOB_FAILED
    if not est.can_afford:
        warn(f"Not enough credits: {est.credits} needed, "
             f"{est.credits_available} available.")
        return JOB_FAILED
    est_params = ((est.raw or {}).get("params") or {}) if isinstance(est.raw, dict) else {}
    eff_epochs = args.epochs if args.epochs is not None else (est_params.get("epochs") or 50)
    say("Ready. To start it:")
    say(f'  python trainox_cli.py train -p "{args.project}" '
        f"-m {args.variant} -e {eff_epochs}")
    return OK


def cmd_predict(args) -> int:
    """Run one of your models over one image on your disk.

    The server sends back coordinates, never a picture. The drawing happens
    here, so the colours, the line width and the file format are yours to
    change, and the numbers are yours to use for something else entirely.
    """
    tx = client(args)
    project = tx.resolve_project(args.project)
    model = tx.resolve_model(project["id"], args.model or "latest")

    if not getattr(args, "image", None):
        # v94 — the batch lane: a dataset, the whole project, a zip or a folder.
        return cmd_predict_batch(args, tx, project, model)

    source = os.path.expanduser(args.image)
    say(f"Project     {project['name']}  (#{project['id']})")
    row("model", f"{model.get('display_name') or model.get('name')}  "
                 f"(#{model['id']}, {model.get('model_task', '?')})")
    row("image", source)
    row("keep at", f"{args.conf} confidence or better")
    say()
    say("Running on the server ...")

    result = tx.predict(source, project["id"], model["id"], idempotency_key=_idem(args),
                        confidence=args.conf)
    if emit_json(args, result):
        return OK  # --json prints the created row and does not wait

    dets = [d for d in result.get("detections", [])
            if float(d.get("conf") or 0) >= args.conf]
    task = result.get("task", "detect")
    say(f"{len(dets)} found in {result.get('ms', 0)} ms  ({task})")
    say()

    if not dets:
        say("Nothing above that confidence. Try a lower --conf.")
        return OK

    for d in dets[:args.show]:
        box = d.get("box") or {}
        shape = "polygon" if d.get("polygon") else "box"
        say(f"  {d.get('name', '?'):<16}{float(d.get('conf', 0)):.3f}  "
            f"{shape:<8}"
            f"x1={box.get('x1', 0):.4f} y1={box.get('y1', 0):.4f} "
            f"x2={box.get('x2', 0):.4f} y2={box.get('y2', 0):.4f}"
            + (f"  ({len(d['polygon'])} points)" if d.get("polygon") else ""))
    if len(dets) > args.show:
        say(f"  ... and {len(dets) - args.show} more (--show {len(dets)} "
            "for all)")
    say()

    written = save_predictions(source, dets, result, args.out)
    for path in written:
        say(f"Saved {path}")
    return OK


_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")


def _zip_folder(folder: str):
    """Zip every image under `folder` into a temp file; (path, count).

    Stored, not deflated: pictures are already compressed and a 2 GB zip
    that takes a minute to build helps nobody. Relative paths are kept so
    the annotated zip and the CSV name the files the way the user does.
    """
    import tempfile
    import zipfile

    root = os.path.abspath(os.path.expanduser(folder))
    if not os.path.isdir(root):
        raise TrainoxError(f"No such folder: {root}", code=Code.LOCAL)
    paths = []
    for dirpath, _dirs, files in os.walk(root):
        for f in sorted(files):
            if f.lower().endswith(_IMAGE_EXTS) and not f.startswith("._"):
                paths.append(os.path.join(dirpath, f))
    if not paths:
        raise TrainoxError(f"No images under {root}.",
                           hint="Predict reads jpg, png, webp, bmp and tif files.",
                           code=Code.LOCAL)
    fd, zpath = tempfile.mkstemp(prefix="trainox-predict-", suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_STORED) as zf:
        for pth in paths:
            zf.write(pth, arcname=os.path.relpath(pth, root).replace(os.sep, "/"))
    return zpath, len(paths)


def _pick_dataset(tx, project: dict, wanted: str) -> dict:
    """A dataset of this project by id, name or split. Refuses ambiguity."""
    rows = tx.datasets(project["id"])
    w = str(wanted or "").strip()
    if w.isdigit():
        hit = [d for d in rows if int(d.get("id") or 0) == int(w)]
    else:
        hit = [d for d in rows if str(d.get("name") or "").lower() == w.lower()]
        if not hit:
            hit = [d for d in rows if str(d.get("split") or "").lower() == w.lower()]
    if len(hit) == 1:
        return hit[0]
    names = ", ".join(f"{d.get('name')} (#{d.get('id')})" for d in rows) or "none"
    raise TrainoxError(
        (f"No dataset called {w!r} in {project['name']}." if not hit
         else f"{len(hit)} datasets match {w!r} in {project['name']}."),
        hint=f"This project has: {names}. Use the id to be exact.",
        code=Code.NOT_FOUND if not hit else Code.AMBIGUOUS)


def _ordinal(n: int) -> str:
    n = int(n)
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _clock(seconds: float) -> str:
    s = int(max(0, seconds or 0))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _print_results(res) -> None:
    if getattr(res, "is_video", False):
        v = res.video
        row("video", f"{_clock(float(v.get('duration_seconds') or 0))} at {float(v.get('fps') or 0):g} fps, "
                     f"{v.get('frame_count') or '?'} frames")
        row("frames", f"{res.images} predicted")
    else:
        row("images", res.images)
    summary = (res.raw or {}).get("summary") if isinstance(getattr(res, "raw", None), dict) else None
    if isinstance(summary, dict) and summary.get("images_predicted") is not None:
        row("evaluated", f"{summary.get('images_total', res.images)} total · "
                         f"{summary.get('images_predicted', 0)} predicted · "
                         f"{summary.get('images_abstained', 0)} abstained")
    else:
        row("detections", res.detections)
    for name, n in list(res.per_class.items())[:8]:
        row(f"  {name}", n)
    if len(res.per_class) > 8:
        row("  ...", f"{len(res.per_class) - 8} more classes")
    if res.gpu_seconds:
        row("gpu time", f"{res.gpu_seconds:.1f} s")
    if res.research_use_only:
        say("  Research use only - not for clinical diagnosis or patient management.")


def _download_results(tx, job_id: int, out: str) -> int:
    try:
        paths = tx.download_predict_outputs(job_id, out or ".")
    except TrainoxError as exc:
        return show_error(exc)
    for pth in paths:
        say(f"Saved {pth}")
    return OK


def cmd_predict_batch(args, tx, project: dict, model: dict) -> int:
    """Predict over many images. Holds credits; the charge is real GPU time."""
    picked = [n for n in ("dataset", "all_images", "zip", "folder", "video") if getattr(args, n, None)]
    if len(picked) != 1:
        warn("Say what to predict over: -i PHOTO for one picture (free), or ONE of "
             "--dataset NAME, --all-images, --zip FILE, --folder DIR, --video FILE "
             "(these spend credits).")
        return BAD_USAGE
    stride = max(1, int(getattr(args, "every", 1) or 1))
    if stride != 1 and not getattr(args, "video", None):
        warn("--every only applies to --video.")
        return BAD_USAGE

    classes = [c.strip() for c in str(args.classes or "").split(",") if c.strip()]
    outputs = [o.strip() for o in str(args.outputs or "").split(",") if o.strip()]
    # V102 P8.2 — opt-in heat maps (stills only; a video run has no such output and drops the kind)
    if getattr(args, "heatmaps", False) and "heatmaps" not in outputs:
        outputs.append("heatmaps")
    src: dict = {}
    label = ""
    tmp_zip = ""
    try:
        if args.dataset:
            ds = _pick_dataset(tx, project, args.dataset)
            src = {"dataset_id": int(ds["id"])}
            label = f"dataset {ds.get('name')} (#{ds['id']})"
        elif args.all_images:
            src = {"whole_project": True}
            label = "every image in the project"
        else:
            if args.folder:
                tmp_zip, n = _zip_folder(args.folder)
                say(f"Zipped {n} images from {os.path.abspath(os.path.expanduser(args.folder))}")
                upload_path = tmp_zip
            elif args.video:
                upload_path = os.path.expanduser(args.video)
            else:
                upload_path = os.path.expanduser(args.zip)
            say("Uploading ...")
            inp = tx.upload_predict_input(project["id"], upload_path)
            if not inp.ready:
                raise TrainoxError(
                    f"The upload was not accepted: {inp.error or inp.status}",
                    hint="Fix the file and try again. Nothing was charged.",
                    code=Code.INPUT_NOT_READY)
            src = {"input_id": inp.id}
            if inp.kind == "video":
                fps = float(inp.raw.get("fps") or 0)
                dur = float(inp.raw.get("duration_seconds") or 0)
                label = (f"video {inp.filename} ({_clock(dur)} at {fps:g} fps, "
                         f"{inp.raw.get('frame_count') or inp.image_count} frames, input #{inp.id})")
            else:
                label = f"upload {inp.filename} ({inp.image_count} images, input #{inp.id})"
    finally:
        if tmp_zip:
            try:
                os.remove(tmp_zip)
            except OSError:
                pass

    est = tx.predict_estimate(project["id"], model["id"], conf=args.conf, iou=args.iou,
                              imgsz=args.imgsz, classes=classes, frame_stride=stride,
                              outputs=outputs, **src)
    say(f"Project     {project['name']}  (#{project['id']})")
    row("model", f"{model.get('display_name') or model.get('name')}  "
                 f"(#{model['id']}, {model.get('model_task', '?')})")
    if args.video:
        every = "every frame" if stride == 1 else f"every {_ordinal(stride)} frame"
        row("run on", f"{est.images} frames ({every}) - {label}")
    else:
        row("run on", f"{est.images} images - {label}")
    row("keep at", f"{args.conf} confidence or better, iou {args.iou}, {args.imgsz}px")
    if classes:
        row("classes", ", ".join(classes))
    row("outputs", ", ".join(outputs))
    row("credits", f"holds {est.credits} of your {est.credits_available}; the charge "
                   f"is the real GPU time (about {est.gpu_seconds} s)")
    if not est.ready:
        if local_refusal("project_not_ready", "This run cannot start yet: " + "; ".join(est.reasons), "The reasons name what is missing."):
            return FAILED
        say()
        say("This run cannot start yet:")
        for r in est.reasons:
            say(f"  - {r}")
        return FAILED
    # v94 W5 — the same content, model and settings already ran and its files
    # still exist: say where they are BEFORE asking to spend (owner's #734/#735).
    prev = est.previous_run or {}
    if prev.get("job_id") and not getattr(args, "run_again", False):
        say()
        what = "video" if prev.get("is_video") else "input"
        say(f"This {what} was already predicted with this model and these settings: "
            f"job #{prev['job_id']} ({prev.get('status')}, {str(prev.get('finished_at') or prev.get('created_at') or '')[:16]}).")
        c = prev.get("counters") or {}
        if c.get("processed") is not None:
            say(f"  {c.get('processed'):,} {c.get('unit') or 'images'} · {int(c.get('detections') or 0):,} detections"
                + (f" · files until {str(prev.get('files_expire_at'))[:10]}" if prev.get("files_expire_at") else ""))
        say(f"  download it:  python trainox_cli.py results {prev['job_id']} -o DIR")
        say(f"  run it again: add --run-again (holds about {prev.get('run_again_credits') or est.credits} credits)")
        say("Nothing was started, nothing was charged.")
        return OK
    if args.max_credits and est.credits > args.max_credits:
        if local_refusal("above_max_credits", f"Refused: the hold ({est.credits}) is above --max-credits {args.max_credits}.",
                         "Raise --max-credits or predict on fewer pictures. Nothing was started, nothing was charged."):
            return FAILED
        say()
        say(f"Refused: the hold ({est.credits}) is above --max-credits {args.max_credits}.")
        say("Nothing was started, nothing was charged.")
        return FAILED

    say()
    say("This SPENDS CREDITS.")
    answer = confirm("Start the prediction?", args.yes)
    if answer != YES:
        return stopped(answer)

    job = tx.predict_batch(project["id"], model["id"], conf=args.conf, iou=args.iou, idempotency_key=_idem(args) or "",
                           imgsz=args.imgsz, classes=classes, outputs=outputs,
                           frame_stride=stride, run_again=bool(getattr(args, "run_again", False)),
                           **src)
    if emit_json(args, job):
        return OK  # --json prints the queued job and does not wait (results: `results JOB -o DIR`)
    if args.no_wait:
        say(f"Started job #{job.id}.")
        say(f"  watch it:   python trainox_cli.py status --job {job.id} -f")
        say(f"  results:    python trainox_cli.py results {job.id} -o DIR")
        return OK

    code = watch(tx, job.id, "Prediction")
    if code != OK:
        return code
    res = tx.predict_results(job.id)
    _print_results(res)
    say()
    return _download_results(tx, job.id, args.out)


def cmd_models_set_default(args) -> int:
    """Make one trained model the project default for Auto-Label, Auto-Seg, and /detect/ ('none' clears it)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    raw = str(getattr(args, "model_id", "") or "").strip()
    aid = None if raw.lower() in ("none", "0", "off", "clear") else int(raw)
    out = tx.set_default_model(project["id"], aid)
    if emit_json(args, out):
        return OK
    if aid is None:
        say(f"Cleared the project default model for {project.get('name', '')}.")
    else:
        say(f"Project default model of {project.get('name', '')}: #{aid} (used by Auto-Label, Auto-Seg, and /detect/ when no model is specified).")
    return OK


def cmd_models_upload(args) -> int:
    """Upload permissive .safetensors model weights into a project."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.upload_model(os.path.expanduser(args.file), project_id=project["id"])
    if emit_json(args, out):
        return OK
    say(f"Uploaded {os.path.basename(args.file)} as model #{out.get('id', '?')} of {project.get('name', '')}.")
    return OK


def cmd_detect(args) -> int:
    """The public API from the command line: one picture, effective minimum 1 credit/call (see --info). `--info`: live price & limits."""
    tx = client(args)
    if getattr(args, "info", False):
        out = tx.detect_info()
        if emit_json(args, out):
            return OK
        say(f"effective cost     {out.get('credits_per_call')} credit/call (nominal {out.get('per_image_credits')} credits/picture, rounded up per call)")
        say(f"rate limit         {out.get('rate_limit')} per key")
        say(f"largest picture    {out.get('max_image_mb')} MB")
        say(f"results kept       {out.get('results_ttl_days')} days")
        say(f"key scope          {out.get('scope')}")
        return OK
    if not args.project:
        if local_refusal("project_required", "-p/--project is needed to send a picture.", "Name the project whose model detects.",
                         "detect -p NAME -i PICTURE"):
            return FAILED
        warn("-p/--project is needed to send a picture (or use --info).")
        return BAD_USAGE
    project = tx.resolve_project(args.project)
    model = tx.resolve_model(project["id"], args.model or "latest") if args.model else None
    say(f"Project     {project['name']}  (#{project['id']})")
    if model:
        row("model", f"{model.get('display_name') or model.get('name')}  (#{model['id']})")
    else:
        row("model", "the project default model (or its newest)")
    row("picture", args.image_url or os.path.expanduser(args.image))
    row("price", "effective 1 credit/call minimum for a single image (run `detect --info` for live nominal vs per-call rate)")
    say()
    say("This SPENDS CREDITS.")
    answer = confirm("Send it?", args.yes)
    if answer != YES:
        return stopped(answer)
    job = tx.detect(project["id"], args.image or "", image_url=args.image_url or "",
                    artifact_id=int(model["id"]) if model else 0, conf=args.conf,
                    imgsz=getattr(args, "imgsz", None),
                    classes=[c.strip() for c in str(args.classes or "").split(",") if c.strip()],
                    annotated=bool(args.annotated))
    if emit_json(args, job):
        return OK  # --json prints the created row and does not wait
    d = job.raw.get("detect") or {}
    cr = d.get("credits") or {}
    say(f"Queued as job #{job.id} · held {cr.get('held', '?')} credit(s) · results at {d.get('results', '')}")
    if args.no_wait:
        say(f"  results:    python trainox_cli.py results {job.id} -o DIR")
        return OK
    code = watch(tx, job.id, "Detect")
    if code != OK:
        return code
    res = tx.predict_results(job.id)
    _print_results(res)
    # V101 F10 — the detections themselves, inline (public detect jobs carry them in /results/)
    for det in (res.raw.get("detections") or [])[:50]:
        b = det.get("box") or {}
        say(f"  {det.get('class')}  {float(det.get('confidence') or 0):.2f}  box x={b.get('x')} y={b.get('y')} "
            f"w={b.get('w')} h={b.get('h')}")
    say()
    return _download_results(tx, job.id, args.out)


def cmd_runs(args) -> int:
    """v94 W5 — every predict run, so a finished one can always be found again."""
    tx = client(args)
    if getattr(args, "delete_input", None):
        tx.delete_predict_input(int(args.delete_input))
        if emit_json(args, {"deleted_input": int(args.delete_input)}):
            return OK
        say(f"Predict input #{args.delete_input} deleted.")
        return OK
    project = tx.resolve_project(args.project) if args.project else None
    if args.model and not project:
        warn("-m needs -p: a model name is looked up inside a project.")
        return BAD_USAGE
    model = tx.resolve_model(project["id"], args.model) if (project and args.model) else None
    rows = tx.predict_runs(project_id=project["id"] if project else 0,
                           artifact_id=int(model["id"]) if model else 0,
                           limit=max(1, min(200, int(args.limit or 20))))
    if emit_json(args, {"runs": rows, "count": len(rows)}):
        return OK
    if not rows:
        say("No predict runs" + (f" in {project['name']}" if project else "") + ".")
        return OK
    for r in rows:
        c = r.get("counters") or {}
        n = c.get("processed")
        what = f"{n:,} {c.get('unit') or 'images'}" if isinstance(n, int) else "-"
        dets = c.get("detections")
        files = (f"files until {str(r.get('files_expire_at'))[:10]}" if r.get("files_available")
                 else ("files expired" if r.get("status") == "succeeded" else ""))
        say(f"#{r['job_id']:<6} {str(r.get('status') or ''):<10} {str(r.get('created_at') or '')[:16].replace('T', ' ')}  "
            f"{what} · {f'{dets:,}' if isinstance(dets, int) else '-'} detections  {files}")
        say(f"        {r.get('model_display_name') or ''} · {r.get('source_label') or ''}")
    say()
    say("Download one:  python trainox_cli.py results JOB -o DIR")
    return OK


def cmd_results(args) -> int:
    """The summary of a finished predict job, and its files when -o is given."""
    tx = client(args)
    res = tx.predict_results(args.job)
    if getattr(args, "json", False) and not args.out:
        emit_json(args, res.raw or {"job_id": res.job_id, "status": res.status, "images": res.images, "detections": res.detections, "expired": res.expired})
        return FAILED if res.expired else OK
    say(f"Job #{res.job_id}  {res.status}")
    _print_results(res)
    if res.expired:
        say()
        say("The files have expired; run the prediction again to get new ones.")
        return FAILED
    if not args.out:
        say()
        say("Add -o DIR to download results.json, the annotated " +
            ("video and the per-second CSV." if res.is_video else "zip and the CSV."))
        return OK
    say()
    rc = _download_results(tx, res.job_id, args.out)
    emit_json(args, {**(res.raw or {"job_id": res.job_id, "status": res.status}), "downloaded_to": os.path.abspath(args.out), "exit": rc})
    return rc


def save_predictions(source: str, dets, result: dict, out: str):
    """Write the JSON always, and the drawn image when Pillow is here.

    The JSON is the deliverable: it is the numbers, and it never depends on a
    library being installed. The picture is a convenience, so its absence is
    a note rather than a failure -- a run that found the objects should not
    end in an error because a drawing library is missing.
    """
    from trainox import _split_destination, _safe_filename

    stem = _safe_filename(os.path.splitext(os.path.basename(source))[0]
                          or "prediction")
    folder, _ = _split_destination(out or ".", stem)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        raise TrainoxError(f"Could not create {folder}: {exc}", code=Code.LOCAL)

    written = []
    json_path = os.path.join(folder, f"{stem}_predictions.json")
    payload = {"image": os.path.abspath(source),
               "width": result.get("width"), "height": result.get("height"),
               "task": result.get("task"), "ms": result.get("ms"),
               "detections": dets}
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    written.append(json_path)

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        say("(Pillow is not installed, so only the numbers were written.")
        say("  pip install pillow   to also get the drawn image)")
        return written

    drawn = draw_detections(source, dets, Image, ImageDraw)
    image_path = os.path.join(folder, f"{stem}_predicted.jpg")
    drawn.convert("RGB").save(image_path, quality=92)
    written.append(image_path)
    return written


# Enough colours that neighbouring classes never share one, chosen to stay
# legible on both a dark and a light photograph.
_COLOURS = [(239, 68, 68), (34, 197, 94), (59, 130, 246), (234, 179, 8),
            (168, 85, 247), (20, 184, 166), (249, 115, 22), (236, 72, 153)]


def draw_detections(source: str, dets, Image, ImageDraw):
    """Boxes for a detector, outlines for a segmenter.

    Coordinates arrive as 0..1 of the image, so they are multiplied by the
    real size here. That is the whole reason the server does not send a
    picture: the same numbers fit an image of any size, including the
    full-resolution original the model never saw.
    """
    img = Image.open(source).convert("RGBA")
    w, h = img.size
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(overlay)
    line = max(2, round(min(w, h) / 350))

    for d in dets:
        colour = _COLOURS[int(d.get("class_id") or 0) % len(_COLOURS)]
        poly = d.get("polygon")
        if poly and len(poly) >= 3:
            points = [(p[0] * w, p[1] * h) for p in poly]
            pen.polygon(points, fill=colour + (70,), outline=colour + (255,))
            pen.line(points + [points[0]], fill=colour + (255,), width=line)
            x, y = min(p[0] for p in points), min(p[1] for p in points)
        else:
            b = d.get("box") or {}
            x, y = b.get("x1", 0) * w, b.get("y1", 0) * h
            pen.rectangle([x, y, b.get("x2", 0) * w, b.get("y2", 0) * h],
                          outline=colour + (255,), width=line)

        text = f"{d.get('name', '?')} {float(d.get('conf', 0)):.2f}"
        # The label sits inside the shape when the shape touches the top edge,
        # so it is never drawn off the canvas.
        ty = y - line - 12 if y > 14 else y + line
        pen.rectangle([x, ty, x + 7.5 * len(text) + 6, ty + 13],
                      fill=colour + (220,))
        pen.text((x + 3, ty + 2), text, fill=(255, 255, 255, 255))

    return Image.alpha_composite(img, overlay)


# ===========================================================================
#  v96 — medical: terms, imports, series, evaluation report
# ===========================================================================
PARTIAL, CANCELED, OVER_CAP, TERMS_NOT_ACCEPTED = 2, 4, 5, 6

_DICOM_WHITELIST_HINT = ("Kept: rows, columns, spacing, window, rescale, modality, body part (fixed vocabulary), "
                         "laterality, view, sex M/F/O, an age BAND, slice geometry. Every UID becomes a salted hash. "
                         "Everything else — names, IDs, dates, descriptions, private tags, overlays, sequences — is dropped.")


def _medical_preflight(path: str) -> dict:
    """What the server will do to this archive, computed LOCALLY: file count, how many look like
    DICOM, and (when pydicom is installed here) which header tags will be dropped. Nothing is sent."""
    import zipfile

    out = {"files": 0, "dicom": 0, "sampled": 0, "tags_dropped": None, "bytes": os.path.getsize(path)}
    try:
        with zipfile.ZipFile(path) as zf:
            infos = [zi for zi in zf.infolist() if not zi.is_dir()]
            out["files"] = len(infos)
            try:
                import pydicom  # optional on the client
            except ImportError:
                pydicom = None
            dropped, kept = set(), set()
            for zi in infos[:48]:
                out["sampled"] += 1
                with zf.open(zi) as fh:
                    head = fh.read(132)
                    if len(head) >= 132 and head[128:132] == b"DICM":
                        out["dicom"] += 1
                        if pydicom is not None and out["dicom"] <= 8:
                            try:
                                ds = pydicom.dcmread(fh if False else zf.open(zi), stop_before_pixels=True)
                                for el in ds:
                                    kw = el.keyword or str(el.tag)
                                    (kept if kw in _KEPT_KEYWORDS else dropped).add(kw)
                            except Exception:  # noqa: BLE001
                                pass
            if out["sampled"] and out["sampled"] < out["files"]:
                out["dicom"] = int(round(out["dicom"] * out["files"] / out["sampled"]))
            if pydicom is not None:
                out["tags_dropped"] = sorted(dropped)
                out["tags_kept"] = sorted(kept)
    except zipfile.BadZipFile:
        raise TrainoxError(f"{path} is not a zip archive.", hint="Zip the DICOM files (folders inside are fine).", code=Code.LOCAL)
    return out


_KEPT_KEYWORDS = {
    "Rows", "Columns", "SamplesPerPixel", "PhotometricInterpretation", "BitsAllocated", "BitsStored", "HighBit",
    "PixelRepresentation", "PlanarConfiguration", "RescaleSlope", "RescaleIntercept", "WindowCenter", "WindowWidth",
    "PixelSpacing", "ImagerPixelSpacing", "SliceThickness", "SpacingBetweenSlices", "ImagePositionPatient",
    "ImageOrientationPatient", "InstanceNumber", "NumberOfFrames", "Modality", "BodyPartExamined", "Laterality",
    "ViewPosition", "PatientSex", "PatientAge", "PixelData", "SeriesInstanceUID", "StudyInstanceUID", "SOPInstanceUID",
}


def _zip_dicom_folder(folder: str):
    """Zip EVERY file under `folder` (DICOM often has no extension). (path, count)."""
    import tempfile
    import zipfile

    root = os.path.abspath(os.path.expanduser(folder))
    if not os.path.isdir(root):
        raise TrainoxError(f"No such folder: {root}", code=Code.LOCAL)
    paths = []
    for dirpath, _dirs, files in os.walk(root):
        for f in sorted(files):
            if not f.startswith("."):
                paths.append(os.path.join(dirpath, f))
    if not paths:
        raise TrainoxError(f"Nothing under {root}.", code=Code.LOCAL)
    fd, zpath = tempfile.mkstemp(prefix="trainox-medical-", suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for pth in paths:
            zf.write(pth, arcname=os.path.relpath(pth, root).replace(os.sep, "/"))
    return zpath, len(paths)


def _import_line(m) -> str:
    p = m.progress or {}
    seen, total = p.get("seen") or 0, p.get("total")
    eta = p.get("eta_seconds")
    tail = f" · about {int(eta)} s left" if isinstance(eta, (int, float)) and eta else ""
    return f"{m.status:<9} {bar(m.percent)} {m.percent:>3}%  {p.get('stage', '')} · {seen}{f'/{total}' if total else ''} files · {p.get('converted', 0)} converted · {p.get('rejected', 0)} rejected{tail}"


def _show_import(m) -> None:
    row("import", f"#{m.id} ({m.kind})")
    row("status", m.status + (" · released" if m.released else ""))
    row("progress", f"{m.percent}% · {(m.progress or {}).get('stage', '')}")
    rs = m.report_summary or {}
    if rs.get("converted") is not None:
        row("converted", rs.get("converted"))
        row("rejected", rs.get("rejected"))
    if m.staged_count:
        row("waiting to release", f"{m.staged_count} picture(s)" + (f", {m.flagged_count} flagged for burned-in text" if m.flagged_count else ""))
    if m.series:
        row("series", ", ".join(f"#{s['id']} {s.get('modality') or s.get('kind')} ×{s.get('frame_count') or s.get('source_count')}" for s in m.series[:8]))
    if m.error_code:
        row("error", f"{m.error_code}: {m.error_message}")
    for a in m.next_actions or []:
        row("next", f"{a['method']} {a['path']} — {a['why']}")


def cmd_medical_terms(args) -> int:
    """Show or accept the de-identification terms of a medical project."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    if args.verb == "accept":
        cfg = tx.medical_config()
        if not JSON_MODE:
            say("You are about to confirm, for project "
                f"'{project['name']}' (terms {cfg['consent']['text_version']}):")
            for t in cfg["consent"]["terms"]:
                say(f"  · {t}")
        if confirm(f'"{cfg["consent"]["statement"]}" — confirm?', args.yes) != YES:
            if local_refusal("terms_not_accepted", "De-identification terms were not accepted.",
                             "Pass -y/--yes to confirm acceptance."):
                return TERMS_NOT_ACCEPTED
            say("Not accepted.")
            return TERMS_NOT_ACCEPTED
        d = tx.medical_terms_accept(project["id"])
        if emit_json(args, {"project_id": project["id"], **d}):
            return OK
        say(f"Accepted (terms {d.get('accepted_text_version')}, via {d.get('via')}).")
        return OK
    d = tx.medical_terms(project["id"])
    if emit_json(args, {"project_id": project["id"], **d}):
        return OK
    row("project", f"#{project['id']} {project['name']} ({d.get('modality')})")
    row("required", d.get("required"))
    row("accepted", f"{d.get('confirmed')}" + (f" (terms {d.get('accepted_text_version')}, via {d.get('via')}, {d.get('confirmed_at')})" if d.get("confirmed") else ""))
    row("current terms", d.get("text_version"))
    for t in d.get("terms", []):
        say(f"  · {t}")
    return OK


def cmd_medical_import(args) -> int:
    """Import DICOM (now) — NIfTI, video and slides when the server has them."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    kind = args.kind
    # V102 P13.2 — a plain video goes into ANY project; DICOM, NIfTI and slides carry patient data and need
    # a medical one. `video import` is the same command under a name a non-medical user would look for.
    if kind != "video" and (project.get("modality") or "general") == "general":
        if local_refusal("medical_project_required", f"Project '{project['name']}' is a general project. {kind.upper()} is only imported into a medical project, where it is de-identified.",
                         "Set a medical modality first, or import a video, which any project may do.",
                         f"python trainox_cli.py project modality -p \"{project['name']}\" radiology"):
            return FAILED
        warn(f"Project '{project['name']}' is a general project. {kind.upper()} is only imported into a "
             "medical project, where it is de-identified. A plain video needs no such thing.")
        say(f"  Fix: python trainox_cli.py project modality -p \"{project['name']}\" radiology   (or any medical modality)")
        return FAILED
    cfg = tx.medical_config()
    info = cfg["imports"].get(kind, {})
    if not info.get("available"):
        if local_refusal("not_available_yet", f"The {kind} import is not available on this server.", info.get("hint") or ""):
            return FAILED
        warn(f"The {kind} import is not available on this server. {info.get('hint') or ''}")
        return FAILED
    src = os.path.expanduser(args.source)
    tmp = None
    try:
        if os.path.isdir(src):
            tmp, n = _zip_dicom_folder(src)
            say(f"Zipped {n} file(s) from {src}.")
            path = tmp
        else:
            path = src
            if not os.path.isfile(path):
                raise TrainoxError(f"No such file: {path}", code=Code.LOCAL)
        pf = _medical_preflight(path) if kind == "dicom" else {"files": 1, "dicom": 0, "bytes": os.path.getsize(path), "tags_dropped": "n/a"}
        say(f"Pre-flight (local, nothing sent yet): {pf['files']} file(s), {_fmt_size(pf['bytes'])}"
            + (f", {pf['dicom']} look like DICOM" if kind == "dicom" else ""))
        if pf.get("tags_dropped") == "n/a" and kind == "video":
            say("  Video: frames only — the container's metadata and the audio track are never read or stored; a multi-frame DICOM goes through the header whitelist.")
        elif pf.get("tags_dropped") == "n/a":
            say("  NIfTI: only shape, voxel size, datatype, orientation and the window leave the header; descrip / aux_file / intent_name / db_name are dropped.")
        elif pf.get("tags_dropped") is not None:
            say(f"  Header tags that will be DROPPED (from a sample): {', '.join(pf['tags_dropped'][:40]) or 'none seen'}")
            say(f"  Kept: {', '.join(pf.get('tags_kept', [])) or 'none seen'}")
        else:
            say(f"  {_DICOM_WHITELIST_HINT}")
            say("  (pip install pydicom here to see the exact tags of your files before uploading.)")
        est = tx.medical_estimate(project["id"], kind=kind, size_bytes=pf["bytes"], source_items=pf.get("dicom") or pf["files"], window=args.window or "")
        row("pictures to create", est.get("images_to_create"))
        row("credits", f"{est['credits']['hold']} (available {est['credits']['available']})")
        for c in est.get("caps_hit", []):
            warn(f"cap {c['cap']}: {c['value']:,} over the limit {c['limit']:,} — {c['effect']}")
            if c["effect"].startswith("refused"):
                return OVER_CAP
        if not est["credits"]["enough"]:
            warn("Not enough credits.")
            return int(globals().get("NO_CREDITS", FAILED))
        say()
        say(f"Terms {cfg['consent']['text_version']}: " + cfg["consent"]["statement"] + ".")
        if confirm("Confirm that these files are de-identified and yours to use, and start the import?", args.yes) != YES:
            say("Nothing was uploaded.")
            return TERMS_NOT_ACCEPTED
        dataset_id = None
        if args.dataset:
            dataset_id = _pick_dataset(tx, project, args.dataset)["id"]
        import hashlib

        with open(path, "rb") as fh:
            digest = hashlib.sha256(fh.read(1024 * 1024)).hexdigest()[:16]
        idem = _idem(args) or f"cli-{project['id']}-{kind}-{digest}-{pf['bytes']}"
        say("Uploading…")
        class_map = None
        if getattr(args, "class_map", ""):
            with open(os.path.expanduser(args.class_map), encoding="utf-8") as fh:
                class_map = json.load(fh)
        _via: dict = {}
        if getattr(args, "via_storage", False):
            # V102 P3 — the large-file path: presign → PUT the bytes to storage → the import takes the key
            import requests as _rq

            pre = tx.medical_import_presign(project["id"], kind=kind, filename=os.path.basename(path),
                                            size_bytes=os.path.getsize(path), content_type="application/octet-stream")
            with open(path, "rb") as fh:
                _rq.put(pre["url"], data=fh, headers=pre.get("headers") or {}, timeout=3600).raise_for_status()
            _via = {"input_key": pre["key"]}
            say(f"Uploaded to storage ({os.path.getsize(path) // 1_000_000} MB); the import takes the key.")
        m = tx.medical_import(project["id"], path, kind=kind, dataset_id=dataset_id, window=args.window or "", **_via,
                              windows=[w.strip() for w in (args.windows or "").split(",") if w.strip()] or None,
                              axis=getattr(args, "axis", "") or "", labels_path=os.path.expanduser(args.labels) if getattr(args, "labels", "") else "",
                              class_map=class_map, stride_s=getattr(args, "stride_s", None) or None,
                              every_n_frames=getattr(args, "every_n", None) or None, max_frames=getattr(args, "max_frames", None) or None,
                              auto_release=args.auto_release, source_items=pf.get("dicom") or 0,
                              idempotency_key=idem, confirm_deidentified=True)
        if m.raw.get("replayed") and not JSON_MODE:
            say(f"This archive was already imported as #{m.id} (same Idempotency-Key); showing that one.")
        if not args.wait:
            payload = {
                "id": m.id,
                "import_id": m.id,
                "project_id": project["id"],
                "kind": kind,
                "status": m.status,
                "released": m.released,
                "staged_count": m.staged_count,
                "flagged_count": m.flagged_count,
                **(m.raw if isinstance(m.raw, dict) else {}),
            }
            if emit_json(args, payload):
                return OK
            say(f"Import #{m.id} is {m.status}.")
            say(f"  python trainox_cli.py medical imports show -p \"{project['name']}\" {m.id}")
            return OK
        if not JSON_MODE:
            say(f"Import #{m.id} is {m.status}.")
            say("Watching:")
        last = {"line": ""}

        def tick(mm):
            line = _import_line(mm)
            if line != last["line"]:
                if not JSON_MODE:
                    say("  " + line)
                last["line"] = line

        m = tx.wait_for_medical_import(project["id"], m.id, on_progress=tick)
        payload = {
            "id": m.id,
            "import_id": m.id,
            "project_id": project["id"],
            "kind": kind,
            "status": m.status,
            "released": m.released,
            "staged_count": m.staged_count,
            "flagged_count": m.flagged_count,
            **(m.raw if isinstance(m.raw, dict) else {}),
        }
        if emit_json(args, payload):
            return m.exit_code
        say()
        _show_import(m)
        if m.has_pictures and not m.released and args.auto_release is False:
            say(f"  Read the report, then release: python trainox_cli.py medical imports release -p \"{project['name']}\" {m.id}")
        return m.exit_code
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _fmt_size(n: int) -> str:
    n = int(n or 0)
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else (f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n // 1000} KB")


def cmd_medical_imports(args) -> int:
    """list | show | cancel | release | report."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    verb = args.verb
    if verb == "list":
        rows = tx.medical_imports(project["id"], status=args.status or "")
        if emit_json(args, {
            "project_id": project["id"],
            "count": len(rows),
            "imports": [
                {"id": m.id, "kind": m.kind, "status": m.status, "released": m.released,
                 "staged_count": m.staged_count, "flagged_count": m.flagged_count,
                 **(m.raw if isinstance(m.raw, dict) else {})}
                for m in rows
            ],
        }):
            return OK
        if not rows:
            say("No medical imports in this project.")
            return OK
        for m in rows:
            rs = m.report_summary or {}
            say(f"  #{m.id:<5} {m.kind:<6} {m.status:<9} {'released' if m.released else (f'{m.staged_count} staged' if m.staged_count else '')}"
                f"  {rs.get('converted', '')}{'/' + str(rs.get('rejected')) + ' rejected' if rs.get('rejected') else ''}")
        return OK
    if not args.id:
        if local_refusal("bad_input", f"Say which import: medical imports {verb} -p NAME ID"):
            return BAD_USAGE
        warn(f"Say which import: medical imports {verb} -p NAME ID")
        return BAD_USAGE
    if verb == "show":
        m = tx.medical_import_detail(project["id"], args.id)
        if emit_json(args, {"id": m.id, "project_id": project["id"], "kind": m.kind, "status": m.status,
                            "released": m.released, **(m.raw if isinstance(m.raw, dict) else {})}):
            return OK
        _show_import(m)
        return OK
    if verb == "cancel":
        m = tx.cancel_medical_import(project["id"], args.id)
        if emit_json(args, {"id": m.id, "project_id": project["id"], "status": m.status,
                            **(m.raw if isinstance(m.raw, dict) else {})}):
            return OK
        say(f"Import #{m.id} is {m.status}.")
        return OK
    if verb == "release":
        m = tx.medical_import_detail(project["id"], args.id)
        if not m.has_pictures:
            if local_refusal("import_not_ready", f"Import #{m.id} is {m.status}; only a done or partial import can be released.",
                             "Wait for the import to finish.", f"python trainox_cli.py import status medical-{m.id}"):
                return FAILED
            warn(f"Import #{m.id} is {m.status}; only a done or partial import can be released.")
            return FAILED
        if m.flagged_count and not args.include_flagged and not JSON_MODE:
            say(f"{m.flagged_count} picture(s) were flagged for burned-in text and will stay back (add --include-flagged to release them too).")
        d = tx.release_medical_import(project["id"], args.id, include_flagged=args.include_flagged, idempotency_key=f"cli-release-{args.id}-{int(args.include_flagged)}")
        if emit_json(args, {"project_id": project["id"], "import_id": int(args.id), **(d if isinstance(d, dict) else {})}):
            return OK
        rel = d.get("release", {})
        if rel.get("already_released"):
            say(f"Import #{args.id} was already released.")
        else:
            say(f"Released {rel.get('released', 0)} picture(s) into the dataset; {rel.get('held_back_flagged', 0)} held back.")
        return OK
    if verb == "report":
        rep = tx.medical_import_report(project["id"], args.id)
        if args.out:
            out_file = os.path.expanduser(args.out)
            with open(out_file, "w", encoding="utf-8") as fh:
                json.dump(rep, fh, indent=1)
            if emit_json(args, {"project_id": project["id"], "import_id": int(args.id),
                                "out_path": os.path.abspath(out_file), **(rep if isinstance(rep, dict) else {})}):
                return OK
            say(f"Saved {args.out}.")
            return OK
        if emit_json(args, {"project_id": project["id"], "import_id": int(args.id), **(rep if isinstance(rep, dict) else {})}):
            return OK
        row("profile", f"{rep.get('profile')} v{rep.get('version')}")
        row("seen / converted / rejected", f"{rep.get('seen')} / {rep.get('converted')} / {rep.get('rejected')}")
        # V102.4.8 — a skip is an outcome a person has to see, not a line buried in `rejects`
        dup = int(rep.get("skipped_duplicate_series") or 0)
        if dup:
            row("skipped, already here", f"{dup} picture(s) belong to series this project already holds")
        for n_ in (rep.get("notes") or []):
            say(f"  {n_}")
        row("dropped header tags", ", ".join(f"{g} {n}" for g, n in (rep.get("dropped_tags_by_group") or {}).items()) or "—")
        bi = rep.get("burned_in") or {}
        row("burned-in text check", f"flagged {bi.get('flagged', 0)} · clean {bi.get('clean', 0)} · not run {bi.get('not_run', 0)}")
        for r in (rep.get("rejects") or [])[:50]:
            say(f"  {r['file']}: {r['code']} — {r['message']}")
        return OK
    return BAD_USAGE


def cmd_series(args) -> int:
    """list | show | rename | delete."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    if args.verb == "list":
        rows = tx.series(project["id"])
        if emit_json(args, rows):
            return OK
        if not rows:
            say("No series in this project.")
            return OK
        for s_ in rows:
            say(f"  #{s_['id']:<5} {s_['kind']:<13} {s_.get('modality') or '':<4} {s_['label']:<24} {s_['frame_count']} picture(s)")
        return OK
    if not args.id:
        warn(f"Say which series: series {args.verb} -p NAME ID")
        return BAD_USAGE
    if args.verb == "show":
        d = tx.series_detail(project["id"], args.id)
        if emit_json(args, {"project_id": project["id"], "series_id": d.get("id", int(args.id)), **d}):
            return OK
        row("series", f"#{d['id']} {d['label']} ({d['kind']}, {d.get('modality') or '-'})")
        row("pictures", d["frame_count"])
        row("geometry", json.dumps({k: v for k, v in (d.get("meta") or {}).items() if k != "window"}))
        row("window", json.dumps((d.get("meta") or {}).get("window")))
        for im in d.get("images", {}).get("results", [])[:20]:
            say(f"  image #{im['id']} · slice {im.get('instance_index')}{' · FLAGGED' if im.get('flagged') else ''}")
        return OK
    if args.verb == "rename":
        d = tx.rename_series(project["id"], args.id, args.label or "")
        if emit_json(args, {"project_id": project["id"], "series_id": d.get("id", int(args.id)), **d}):
            return OK
        say(f"Series #{d['id']} is now '{d['label']}'.")
        return OK
    if args.verb == "delete":
        if confirm(f"Delete series #{args.id} and every picture in it? This cannot be undone.", args.yes) != YES:
            if local_refusal("confirmation_required", "Deleting a series cannot be undone; pass -y/--yes to confirm."):
                return BAD_USAGE
            say("Nothing deleted.")
            return OK
        d = tx.delete_series(project["id"], args.id)
        if emit_json(args, {"project_id": project["id"], "series_id": int(args.id), **(d if isinstance(d, dict) else {})}):
            return OK
        say(f"Deleted series #{args.id}: {d.get('deleted_images')} picture(s) purged.")
        return OK
    return BAD_USAGE


def cmd_eval(args) -> int:
    """The held-out evaluation report of a trained model (json | csv | citation)."""
    tx = client(args)
    fmt = "csv" if args.csv else ("citation" if args.cite else "json")
    if args.project:
        project = tx.resolve_project(args.project)
        model = tx.resolve_model(project["id"], args.model)
        artifact_id = int(model["id"])
    else:
        artifact_id = int(args.model)
    out = tx.evaluation(artifact_id, fmt=fmt)
    if fmt == "json":
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(out, fh, indent=1)
            say(f"Saved {args.out}.")
            return OK
        if not out.get("available"):
            if local_refusal("evaluation_not_available", f"No held-out evaluation for artifact #{artifact_id}.", str(out.get("next_action") or "")):
                return FAILED
            say(f"No held-out evaluation for artifact #{artifact_id}: {out.get('next_action')}")
            return FAILED
        t = out["test"]
        v1 = out.get("v1") or {}
        row("model", f"{out['model']['name']} (#{artifact_id})")
        row("test images", t.get("images"))
        row("precision / recall", f"{t.get('precision')} / {t.get('recall')}")
        row("mAP50 / mAP50-95", f"{t.get('mAP50')} / {t.get('mAP50_95')}")
        tp = v1.get("threshold_provenance") if isinstance(v1, dict) else None
        if isinstance(tp, dict) and (tp.get("source") or tp.get("threshold_source")):
            row("thresholds", f"{tp.get('source') or tp.get('threshold_source')} ({tp.get('split') or tp.get('threshold_split') or 'unrecorded'})")
        cov = v1.get("eval_coverage") if isinstance(v1, dict) else None
        if isinstance(cov, dict) and (cov.get("sampling_mode") or cov.get("evaluated_images") is not None):
            mode = cov.get("sampling_mode") or ("capped" if cov.get("capped") else "full")
            seed_s = f", seed {cov.get('sampling_seed')}" if cov.get("sampling_seed") is not None else ""
            row("coverage", f"{mode} ({cov.get('evaluated_images')}/{cov.get('total_images')}{seed_s})")
        row("fingerprint", out["provenance"]["test_split"].get("fingerprint"))
        say(out["ruo_sentence"])
        return OK
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(out)
        say(f"Saved {args.out}.")
    else:
        say(out)
    return OK


def cmd_project_modality(args) -> int:
    """Change a project's kind of pictures (PATCH modality)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    d = tx.set_modality(project["id"], args.modality)
    if emit_json(args, d):
        return OK
    say(f"Project '{d['name']}' is now a {d['modality']} project" + (" (medical, research use only)." if d["modality"] != "general" else "."))
    return OK


def _import_status_lines(d: dict) -> None:
    say(f"Import {d.get('id')}  {d.get('kind')}")
    row("title", d.get("title") or "")
    row("status", d.get("status") or "")
    pct = int(d.get("progress") or 0)
    row("progress", f"{bar(pct)} {pct}%")
    if d.get("message"):
        row("message", d.get("message"))
    q = d.get("queue") or {}
    if q.get("position"):
        eta = q.get("eta_seconds") or 0
        row("queue", f"position {q.get('position')} ({q.get('ahead', 0)} ahead)" + (f" · about {int(eta)} s" if eta else ""))
    c = d.get("counters") or {}
    if c.get("total") or c.get("done"):
        row("files", f"{c.get('done', 0)}{'/' + str(c['total']) if c.get('total') else ''}" + (f" · {c.get('failed')} rejected" if c.get("failed") else ""))
    if d.get("error"):
        row("error", d.get("error"))
    for a in d.get("next_actions") or []:
        row("next", f"{a.get('method')} {a.get('path')} — {a.get('why', '')}")


def cmd_import(args) -> int:
    """V100 T3 — `import status ID [--watch] [--json]`: one door for every kind of import.

    ID is a job id (dataset zip, images zip) or medical-<n> (a medical import). The same fields
    the Activity page shows: status, progress, queue position + ETA, counters, next actions.
    """
    tx = client(args)
    if args.verb == "discard":
        out = tx.discard_image_import(int(str(args.id).replace("medical-", "")))
        if emit_json(args, out):
            return OK
        say(f"Import {args.id}: the kept archive was discarded.")
        return OK
    if args.verb != "status":
        warn("Say what to do: import status ID [--watch]  ·  import discard ID")
        return BAD_USAGE
    import json as _json

    d = tx.import_status(args.id)
    if args.json and not args.watch:
        emit_json(args, d)   # stdout, like every other --json answer
        return OK
    finished = str(d.get("status") or "") in ("succeeded", "failed", "canceled")
    if finished and emit_json(args, d):   # --watch on an import that is already over
        return OK if d.get("status") != "failed" else JOB_FAILED
    _import_status_lines(d)
    if not args.watch or finished:
        return OK if d.get("status") != "failed" else JOB_FAILED
    say()
    say("Ctrl+C stops watching; the import keeps running on the server.")
    state = {"line": ""}

    def show(row_: dict) -> None:
        pct = int(row_.get("progress") or 0)
        q = row_.get("queue") or {}
        tail = f" · queue {q.get('position')}" if q.get("position") else ""
        line = f"\r{bar(pct)} {pct:>3}%  {str(row_.get('status') or ''):<9} {(row_.get('message') or '')[:44]}{tail}"
        if live_output():
            sys.stdout.write(line.ljust(len(state["line"])))
            sys.stdout.flush()
            state["line"] = line
        else:
            say(line.strip())

    try:
        final = tx.wait_for_import(args.id, poll_seconds=2, on_progress=show)
    except KeyboardInterrupt:
        say("\n")
        say(f"Stopped watching. Import {args.id} is still running.")
        say(f"  check it:  python trainox_cli.py import status {args.id}")
        return OK
    say("\n")
    st = str(final.get("status") or "")
    if emit_json(args, final):
        return OK if st == "succeeded" else JOB_FAILED
    if st == "succeeded":
        say(f"Done. {final.get('message') or ''}".rstrip())
        return OK
    say(f"Import {args.id} {st}. {final.get('error') or final.get('message') or ''}".rstrip())
    return JOB_FAILED


def cmd_status(args) -> int:
    """What is running, or what one job is doing."""
    tx = client(args)

    if args.job:
        job = tx.job(args.job)
        if emit_json(args, job):
            return OK
        say(f"Job #{job.id}  {job.kind}")
        row("status", job.status)
        row("progress", f"{bar(job.progress)} {job.progress}%")
        if job.message:
            row("message", job.message)
        if job.error:
            row("error", job.error)
        if job.training_end:
            # V101 F4 — why the training run ended, in the server's own words
            row("ended", job.training_end.get("text", ""))
        # V102.14.11 — why a queued job is still queued, in the server's own words. The field rides on the
        # job row (`queue.why`), so the CLI, the library, the MCP tool and every
        # screen quote one sentence; a worker that is up but refusing this kind looked identical to a
        # worker that was never started, and both looked identical to "0 %".
        why = ((job.raw or {}).get("queue") or {}).get("why") or {}
        if why.get("message"):
            row("waiting", why["message"])
            row("what to do", why.get("next_action") or "")
            # V102.14.13 — at most two places to go, and the server only offers a live one
            for link in (why.get("links") or []):
                row("where", f"{link.get('label')}: {link.get('href')}")
            row("reason code", why.get("code") or "")
        if args.follow and not job.finished:
            say()
            return watch(tx, job.id, job.kind.title())
        return OK

    # V100 T8 — first line: is the server there, and since when not
    try:
        h = tx.health()
        row("server", f"reachable ({h['latency_ms']} ms)")
        # V102.14.14 — the owner asked for one line that says whether this deployment can be written to.
        # A BOOLEAN from the server (never the address): with no address configured, every screen shows
        # its state and the Settings link and offers no e-mail line, which is easy to mistake for a bug.
        if isinstance(h.get("support_contact"), dict):
            row("support contact", "set" if h["support_contact"].get("available") else
                                   "NOT set (TRAINOX_SUPPORT_EMAIL on the server)")
    except TrainoxError as exc:
        first = note_unreachable()
        row("server", f"unreachable {_since_text(first)}")
        warn(f"  -> {exc.hint}")
        return UNREACHABLE

    project_id = 0
    if args.project:
        project_id = tx.resolve_project(args.project)["id"]

    jobs = tx.jobs(project_id=project_id, limit=args.limit,
                   status=args.status, kind=args.kind)
    if emit_json(args, jobs):
        return OK
    if not jobs:
        # "No jobs." after a filter is a true sentence that reads as a false
        # one about the account -- the same mistake v80.1 and v82 both made.
        # Name the filter that produced the emptiness.
        picked = [w for w in (f"status={args.status}" if args.status else "",
                              f"kind={args.kind}" if args.kind else "",
                              f"project={args.project}" if args.project else "")
                  if w]
        if picked:
            say(f"No jobs matching {', '.join(picked)}.")
            say("  see everything:  python trainox_cli.py status")
        else:
            say("No jobs.")
        return OK
    # v83 — the widths come from the rows, not from a guess. KIND was padded
    # to 13; 'export_dataset' and 'import_dataset' are 14, so those lines
    # printed 'export_datasetsucceeded' with no gap and the STATUS column
    # stopped lining up. Measuring costs one pass over a list already in
    # memory, and it cannot be wrong again when a longer kind is added.
    kind_w = max(len('KIND'), max(len(j.kind or '') for j in jobs)) + 2
    stat_w = max(len('STATUS'), max(len(j.status or '') for j in jobs)) + 2
    id_w = max(len('JOB'), max(len(str(j.id)) for j in jobs)) + 2  # V100 T3 — "medical-<n>" ids are wider than 8
    say(f"{'JOB':<{id_w}}{'KIND':<{kind_w}}{'STATUS':<{stat_w}}{'%':<5}TITLE")
    for job in jobs:
        say(f"{str(job.id):<{id_w}}{job.kind:<{kind_w}}{job.status:<{stat_w}}"
            f"{job.progress:<5}{(job.title or '')[:40]}")
        # V102.14.11 — a queued job that is going nowhere says so right under its own line, rather than
        # showing "queued 0" forever and leaving the person to guess which of five things is wrong.
        why = ((job.raw or {}).get("queue") or {}).get("why") or {}
        if why.get("message"):
            say(f"{'':<{id_w}}⌛ {why['message']}")
            if why.get("next_action"):
                say(f"{'':<{id_w}}→ {why['next_action']}")
    return OK


def cmd_cancel(args) -> int:
    """Ask a running job (or medical-<n> import) to stop."""
    import re as _re

    raw_id = str(getattr(args, "job_id", "") or "").strip()
    if not _re.fullmatch(r"(?:\d+|medical-\d+)", raw_id):
        if local_refusal(
            "bad_usage",
            f"Invalid job id {raw_id!r}; pass a numeric job id or medical-<n>.",
            "List active jobs with `python trainox_cli.py status`.",
        ):
            return BAD_USAGE
        warn(f"Invalid job id {raw_id!r}; pass a numeric job id or medical-<n>.")
        return BAD_USAGE
    job_ref = raw_id if raw_id.startswith("medical-") else int(raw_id)
    label_id = raw_id if raw_id.startswith("medical-") else f"#{job_ref}"

    tx = client(args)
    # V102.4.15 — say what cancelling THIS kind does before asking, and afterwards. The old wording charged
    # every job ("GPU time already used is still charged") including the free ones; the sentence now comes
    # from the job itself (`cancel_note`), which is the same one the dialog shows.
    note, charged, stops_within = "", True, ""
    try:
        row = tx.job(job_ref)
        facts = (getattr(row, "raw", None) or {}).get("cancel_note") or {}
        note, charged = str(facts.get("note") or ""), bool(facts.get("costs_credits", True))
        stops_within = str(facts.get("stops_within") or "")
    except Exception:  # noqa: BLE001 — a cancel must not fail because the preview could not be read
        pass
    if note:
        say(note)
    answer = confirm(f"Cancel job {label_id}?", args.yes)
    if answer != YES:
        say("The job was left alone.")
        return OK if answer == NO else BAD_USAGE
    job = tx.cancel_job(job_ref)
    if emit_json(args, job):
        return OK  # --json prints the created row and does not wait
    say(f"Job {label_id} is now {job.status}.")
    # V102.14.19 — "running" after a cancel is the TRUTH (a live worker has been asked, §23e), and on its
    # own it reads like the cancel failed, which is exactly what the owner reported. `stops_within` says
    # where the run can stop, from the job itself, so this line and the dialog cannot disagree.
    if str(job.status) in ("queued", "running"):
        say(stops_within or "The worker has been asked to stop at the next safe point.")
        if raw_id.startswith("medical-"):
            say(f"Ask again with: python trainox_cli.py import status {raw_id}")
        else:
            say(f"Ask again with: python trainox_cli.py job {job_ref}")
    if charged:
        say("Credits held for the unused part come back when it actually stops. "
            "GPU time already used is still charged.")
    else:
        say("This kind of job costs no credits, so there is nothing to refund.")
    return OK


def cmd_whoami(args) -> int:
    """Who the saved key belongs to, and what it may do."""
    me = client(args).whoami()
    if emit_json(args, me):
        return OK
    row("email", me.email)
    row("key", f"{me.key_name} ({me.key_masked})")
    row("scope", f"{me.scope}   {_scope_note(me.scope)}")
    row("credits", f"{me.credits_available} available, {me.credits_held} held")
    row("images", f"{me.images_used} of "
                  f"{me.image_limit if me.image_limit else 'unlimited'}")
    if me.key_limit:
        row("key cap", f"{me.key_spent} of {me.key_limit} credits spent")
    row("server", get_base_url(args))
    return OK


# ===========================================================================
#  Arguments
# ===========================================================================

EPILOG = """
the two switches you will type most
  -p  which project   id, exact name, or a unique part of the name
  -m  which model     'latest', id, or a unique part of the model name
  Neither needs an id you have to look up. Quote names with spaces.
  On `train` and `estimate`, -m is the model SIZE (n s m l x) instead.

examples
  python trainox_cli.py login
  python trainox_cli.py projects
  python trainox_cli.py models                      every model, with names
  python trainox_cli.py models    -p test           just this project's
  python trainox_cli.py train     -p test -m s -e 50 -o D:\\models
  python trainox_cli.py autolabel -p test --threshold 0.4 -m latest
  python trainox_cli.py approve   -p test --above 0.8
  python trainox_cli.py autoseg   -p test
  python trainox_cli.py download  -p test -m "test v2" -o D:\\models
  python trainox_cli.py predict   -p test -m "test v2" -i photo.jpg -c 0.4 -o D:\\out
  python trainox_cli.py status    -p test

fine-tuning
  python trainox_cli.py models -p test              see what you have
  (`models` with no -p lists every project's, so you can find a name)
  python trainox_cli.py train  -p test --from latest -e 30
  The size (n/s/m/l/x) and the task come from the model you continue.

windows
  Do not leave a backslash at the end of a quoted path: "D:\\models\\" is
  read by the shell as an escaped quote. Write "D:\\models" or D:\\models
  python trainox_cli.py predict -p "Qr" --dataset test -o ./out      # many images, three files, spends credits
  python trainox_cli.py predict -p "Qr" --video clip.mp4 --every 3 -o ./out   # a video: annotated mp4 + per-second counts
  python trainox_cli.py detect  -p "Qr" -i photo.jpg -o ./out            # the public API: flat price per picture
  python trainox_cli.py results 702 -o ./out                        # fetch a finished run later
"""


def add_project(parser) -> None:
    parser.add_argument("-p", "--project", required=True, metavar="NAME",
                        help="project name (or id). 'test' finds 'test'; a "
                             "partial name works if only one project matches")



# ---------------------------------------------------------------------------
# V100 T9 — parity with the pages: datasets, classes, pictures, labels, review, archive, the studio link
# ---------------------------------------------------------------------------
def _ids(values) -> List[int]:
    if values is None:
        return []
    seq = [values] if isinstance(values, (str, bytes, int)) else values
    out: List[int] = []
    for v in seq:
        for part in str(v).replace(",", " ").split():
            out.append(int(part))
    return out


def _xywh(text):
    raw = text if isinstance(text, (list, tuple)) else str(text).replace(",", " ").split()
    parts = [float(x) for x in raw]
    if len(parts) != 4:
        raise TrainoxError("--xywh needs four numbers between 0 and 1: x_center y_center width height", code="bad_box")
    return parts


def _points(text: str):
    pts = []
    for pair in str(text).replace(";", " ").split():
        xy = pair.split(",")
        if len(xy) != 2:
            raise TrainoxError('--points is "x,y x,y x,y …" in 0–1 coordinates', code="bad_polygon")
        pts.append([float(xy[0]), float(xy[1])])
    return pts


def _dataset_of(tx, project: dict, wanted: str) -> dict:
    rows = tx.datasets(project["id"])
    for d in rows:
        if str(d.get("id")) == str(wanted) or str(d.get("name", "")).lower() == str(wanted).lower():
            return d
    raise TrainoxError(f"No dataset {wanted!r} in {project.get('name', '')}.", code=Code.NOT_FOUND,
                       hint="python trainox_cli.py datasets -p " + str(project.get("name", "")))


def _need_project(args) -> bool:
    if getattr(args, "project", ""):
        return True
    warn("-p/--project is needed (a project name or id).")
    return False


def cmd_datasets(args) -> int:
    """The datasets of a project; `datasets create` makes one; `datasets clear` empties one."""
    if not _need_project(args):
        return BAD_USAGE
    tx = client(args)
    project = tx.resolve_project(args.project)
    verb = getattr(args, "verb", "") or ""
    if verb == "create":
        out = tx.create_dataset(project["id"], args.name, split=args.split or "")
        if emit_json(args, out):
            return OK
        say(f"Dataset #{out.get('id')} {out.get('name')} ({out.get('split') or 'no split'}) in {project.get('name', '')}.")
        return OK
    if verb == "clear":
        d = _dataset_of(tx, project, args.dataset)
        if not args.yes and live_output():
            say(f"This removes every picture from dataset {d.get('name')} (#{d.get('id')}). Add -y to confirm.")
            return BAD_USAGE
        out = tx.clear_dataset(d["id"])
        if emit_json(args, out):
            return OK
        say(f"Dataset {d.get('name')} cleared.")
        return OK
    rows = tx.datasets(project["id"])
    if emit_json(args, rows):
        return OK
    if not rows:
        say(f"No datasets in {project.get('name', '')}.")
        return OK
    say(f"{'ID':<7}{'SPLIT':<8}{'IMAGES':<9}NAME")
    for d in rows:
        say(f"{d.get('id', ''):<7}{(d.get('split') or '-'):<8}{d.get('image_count', d.get('total_images', '')):<9}{d.get('name', '')}")
    return OK


def cmd_classes(args) -> int:
    """The classes of a project, with label counts; add / rename / delete."""
    tx = client(args)
    verb = getattr(args, "verb", "") or ""
    if verb in ("rename", "delete"):
        project = None
    else:
        if not _need_project(args):
            return BAD_USAGE
        project = tx.resolve_project(args.project)
    if verb == "add":
        out = tx.create_class(project["id"], args.name, color=args.color) if args.color else tx.create_class(project["id"], args.name)
        if emit_json(args, out):
            return OK
        say(f"Class #{out.get('id')} {out.get('name')} added.")
        return OK
    if verb == "rename":
        out = tx.rename_class(int(args.class_id), args.name, color=args.color or "")
        if emit_json(args, out):
            return OK
        say(f"Class #{args.class_id} is now {out.get('name', args.name)}.")
        return OK
    if verb == "delete":
        ids = _ids(args.class_ids)
        project_id = None
        if getattr(args, "project", ""):
            project_id = tx.resolve_project(args.project)["id"]
        if not args.yes:
            if interactive():
                if confirm(f"Delete {len(ids)} class(es) AND every label using them?", False) != YES:
                    say("Nothing deleted.")
                    return OK
            else:
                if local_refusal(
                    "confirmation_required",
                    f"Deleting {len(ids)} class(es) permanently deletes every label of those classes. Pass -y/--yes to confirm.",
                    "To rename a class without losing labels, use `classes rename <ID> <NEW_NAME>`.",
                    f"python trainox_cli.py classes delete {' '.join(str(i) for i in ids)} -y",
                ):
                    return BAD_USAGE
                say(f"This deletes {len(ids)} class(es) AND their labels. Add -y to confirm.")
                return BAD_USAGE
        if len(ids) > 1:
            api_out = tx.delete_classes(ids, project_id=project_id)
        else:
            tx.delete_class(ids[0], i_understand=True, project_id=project_id)
            api_out = {}
        payload = {
            "deleted": [int(i) for i in ids],
            "count": len(ids),
            **({"project_id": project_id} if project_id is not None else {}),
            **(api_out if isinstance(api_out, dict) else {}),
        }
        if emit_json(args, payload):
            return OK
        say(f"Deleted {len(ids)} class(es).")
        return OK
    rows = tx.classes(project["id"])
    counts = {}
    try:
        counts = tx.class_counts(project["id"]) or {}
    except TrainoxError:
        counts = {}
    if emit_json(args, [{**c, "labels": counts.get(str(c.get("id")), counts.get(c.get("id"), None))} for c in rows]):
        return OK
    if not rows:
        say(f"No classes in {project.get('name', '')}. Add one:  python trainox_cli.py classes add -p \"{project.get('name', '')}\" NAME")
        return OK
    say(f"{'ID':<7}{'LABELS':<9}{'COLOR':<10}NAME")
    for c in rows:
        n = counts.get(str(c.get("id")), counts.get(c.get("id"), ""))
        say(f"{c.get('id', ''):<7}{str(n):<9}{(c.get('color') or ''):<10}{c.get('name', '')}")
    return OK


def cmd_images(args) -> int:
    """List pictures; delete, move, or restore them. Uploading is `upload`."""
    tx = client(args)
    verb = getattr(args, "verb", "") or ""
    if verb == "delete":
        ids = _ids(args.image_ids)
        if not args.yes and live_output():
            say(f"This deletes {len(ids)} picture(s) and their labels. Add -y to confirm; add --confirm-heldout for val/test pictures.")
            return BAD_USAGE
        if len(ids) == 1:
            tx.delete_image(ids[0], confirm_heldout=bool(args.confirm_heldout))
            out = {"deleted": 1}
        else:
            out = tx.delete_images(ids)
        if emit_json(args, out):
            return OK
        say(f"Deleted {len(ids)} picture(s). The files follow through the deletion queue.")
        return OK
    if verb == "move":
        ids = _ids(args.image_ids)
        project = tx.resolve_project(args.project)
        d = _dataset_of(tx, project, args.to)
        out = tx.move_images(ids, d["id"], confirm=bool(args.confirm))
        if emit_json(args, out):
            return OK
        say(f"Moved {len(ids)} picture(s) to {d.get('name')}.")
        return OK
    if verb == "upload":
        project = tx.resolve_project(args.project)
        d = _dataset_of(tx, project, args.dataset)
        done = [tx.upload_image(d["id"], f) for f in args.files]
        if emit_json(args, done):
            return OK
        say(f"Uploaded {len(done)} picture(s) into {d.get('name')}. A whole folder: python trainox_cli.py upload FOLDER -p NAME")
        return OK
    if verb == "restore":
        ids = _ids(args.image_ids)
        out = tx.restore_images(ids) if len(ids) > 1 else tx.restore_image(ids[0])
        if emit_json(args, out):
            return OK
        say(f"Restored {len(ids)} picture(s) from the archive.")
        return OK
    if verb == "archived":
        project = tx.resolve_project(args.project)
        rows = tx.archived_images(project["id"])
        if emit_json(args, rows):
            return OK
        say(f"{len(rows)} archived picture(s) in {project.get('name', '')}.")
        for r in rows[:args.limit]:
            say(f"  {r.get('id', ''):<8}{(r.get('original_name') or r.get('filename') or '')[:60]}")
        return OK
    if verb in ("filter-show", "filter-create"):
        # V102 P1 — the saved list as a thing of its own: filter-show TOKEN · filter-create -p NAME (--ids | --status | --series)
        fverb = verb.split("-", 1)[1]
        if fverb == "show":
            out = tx.image_filter(args.token)
            if emit_json(args, out):
                return OK
            say(f"{out.get('label') or 'Saved list'} · {out.get('images', 0)} picture(s) · scope {out.get('scope')}"
                f" · expires {str(out.get('expires_at') or '')[:10]}" + (" · OUT OF DATE (re-check)" if out.get("stale") else ""))
            for row in out.get("by_dataset") or []:
                say(f"  {row.get('split', ''):<6}{row.get('name', ''):<24}{row.get('images', 0)} picture(s)  {row.get('app_link', '')}")
            return OK
        if fverb == "create":
            if not _need_project(args):
                return BAD_USAGE
            project = tx.resolve_project(args.project)
            dataset_id = _dataset_of(tx, project, args.dataset)["id"] if getattr(args, "dataset", "") else None
            if not (args.ids or args.status or args.series):
                say("Give --ids ID,ID …, --status needs_review or --series ID.")
                return BAD_USAGE
            out = tx.create_image_filter(project["id"], image_ids=_ids(args.ids.split(",")) if args.ids else None,
                                         status=args.status or None, series_id=int(args.series) if args.series else None,
                                         dataset_id=dataset_id, label=args.label or "")
            if emit_json(args, out):
                return OK
            say(f"Saved list {out.get('token')}: {out.get('images', 0)} picture(s). Open: {out.get('app_link', '')}")
            say(f"List them: python trainox_cli.py images -p \"{project.get('name', '')}\" --filter {out.get('token')}")
            return OK
        return BAD_USAGE
    if verb == "counts":
        if not _need_project(args):
            return BAD_USAGE
        project = tx.resolve_project(args.project)
        dataset_id = _dataset_of(tx, project, args.dataset)["id"] if args.dataset else None
        out = tx.image_counts(project["id"], dataset_id=dataset_id, filter=getattr(args, "filter", "") or None)
        if emit_json(args, out):
            return OK
        say(" · ".join(f"{k} {out.get(k, 0)}" for k in ("all", "boxes", "masks", "both", "neither", "empty")))
        return OK
    if not _need_project(args):
        return BAD_USAGE
    project = tx.resolve_project(args.project)
    dataset_id = _dataset_of(tx, project, args.dataset)["id"] if args.dataset else None
    page = tx.images(project["id"], page=1, page_size=max(1, min(int(args.limit or 50), 200)), dataset_id=dataset_id,
                     filter=getattr(args, "filter", "") or None, has=getattr(args, "has", "") or None)
    rows = page.get("results", []) if isinstance(page, dict) else list(page or [])
    if emit_json(args, page):
        return OK
    say(f"{'ID':<8}{'DATASET':<9}{'BOXES':<7}{'MASKS':<7}{'CLASSES':<9}NAME")
    for r in rows:
        ids = r.get("class_ids")
        classes = "" if ids is None else str(len(ids) + int(r.get("class_ids_more") or 0))   # V114: null = not computed
        say(f"{r.get('id', ''):<8}{str(r.get('dataset', '')):<9}{str(r.get('box_count', '')):<7}{str(r.get('mask_count', '')):<7}"
            f"{classes:<9}"
            f"{(r.get('original_name') or r.get('filename') or (r.get('image') or '').rsplit('/', 1)[-1])[:60]}")
    total = page.get("count") if isinstance(page, dict) else len(rows)
    if not rows:
        say("No pictures matched.")
    elif total and total > len(rows):
        say(f"{len(rows)} of {total} shown (-n to show more, up to 200; --json for a page with `next`).")
    return OK


def cmd_labels(args) -> int:
    """The labels of one picture; add a box or a polygon by coordinates; change a class; delete."""
    tx = client(args)
    verb = getattr(args, "verb", "") or ""
    if verb == "add-box":
        x, y, w, h = _xywh(args.xywh)
        out = tx.add_box(int(args.image_id), int(args.class_id), x, y, w, h)
        if emit_json(args, out):
            return OK
        say(f"Box #{(out or {}).get('id', '?')} added to picture {args.image_id}.")
        return OK
    if verb == "add-polygon":
        out = tx.add_polygon(int(args.image_id), int(args.class_id), _points(args.points))
        if emit_json(args, out):
            return OK
        say(f"Polygon added to picture {args.image_id}.")
        return OK
    if verb == "update":
        fields = {}
        if args.class_id:
            fields["label"] = int(args.class_id)
        if args.xywh:
            x, y, w, h = _xywh(args.xywh)
            fields.update({"x_center": x, "y_center": y, "width": w, "height": h})
        if not fields:
            warn("Give --class and/or --xywh.")
            return BAD_USAGE
        out = tx.update_label(int(args.label_id), **fields)
        if emit_json(args, out):
            return OK
        say(f"Label #{args.label_id} updated.")
        return OK
    if verb == "delete":
        ids = _ids(args.label_ids)
        for i in ids:
            tx.delete_label(i)
        if emit_json(args, {"deleted": ids}):
            return OK
        say(f"Deleted {len(ids)} label(s).")
        return OK
    if verb == "set-class":
        kwargs = {"to_class": int(args.to)}
        if args.from_class:
            kwargs["from_class"] = int(args.from_class)
        if args.dataset:
            project = tx.resolve_project(args.project)
            kwargs["dataset_id"] = _dataset_of(tx, project, args.dataset)["id"]
        if args.images:
            kwargs["image_ids"] = _ids(args.images)
        if args.ids:
            kwargs["label_ids"] = _ids(args.ids)
        out = tx.relabel(**kwargs)
        if emit_json(args, out):
            return OK
        say(f"Relabelled: {out.get('updated', out.get('count', '?'))} label(s) → class {args.to}.")
        return OK
    rows = tx.labels(int(args.image_id))
    if emit_json(args, rows):
        return OK
    say(f"{'ID':<8}{'CLASS':<7}{'X':<7}{'Y':<7}{'W':<7}{'H':<7}KIND")
    for r in rows:
        kind = "polygon" if (r.get("extra") or {}).get("polygons") else "box"
        say(f"{r.get('id', ''):<8}{str(r.get('label', '')):<7}{r.get('x_center', 0):<7.3f}{r.get('y_center', 0):<7.3f}"
            f"{r.get('width', 0):<7.3f}{r.get('height', 0):<7.3f}{kind}")
    if not rows:
        say("No labels on this picture.")
    return OK


def cmd_studio(args) -> int:
    """`label open ID` / `seg open ID` — the exact studio page for one picture (the one thing that needs a browser)."""
    tx = client(args)
    app = getattr(args, "app_url", "") or os.environ.get("TRAINOX_APP_URL", "")
    url = tx.studio_url(int(args.image_id), args.studio, app_base=app)
    if emit_json(args, {"image_id": int(args.image_id), "studio": args.studio, "url": url}):
        return OK
    say(url)
    if getattr(args, "open", False):
        import webbrowser

        webbrowser.open(url)
    return OK


def _parse_cli_seg_points(raw_list) -> Optional[list]:
    """Parse repeatable `--point X,Y[:pos|neg]` flags into normalized `{x, y, positive}` dicts."""
    import math

    out = []
    for raw in raw_list or []:
        s = str(raw or "").strip()
        if not s:
            continue
        positive = True
        if ":" in s:
            coord_part, sign_part = s.rsplit(":", 1)
            tag = sign_part.strip().lower()
            if tag in ("pos", "positive", "1", "true", "+"):
                positive = True
            elif tag in ("neg", "negative", "0", "false", "-"):
                positive = False
            else:
                return None
        else:
            coord_part = s
        parts = [p.strip() for p in coord_part.split(",")]
        if len(parts) != 2:
            return None
        try:
            x, y = float(parts[0]), float(parts[1])
        except ValueError:
            return None
        if math.isnan(x) or math.isinf(x) or math.isnan(y) or math.isinf(y) or not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            return None
        out.append({"x": x, "y": y, "positive": positive})
    return out


def _parse_cli_seg_box(raw: str) -> Optional[dict]:
    """Parse `--box X1,Y1,X2,Y2` into `{x1, y1, x2, y2}` in [0.0, 1.0]."""
    import math

    s = str(raw or "").strip()
    if not s:
        return None
    parts = [p.strip() for p in s.split(",")]
    if len(parts) != 4:
        return False  # sentinel for malformed
    try:
        x1, y1, x2, y2 = (float(p) for p in parts)
    except ValueError:
        return False
    if any(math.isnan(v) or math.isinf(v) or not (0.0 <= v <= 1.0) for v in (x1, y1, x2, y2)):
        return False
    if x2 <= x1 or y2 <= y1:
        return False
    return {"x1": x1, "y1": y1, "x2": x2, "y2": y2}


def _print_seg_request(res: dict) -> None:
    st = res.get("status", "?")
    say(f"Smart Select request #{res.get('id', '?')}  [{st}]  image #{res.get('image_id') or res.get('image')}")
    row("draft", "yes (no labels written)" if res.get("draft") else ("committed" if res.get("committed") else "discarded"))
    polys = res.get("polygons") or []
    row("polygons", len(polys))
    if res.get("score") is not None:
        row("score", f"{float(res['score']):.3f}")
    cleanup = res.get("cleanup") or {}
    if cleanup.get("remove_not_taken"):
        warn(f"Warning: {cleanup.get('warning') or 'a negative click is still inside the mask.'}")
    if res.get("committed_label_ids"):
        row("labels", ", ".join(str(x) for x in res["committed_label_ids"]))


def cmd_seg_preview(args) -> int:
    """`seg preview` — create a SAM 2.1 Smart Select draft preview (Scope.RUN; never writes Label rows)."""
    pts = _parse_cli_seg_points(getattr(args, "point", None) or [])
    if pts is None:
        if local_refusal("bad_coordinates", "Each --point must be X,Y or X,Y:pos|neg with coordinates in [0.0, 1.0].",
                         "Example: --point 0.42,0.43 --point 0.10,0.78:neg"):
            return BAD_USAGE
        warn("Invalid --point syntax. Use X,Y or X,Y:pos|neg with coordinates in [0.0, 1.0].")
        return BAD_USAGE
    box = _parse_cli_seg_box(getattr(args, "box", "") or "")
    if box is False:
        if local_refusal("bad_box", "--box must be X1,Y1,X2,Y2 with 0 <= X1 < X2 <= 1 and 0 <= Y1 < Y2 <= 1.",
                         "Example: --box 0.1,0.2,0.7,0.8"):
            return BAD_USAGE
        warn("Invalid --box syntax. Use X1,Y1,X2,Y2 with 0 <= X1 < X2 <= 1 and 0 <= Y1 < Y2 <= 1.")
        return BAD_USAGE
    if not pts and box is None:
        if local_refusal("bad_prompt", "Provide at least one --point X,Y or --box X1,Y1,X2,Y2.",
                         "Example: python trainox_cli.py seg preview 501 --point 0.42,0.43"):
            return BAD_USAGE
        warn("Provide at least one --point X,Y or --box X1,Y1,X2,Y2.")
        return BAD_USAGE

    tx = client(args)
    project_id = None
    if getattr(args, "project", ""):
        project_id = int(tx.resolve_project(args.project)["id"])
    dataset_id = None
    raw_ds = str(getattr(args, "dataset", "") or "").strip()
    if raw_ds:
        if raw_ds.isdigit():
            dataset_id = int(raw_ds)
        elif project_id is not None:
            dataset_id = int(tx.resolve_dataset(project_id, raw_ds)["id"])
        else:
            if local_refusal("bad_usage", "Pass -p PROJECT when naming a dataset by name (or pass a numeric dataset id).",
                             "Add -p PROJECT or use the numeric dataset id."):
                return BAD_USAGE
            warn("Pass -p PROJECT when naming a dataset by name.")
            return BAD_USAGE

    should_wait = not bool(getattr(args, "no_wait", False))
    res = tx.seg_preview(
        int(args.image_id),
        points=pts if pts else None,
        box=box,
        project_id=project_id,
        dataset_id=dataset_id,
        model_key=str(getattr(args, "model", "") or "sam2.1_hiera_small"),
        wait=should_wait,
        timeout=float(getattr(args, "timeout", 45.0) or 45.0),
        idempotency_key=_idem(args),
    )
    if emit_json(args, res):
        return OK
    _print_seg_request(res)
    return OK


def _resolve_optional_seg_scope(tx: Trainox, args):
    """Resolve optional -p/--project, -d/--dataset, and --image-id scope constraints on seg verbs."""
    project_id = None
    project_obj = None
    if getattr(args, "project", ""):
        project_obj = tx.resolve_project(args.project)
        project_id = int(project_obj["id"])
    dataset_id = None
    raw_ds = str(getattr(args, "dataset", "") or "").strip()
    if raw_ds:
        if raw_ds.isdigit():
            dataset_id = int(raw_ds)
        elif project_obj is not None:
            dataset_id = int(_dataset_of(tx, project_obj, raw_ds)["id"])
        else:
            raise TrainoxError(
                "Pass -p/--project when specifying --dataset by name (or pass a numeric dataset id).",
                code="bad_usage",
                hint="Pass -p <project> --dataset <name> or --dataset <id>.",
            )
    image_id = getattr(args, "image_id", None)
    if image_id is not None:
        image_id = int(image_id)
    return project_id, dataset_id, image_id


def cmd_seg_status(args) -> int:
    """`seg status` — inspect or wait for a Smart Select request (Scope.READ)."""
    tx = client(args)
    project_id, dataset_id, image_id = _resolve_optional_seg_scope(tx, args)
    res = tx.seg_status(
        int(args.request_id),
        project_id=project_id,
        dataset_id=dataset_id,
        image_id=image_id,
        wait=bool(getattr(args, "wait", False)),
        timeout=float(getattr(args, "timeout", 45.0) or 45.0),
    )
    if emit_json(args, res):
        return OK
    _print_seg_request(res)
    return OK


def cmd_seg_refine(args) -> int:
    """`seg refine` — refine an existing Smart Select draft with new points or box (Scope.RUN)."""
    pts = _parse_cli_seg_points(getattr(args, "point", None) or [])
    if pts is None:
        if local_refusal("bad_coordinates", "Each --point must be X,Y or X,Y:pos|neg with coordinates in [0.0, 1.0].",
                         "Example: --point 0.10,0.78:neg"):
            return BAD_USAGE
        warn("Invalid --point syntax. Use X,Y or X,Y:pos|neg with coordinates in [0.0, 1.0].")
        return BAD_USAGE
    box = _parse_cli_seg_box(getattr(args, "box", "") or "")
    if box is False:
        if local_refusal("bad_box", "--box must be X1,Y1,X2,Y2 with 0 <= X1 < X2 <= 1 and 0 <= Y1 < Y2 <= 1.",
                         "Example: --box 0.1,0.2,0.7,0.8"):
            return BAD_USAGE
        warn("Invalid --box syntax. Use X1,Y1,X2,Y2 with 0 <= X1 < X2 <= 1 and 0 <= Y1 < Y2 <= 1.")
        return BAD_USAGE
    if not pts and box is None:
        if local_refusal("bad_prompt", "Refinement needs at least one --point or --box.",
                         "Example: python trainox_cli.py seg refine 77 --point 0.10,0.78:neg"):
            return BAD_USAGE
        warn("Refinement needs at least one --point or --box.")
        return BAD_USAGE

    tx = client(args)
    project_id, dataset_id, image_id = _resolve_optional_seg_scope(tx, args)
    should_wait = not bool(getattr(args, "no_wait", False))
    res = tx.seg_refine(
        int(args.request_id),
        points=pts if pts else None,
        box=box,
        replace_points=bool(getattr(args, "replace_points", False)),
        project_id=project_id,
        dataset_id=dataset_id,
        image_id=image_id,
        wait=should_wait,
        timeout=float(getattr(args, "timeout", 45.0) or 45.0),
        idempotency_key=_idem(args),
    )
    if emit_json(args, res):
        return OK
    _print_seg_request(res)
    return OK


def cmd_seg_assign(args) -> int:
    """`seg assign` — commit a succeeded Smart Select draft to ground-truth Label rows (Scope.WRITE)."""
    tx = client(args)
    project_id, dataset_id, image_id = _resolve_optional_seg_scope(tx, args)
    raw_cls = str(getattr(args, "cls", "") or "").strip()
    if not raw_cls:
        if local_refusal("missing_class", "--class is required (class id or class name).",
                         "Pass --class <id-or-name> (with --create-class to create a new class)."):
            return BAD_USAGE
        warn("--class is required.")
        return BAD_USAGE
    class_id = int(raw_cls) if raw_cls.isdigit() else None
    class_name = "" if class_id is not None else raw_cls
    res = tx.seg_assign(
        int(args.request_id),
        class_id=class_id,
        class_name=class_name,
        project_id=project_id,
        dataset_id=dataset_id,
        image_id=image_id,
        create_class=bool(getattr(args, "create_class", False)),
        expected_labels_version=getattr(args, "labels_version", None),
        idempotency_key=_idem(args),
    )
    if emit_json(args, res):
        return OK
    say(f"Committed Smart Select #{res.get('request_id')} -> {res.get('masks_created', 0)} label(s) "
        f"as '{res.get('class_name')}' (#{res.get('class_id')}) on image #{res.get('image_id')}.")
    row("label_ids", ", ".join(str(x) for x in (res.get("label_ids") or [])))
    row("labels_version", res.get("labels_version"))
    row("label_status", res.get("label_status"))
    return OK


def cmd_seg_discard(args) -> int:
    """`seg discard` — cancel an active Smart Select request or discard an uncommitted draft (Scope.WRITE)."""
    tx = client(args)
    project_id, dataset_id, image_id = _resolve_optional_seg_scope(tx, args)
    res = tx.seg_discard(
        int(args.request_id),
        project_id=project_id,
        dataset_id=dataset_id,
        image_id=image_id,
    )
    if emit_json(args, res):
        return OK
    say(f"Discarded Smart Select draft #{res.get('id', args.request_id)} (status={res.get('status')}).")
    return OK


def cmd_review(args) -> int:
    """The review queue of auto-label / auto-segment: counts, approve or reject whole pictures, edit a suggestion."""
    tx = client(args)
    kind = getattr(args, "kind", "label") or "label"
    verb = getattr(args, "verb", "") or ""
    if verb == "approve":
        ids = _ids(args.image_ids)
        results = [tx.approve_image(i, kind=kind, mode=args.mode) for i in ids]
        if emit_json(args, results):
            return OK
        say(f"Approved the suggestions of {len(ids)} picture(s).")
        return OK
    if verb == "reject":
        ids = _ids(args.image_ids)
        out = tx.reject_images(ids, kind=kind) if len(ids) > 1 else tx.reject_image(ids[0], kind=kind)
        if emit_json(args, out):
            return OK
        say(f"Rejected the suggestions of {len(ids)} picture(s).")
        return OK
    if verb == "edit":
        fields = {}
        if args.class_id:
            fields["label"] = int(args.class_id)
        if args.xywh:
            x, y, w, h = _xywh(args.xywh)
            fields.update({"x_center": x, "y_center": y, "width": w, "height": h})
        if not fields:
            warn("Give --class and/or --xywh.")
            return BAD_USAGE
        out = tx.update_suggestion(int(args.suggestion_id), kind=kind, **fields)
        if emit_json(args, out):
            return OK
        say(f"Suggestion #{args.suggestion_id} updated.")
        return OK
    if not _need_project(args):
        return BAD_USAGE
    project = tx.resolve_project(args.project)
    counts = tx.queue_counts(project["id"])
    if emit_json(args, counts):
        return OK
    for k, v in (counts or {}).items():
        row(str(k), v)
    say("  approve a picture:  python trainox_cli.py review approve -p NAME IMAGE_ID")
    return OK


def cmd_archive(args) -> int:
    """Bring archived projects or pictures back."""
    tx = client(args)
    verb = getattr(args, "verb", "") or ""
    ids = _ids(args.ids)
    if verb == "restore-projects":
        out = tx.restore_projects(ids)
    elif verb == "restore-images":
        out = tx.restore_images(ids)
    else:
        warn("Say what to do: archive restore-projects IDS  ·  archive restore-images IDS")
        return BAD_USAGE
    if emit_json(args, out):
        return OK
    say(f"Restored {len(ids)} item(s).")
    return OK


def cmd_project_show(args) -> int:
    """One project's row: counts, model, modality."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    full = tx.project(project["id"])
    if emit_json(args, full):
        return OK
    for k in ("id", "name", "task_type", "modality", "total_images", "labeled_images", "total_labels", "total_classes", "model_version"):
        row(k, full.get(k, ""))
    return OK


def cmd_project_scope(args) -> int:
    """How many pictures a run would touch for a scope / split choice, before starting it."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    splits = [x for x in str(args.splits or "").replace(",", " ").split()] or None
    out = tx.scope_preview(project["id"], kind=args.kind, scope=args.scope, splits=splits)
    if emit_json(args, out):
        return OK
    for k, v in (out or {}).items():
        row(str(k), v)
    return OK


def cmd_health(args) -> int:
    """V101 F1 — the dataset health report: show the cached one, or compute it again. Exit 0 = no HIGH finding,
    2 = at least one HIGH finding (the run is never blocked by it)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    dataset_id = None
    if getattr(args, "dataset", ""):
        want = str(args.dataset).strip()
        rows = tx.datasets(project["id"])
        hit = [d for d in rows if str(d.get("id")) == want or str(d.get("name", "")).lower() == want.lower()]
        if not hit:
            if local_refusal("dataset_not_found", f"No dataset {want!r} in this project.",
                             "List them with: datasets -p NAME", "datasets -p NAME"):
                return FAILED
            warn(f"No dataset {want!r} in this project. List them with: datasets -p {project['name']}")
            return FAILED
        dataset_id = hit[0]["id"]
    if args.verb == "refresh":
        out = tx.dataset_health_refresh(project["id"], dataset_id, wait=not getattr(args, "no_wait", False))
    else:
        out = tx.dataset_health(project["id"], dataset_id)
    high = int(((out or {}).get("summary") or {}).get("findings", {}).get("high", 0) or 0)
    if emit_json(args, out):
        return HEALTH_HIGH if high else OK
    state = out.get("state")
    if state == "none":
        say("No health report yet. Run: health refresh -p " + str(project["name"]))
        return OK
    if state in ("queued", "running"):
        say(f"The check is {state} ({out.get('progress', 0)} %). Run `health show` again in a moment.")
    if out.get("stale"):
        say("This report is STALE: the pictures or labels changed after it was computed. Run `health refresh`.")
    summ = out.get("summary") or {}
    say(f"Computed {out.get('computed_at') or '—'} · {summ.get('images', 0)} pictures · {summ.get('labels', 0)} labels · "
        f"{summ.get('classes', 0)} classes")
    for f in out.get("findings") or []:
        say(f"[{f['severity'].upper():6}] {f['id']} ({f['count']}) — {f['explanation']}")
        if f.get("images_path"):
            say(f"         show: {f['images_path']}")
    for n in out.get("not_checked") or []:
        say(f"[not checked] {n['check']}: {n['why']}")
    if out.get("research_use_only"):
        say(out["research_use_only"])
    return HEALTH_HIGH if high else OK


def _split_table(plan: dict) -> None:
    c = plan.get("counts") or {}
    say(f"  train {c.get('train', 0)} · valid {c.get('val', 0)} · test {c.get('test', 0)}   "
        f"({plan.get('pictures', 0)} labeled pictures; {plan.get('unlabeled_left_alone', 0)} unlabeled left alone; "
        f"{plan.get('groups_kept_together', 0)} groups kept together; {plan.get('moves', 0)} pictures change split)")
    for row in plan.get("class_table") or []:
        say(f"    {str(row.get('name'))[:28]:28}  train {row.get('train', 0):>5}  valid {row.get('val', 0):>5}  test {row.get('test', 0):>5}")
    for w in plan.get("warnings") or []:
        say(f"  ! {w.get('message')}")
    if plan.get("test_split_warning"):
        say(f"  ! {plan['test_split_warning']}")


def cmd_split(args) -> int:
    """V101 F2 — preview | apply | undo an automatic, seeded, leakage-safe train / valid / test split."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    pid = project["id"]
    if args.verb == "undo":
        out = tx.split_undo(pid, getattr(args, "split_run", None))
        if emit_json(args, out):
            return OK
        say(f"Moved back {out.get('moved_back', 0)} pictures; {out.get('left_alone', 0)} were moved again since and left alone.")
        return OK
    seed = args.seed if args.seed is not None else None
    plan = tx.split_preview(pid, args.ratio, seed, args.include_negatives, args.keep_test)
    if args.verb == "preview":
        if emit_json(args, plan):
            return OK
        say(f"Split preview for {project['name']} (seed {plan.get('seed')}, ratio {args.ratio}) — nothing changed:")
        _split_table(plan)
        return OK
    # apply: show the plan, ask, then apply exactly its token
    if not JSON_MODE:
        say(f"Split plan for {project['name']} (seed {plan.get('seed')}, ratio {args.ratio}):")
        _split_table(plan)
    if not args.yes:
        if not interactive():
            if local_refusal("confirmation_required", "Applying a split moves pictures between splits; pass -y to confirm.",
                             "Run `split preview` first, then `split apply ... -y`.", "split apply -p NAME -y"):
                return FAILED
            warn("Applying a split moves pictures between splits; pass -y to confirm.")
            return BAD_USAGE
        if input("Apply this split? [y/N] ").strip().lower() not in ("y", "yes"):
            say("Nothing changed.")
            return OK
    out = tx.split_apply(pid, plan["token"], args.ratio, plan.get("seed"), args.include_negatives, args.keep_test,
                         args.confirm_replace_test)
    if emit_json(args, out):
        return OK
    run = out.get("run") or {}
    fp = (out.get("test_fingerprint") or {}).get("fingerprint")
    say(f"Applied: {run.get('moved', 0)} pictures moved. Test fingerprint: {fp or '— (no test split)'}")
    say(f"Undo until {run.get('undo_until', '')[:10]}: split undo -p {project['name']}")
    return OK


def cmd_version(args) -> int:
    """V101 F3 — dataset versions: list | create | show | export."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    pid = project["id"]
    if args.verb in ("", "list"):
        rows = tx.versions(pid)
        if emit_json(args, rows):
            return OK
        if not rows:
            say("No dataset version yet. Create one: version create -p " + str(project["name"]))
            return OK
        for v in rows:
            s = v.get("splits") or {}
            tags = []
            if v.get("legacy_exploratory") or (isinstance(v.get("schema_version"), int) and v["schema_version"] < 2):
                tags.append("[legacy v1]")
            elif v.get("schema_version"):
                tags.append(f"[v{v['schema_version']}]")
            if int(v.get("confirmed_empty_count") or 0) > 0:
                tags.append(f"({v['confirmed_empty_count']} empty)")
            tag_str = (" " + " ".join(tags)) if tags else ""
            say(f"v{v['number']:<4} #{v['id']:<6} {v.get('created_at', '')[:10]}  {v['images']:>6} pictures  "
                f"{len(v.get('classes') or []):>3} classes  train {s.get('train', 0)} / valid {s.get('val', 0)} / "
                f"test {s.get('test', 0)}  {v.get('name', '')}{tag_str}")
        return OK
    if args.verb == "create":
        v = tx.create_version(pid, args.name or "", args.note or "", idempotency_key=_idem(args),
                              include_rejected=bool(getattr(args, "include_rejected", False)))
        if emit_json(args, v):
            return OK
        if v.get("deduplicated"):
            say(v.get("dedup_text") or f"Nothing changed since v{v['number']}.")
        else:
            say(f"Created v{v['number']} (#{v['id']}): {v.get('describe', '')}")
        return OK
    v = tx.resolve_version(pid, args.version_ref)
    if args.verb == "show":
        full = tx.version(pid, v["id"])
        if emit_json(args, full):
            return OK
        say(f"v{full['number']} (#{full['id']}) {full.get('name', '')} — {full.get('describe', '')}")
        sv = full.get("schema_version", 1)
        leg = " (legacy_exploratory)" if full.get("legacy_exploratory") else ""
        ce = int(full.get("confirmed_empty_count") or 0)
        say(f"  schema v{sv}{leg}  confirmed_empty {ce}")
        say(f"  label hash {full.get('label_hash')}  test fingerprint {full.get('test_fingerprint') or '—'}")
        if full.get("missing_text"):
            say("  ! " + full["missing_text"])
        for row in full.get("class_table") or []:
            say(f"    {str(row['name'])[:28]:28} train {row.get('train', 0):>5}  valid {row.get('val', 0):>5}  test {row.get('test', 0):>5}")
        c = full.get("compare_with_previous")
        if c:
            say(f"  vs v{c['from']['number']}: +{c['images_added']} / -{c['images_removed']} pictures; "
                f"classes +{c['classes_added'] or 0} -{c['classes_removed'] or 0}")
        return OK
    # export
    job = tx.export_dataset(pid, fmt=args.format, include_images=not args.no_images, dataset_version_id=v["id"], idempotency_key=_idem(args))
    if emit_json(args, job):
        return OK
    if args.no_wait:
        say(f"Queued as job #{job.id}. Fetch it: export -p \"{project['name']}\" --job {job.id} -o .")
        return OK
    code = watch(tx, job.id, "Export")
    if code != OK:
        return code
    return _fetch_export(tx, job.id, args.out)


def _models_compare(tx, args) -> int:
    """V101 F5 — compare 2–5 models (ids or names of the project's models)."""
    if not args.project:
        if local_refusal("project_required", "models compare needs -p/--project.", "models compare 12 13 -p NAME"):
            return FAILED
        warn("models compare needs -p/--project: models compare 12 13 -p NAME")
        return BAD_USAGE
    project = tx.resolve_project(args.project)
    ids = [int(tx.resolve_model(project["id"], ref)["id"]) for ref in (args.refs or [])]
    if getattr(args, "csv", False):
        sys.stdout.write(tx.compare_models_csv(project["id"], ids))
        return OK
    doc = tx.compare_models(project["id"], ids)
    if emit_json(args, doc):
        return OK
    for m in doc.get("models") or []:
        t, v = m.get("test") or {}, m.get("val") or {}
        task = m.get("task") or doc.get("task") or "detect"
        tp = (m.get("threshold_provenance") or {}).get("source") or "—"
        credits_s = m.get("credits_spent") if m.get("credits_spent") is not None else "—"
        if task == "classification":
            say(f"#{m['id']:<6} {str(m.get('name'))[:34]:34}  test acc {t.get('accuracy', '—')!s:>6}  "
                f"macro F1 {t.get('macro_f1', '—')!s:>6}  val acc {v.get('accuracy', '—')!s:>6}  "
                f"thr {tp}  credits {credits_s}")
        elif task == "segmentation-medical":
            say(f"#{m['id']:<6} {str(m.get('name'))[:34]:34}  test Dice {t.get('mean_dice', '—')!s:>6}  "
                f"IoU {t.get('mean_iou', '—')!s:>6}  val Dice {v.get('mean_dice', '—')!s:>6}  "
                f"thr {tp}  credits {credits_s}")
        else:
            say(f"#{m['id']:<6} {str(m.get('name'))[:34]:34}  test mAP50-95 {t.get('mAP50_95', '—')!s:>6}  "
                f"val mAP50 {v.get('mAP50', '—')!s:>6}  credits {credits_s}")
        if m.get("held_out_text"):
            say("        " + m["held_out_text"])
        if (m.get("provenance") or {}).get("training_end"):
            say("        " + m["provenance"]["training_end"])
    if doc.get("banner"):
        say("! " + doc["banner"])
    best = doc.get("best")
    say(f"Best for you: #{best['id']} {best['name']} — {best['why']}." if best else "No model is ranked.")
    say(doc.get("rule", ""))
    return OK


def cmd_augment(args) -> int:
    """V101 F4 — `augment preview`: example pictures of a preset, saved as PNG files (nothing stored on the server)."""
    import base64

    tx = client(args)
    project = tx.resolve_project(args.project)
    ids = [int(x) for x in str(args.images).replace(",", " ").split() if x.strip()]
    if not ids:
        if local_refusal("preview_images_required", "--images needs one to six picture ids.", "e.g. --images 501,502"):
            return FAILED
        warn("--images needs one to six picture ids, e.g. --images 501,502")
        return BAD_USAGE
    custom = None
    if args.augment_custom:
        try:
            custom = json.loads(args.augment_custom)
        except ValueError:
            warn("--augment-custom must be a JSON object")
            return BAD_USAGE
    flips_ok = bool(getattr(args, "allow_flips", False) or getattr(args, "allow_anatomical_flips", False))
    out = tx.augmentation_preview(project["id"], ids, args.augment, custom, flips_ok, args.seed,
                                  allow_anatomical_flips=flips_ok)
    saved = []
    os.makedirs(args.out, exist_ok=True)
    for ex in out.get("examples") or []:
        if ex.get("data_url", "").startswith("data:image/png;base64,"):
            path = os.path.join(args.out, f"augment-{args.augment}-{ex['image_id']}.png")
            with open(path, "wb") as fh:
                fh.write(base64.b64decode(ex["data_url"].split(",", 1)[1]))
            saved.append(path)
    if emit_json(args, {**{k: v for k, v in out.items() if k != "examples"},
                        "saved": saved, "skipped": [e for e in out.get("examples") or [] if e.get("skipped")]}):
        return OK
    for path in saved:
        say(f"saved {path}")
    for e in out.get("examples") or []:
        if e.get("skipped"):
            say(f"picture {e['image_id']}: {e['skipped']}")
    say(out.get("note", ""))
    return OK


def _print_active(doc: dict) -> None:
    say(f"check #{doc.get('id')} ({doc.get('kind')}) · {doc.get('status')}"
        + (" · STALE: labels changed since" if doc.get("stale") else ""))
    for i, it in enumerate(doc.get("items") or [], 1):
        lab = f" label {it['label_id']}" if it.get("label_id") else ""
        say(f"{i:>4}. picture {it['image_id']:<8} {it.get('kind', '')}{lab} {it.get('reason', '')}".rstrip())
    if doc.get("images_path"):
        say(f"gallery: {doc['images_path']}")
    if doc.get("error"):
        say("! " + doc["error"])
    say(doc.get("honest", ""))
    if doc.get("research_use_only"):
        say(doc["research_use_only"])


def cmd_account(args) -> int:
    """V101 F7 — `account show|update|avatar|export`: the profile, its picture and "download my data". The sign-in
    address change and the deletion request are browser-only (an API key may not move or end the account)."""
    tx = client(args)
    verb = args.verb or "show"
    if verb == "update":
        fields = {k: v for k, v in (("display_name", args.name), ("company", args.company), ("role", args.role),
                                    ("use_case", args.use_case), ("timezone", args.timezone)) if v is not None}
        if not fields:
            if local_refusal("nothing_to_change", "Give at least one field to change.",
                             "account update --name NAME | --company C | --role R | --use-case U | --timezone TZ",
                             "account update --name NAME"):
                return FAILED
            warn("Give at least one field: --name, --company, --role, --use-case, --timezone")
            return FAILED
        out = tx.account_update(**fields)
        if emit_json(args, out):
            return OK
        say("Changed: " + (", ".join(out.get("changed") or []) or "nothing (the values were already set)"))
        return OK
    if verb == "avatar":
        if not args.remove and not args.file:
            if local_refusal("no_file", "Give a picture file, or --remove.", "account avatar ./me.png",
                             "account avatar FILE"):
                return FAILED
            warn("Give a picture file, or --remove. Example: account avatar ./me.png")
            return FAILED
        out = tx.account_avatar_remove() if args.remove else tx.account_avatar(args.file)
        if emit_json(args, out):
            return OK
        say("Picture removed." if args.remove else "Picture uploaded (stored as a clean 256 px PNG).")
        return OK
    if verb == "export":
        out = tx.account_export(wait=not args.no_wait)
        if args.out and out.get("status") == "succeeded":
            tx.account_export_download(out, args.out)
            out = dict(out, saved_to=args.out)
        if emit_json(args, out):
            return OK if out.get("status") != "failed" else FAILED
        say(f"Export {out.get('id')}: {out.get('status')} — {out.get('message')}")
        if out.get("saved_to"):
            say(f"Saved to {out['saved_to']} ({out.get('size_bytes', 0)} bytes; metadata only).")
        elif out.get("download_url"):
            say(f"Download link (valid {out.get('download_url_ttl_seconds')} s): {out['download_url']}")
        return OK if out.get("status") != "failed" else FAILED
    out = tx.account()
    if emit_json(args, out):
        return OK
    say(f"{out.get('display_name') or '—'} <{out.get('email')}> · signs in with {out.get('provider')}")
    for k in ("company", "role", "use_case", "timezone"):
        say(f"  {k:9} {out.get(k) or '—'}")
    say(f"  picture   {out.get('avatar_source')}")
    return OK


def cmd_notifications(args) -> int:
    """V101 F8 — `notifications list|read|prefs`: the bell from a terminal, and the per-event e-mail switches."""
    tx = client(args)
    verb = args.verb or "list"
    if verb == "read":
        if not args.all and not args.ids:
            if local_refusal("nothing_to_mark", "Give notification ids, or --all.", "notifications read 12 13 | --all",
                             "notifications read --all"):
                return FAILED
            warn("Give notification ids, or --all.")
            return FAILED
        out = tx.notifications_read(args.ids, all=args.all)
        if emit_json(args, out):
            return OK
        say(f"Marked {out.get('marked', 0)} read · {out.get('unread', 0)} unread left.")
        return OK
    if verb == "prefs":
        changes = {e: True for e in (args.on or [])}
        changes.update({e: False for e in (args.off or [])})
        out = tx.notification_prefs_set(**changes) if changes else tx.notification_prefs()
        if emit_json(args, out):
            return OK
        for e in out.get("events") or []:
            lock = "" if e.get("can_turn_off") else "  (always — it warns before something is deleted)"
            say(f"  {'on ' if e.get('email') else 'off'}  {e['event']:18} {e['label']}{lock}")
        if not out.get("email_enabled_on_server"):
            say("Note: this server sends no e-mail at all right now; the bell still lists everything.")
        return OK
    out = tx.notifications(unread=args.unread, limit=args.limit)
    if emit_json(args, out):
        return OK
    say(f"{out.get('unread', 0)} unread")
    for n in out.get("results") or []:
        say(f"{'*' if not n.get('read') else ' '} #{n['id']:<6} {n['created_at'][:16].replace('T', ' ')}  {n['title']}")
        if n.get("detail"):
            say(f"           {n['detail']}")
    return OK


def cmd_review_status(args) -> int:
    """V101 F11 — `review list` (the label-status queue) and `review mark IDS --as STATUS` (needs_review / approved /
    rejected / labeled). `review approve|reject` keep their v82 meaning: model suggestions."""
    tx = client(args)
    if args.verb == "history":
        out = tx.label_status_history(args.image_id)
        if emit_json(args, out):
            return OK
        say(f"picture {out.get('image_id')} · now {out.get('status')}" + (f" — {out['comment']}" if out.get("comment") else ""))
        for h in out.get("history") or []:
            who = "the system" if h.get("by_system") else f"user {h.get('by')}"
            say(f"  {h['at'][:16].replace('T', ' ')}  {h['from']} → {h['to']}  by {who}" + (f" — {h['comment']}" if h.get("comment") else ""))
        return OK
    project = tx.resolve_project(args.project)
    if args.verb == "mark":
        if not args.series and not args.image_ids:
            if local_refusal("nothing_to_mark", "Give picture ids, or --series.", "review mark 501 502 --as approved",
                             "review mark IDS --as approved"):
                return FAILED
            warn("Give picture ids, or --series.")
            return FAILED
        ids = []
        for part in args.image_ids:
            ids += [int(x) for x in str(part).replace(",", " ").split() if x.strip()]
        if len(ids) == 1 and not args.series:
            out = tx.set_image_status(ids[0], args.as_status, comment=args.comment)   # PATCH /images/<id>/status/
        else:
            out = tx.set_label_status(project["id"], ids, args.as_status, comment=args.comment,
                                      series_id=args.series or None)
        if emit_json(args, out):
            return OK
        say(f"{out.get('changed', 0)} picture(s) now {args.as_status} · {out.get('unchanged', 0)} unchanged"
            + (f" · {out['not_in_project']} not in this project (untouched)" if out.get("not_in_project") else ""))
        say((out.get("progress") or {}).get("text", ""))
        return OK
    out = tx.label_review_queue(project["id"], status=args.status, limit=args.limit)
    if emit_json(args, out):
        return OK
    say(f"{(out.get('progress') or {}).get('text', '')} · showing {args.status}")
    for it in out.get("items") or []:
        say(f"  picture {it['image_id']:<8} {it['status']:<12} {it['labels']} label(s)"
            + (f" — {it['comment']}" if it.get("comment") else ""))
    if out.get("next_after"):
        say(f"  more: review list -p {project['name']} --status {args.status} (after {out['next_after']})")
    return OK


def cmd_members(args) -> int:
    """V101 F12 — `members list|invite|role|remove|leave|transfer|sharing|audit -p NAME`: people in one project."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    pid = project["id"]
    if args.verb == "invite":
        out = tx.invite_member(pid, args.email, args.role or "", can_spend=bool(args.spend),
                               monthly_cap=args.monthly_cap or 0, confirm_admin=bool(args.confirm_admin))
        if emit_json(args, out):
            return OK
        say(f"Invited {out.get('email')} as {out.get('role')} — the link works once, for that address, until "
            f"{str(out.get('expires_at') or '')[:10]}.")
        if out.get("accept_url"):
            say(f"  link: {out['accept_url']}   (or: invites accept TOKEN, signed in as that address)")
        return OK
    if args.verb == "role":
        out = tx.set_member_role(pid, args.user_id, args.role, confirm_admin=bool(args.confirm_admin))
    elif args.verb == "spending":
        if args.on is None and args.monthly_cap is None:
            warn("Say what to change: --on / --off and / or --monthly-cap N (0 = no limit).")
            return FAILED
        out = tx.set_member_spending(pid, args.user_id, can_spend=args.on, monthly_cap=args.monthly_cap)
        if emit_json(args, out):
            return OK
        say(f"user {out.get('user_id')}: may spend your credits: {'yes' if out.get('can_spend') else 'no'} · "
            f"monthly limit: {out.get('monthly_cap') or 'none'} · used this month: {out.get('spent_this_month', 0)}")
        return OK
    elif args.verb == "remove":
        out = tx.remove_member(pid, args.user_id)
    elif args.verb == "leave":
        out = tx.leave_project(pid)
    elif args.verb == "transfer":
        if not args.yes:
            msg = "Handing over a project cannot be undone by you: add --yes."
            if local_refusal("confirmation_required", msg, "The admin becomes owner when they accept; you become admin.",
                             f"members transfer -p {project['name']} --to USER_ID --yes"):
                return FAILED
            warn(msg)
            return FAILED
        out = tx.transfer_project(pid, args.to)
        if emit_json(args, out):
            return OK
        say("Ownership offered. It moves when that admin accepts: invites accept TOKEN (they sign in themselves).")
        say(f"  link for them: {out.get('accept_url') or out.get('accept_path')}")
        return OK
    elif args.verb == "sharing":
        changes = {k: (v == "on") for k, v in (("viewer_can_export", args.viewer_can_export),) if v is not None}
        out = tx.set_project_sharing(pid, **changes) if changes else tx.project_sharing(pid)
        if emit_json(args, out):
            return OK
        say(f"people who may start paid runs (billed to {out.get('billed_to', 'the project owner')}): "
            f"{out.get('members_who_can_spend', 0)} — set per person: members spending USER_ID --on")
        say(f"viewers can export: {'on' if out.get('viewer_can_export') else 'off'}")
        return OK
    elif args.verb == "audit":
        return _print_audit(args, tx.project_audit(pid))
    else:
        out = tx.members(pid)
        if emit_json(args, out):
            return OK
        say(f"{project['name']} · your role: {out.get('your_role')}")
        for m in out.get("members") or []:
            say(f"  {m['user_id']:<7} {m['role']:<7} {m.get('name') or '':<24} {m.get('email') or ''}"
                + ("  (you)" if m.get("you") else ""))
        for i in out.get("invites") or []:
            say(f"  invite {i['id']:<5} {i['role']:<7} {i['email']}  until {i['expires_at'][:10]}"
                + ("  (expired)" if i.get("expired") else ""))
        return OK
    if emit_json(args, out):
        return OK
    say({"role": f"user {args.user_id if args.verb == 'role' else ''} is now {out.get('role')}",
         "remove": f"user {args.user_id} removed — it takes effect on their next request",
         "leave": f"You left {project['name']}."}[args.verb])
    return OK


def _print_audit(args, out) -> int:
    if emit_json(args, out):
        return OK
    rows = out.get("events") or []
    if not rows:
        say("Nothing in the activity log" + (" for these filters." if out.get("scope") else "."))
        return OK
    if out.get("scope") == "mine":
        say("(your own activity — the owner and admins see everyone's)")
    for e in rows:
        actor = e.get("actor") or {}
        cred = f"  {e['credits']} credits" if e.get("credits") else ""
        via = f"  via {e['via']}" if e.get("via") and e.get("via") != "ui" else ""
        say(f"  {e['id']:<7} {e['at'][:16].replace('T', ' ')}  {e.get('text') or e.get('action')}"
            f"{'  [' + actor.get('role') + ']' if actor.get('role') else ''}{cred}{via}")
    if out.get("next"):
        say(f"  older: add --before {str(out['next']).split('=')[-1]}")
    return OK


def cmd_audit(args) -> int:
    """V101.1 G4 — `audit list|trace -p NAME`: the project's activity log (who did what, newest first)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    if args.verb == "trace":
        out = tx.audit_trace(project["id"], args.event_id)
        if emit_json(args, out):
            return OK
        ev = out.get("event") or {}
        say(f"{ev.get('text')}  — how {(ev.get('actor') or {}).get('name')} got their role:")
        chain = out.get("chain") or []
        if not chain:
            say("  no recorded grant (given before V101.1, or by the owner directly)")
        for g in chain:
            say(f"  ← {g['at'][:10]}  {g.get('text')}")
        return OK
    return _print_audit(args, tx.project_audit(project["id"], actor=args.actor, group=args.group, since=args.since,
                                               until=args.until, before=args.before, limit=args.limit))


def cmd_allowance(args) -> int:
    """V101.2 H1 — `allowance show -p NAME`: what the owner allows you in this project, used and remaining this month."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.allowance(pid)
    if emit_json(args, out):
        return OK
    say(out.get("message", ""))
    if out.get("role") != "owner":
        cap = out.get("cap_credits_per_period")
        say(f"  spending: {'on' if out.get('can_spend') else 'off'} · monthly limit: {cap if cap else 'none'} · "
            f"used this month: {out.get('used_in_period', 0)} · remaining: {out.get('remaining') if cap else '—'} · "
            f"resets on {out.get('resets_on', '')}")
        if out.get("pending_request"):
            pr = out["pending_request"]
            say(f"  a request is waiting for the owner's answer (#{pr.get('id')}, {pr.get('kind')}).")
        else:
            say("  ask for more:  python trainox_cli.py spending request -p NAME [--cap N] [--message TEXT]")
    return OK


def cmd_spending(args) -> int:
    """V101.2 H1 — `spending request|requests|approve|decline|withdraw -p NAME`: a member asks, the owner answers."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    if args.verb == "request":
        out = tx.request_spending(pid, kind="cap" if args.cap else "access", requested_cap=args.cap or 0,
                                  message=args.message or "")
        if emit_json(args, out):
            return OK
        say(f"Request #{out.get('id')} sent ({out.get('kind')}" + (f", {out.get('requested_cap')} credits a month" if out.get("requested_cap") else "")
            + "). The owner is told; `allowance show` says when it is answered.")
        return OK
    if args.verb == "requests":
        rows = tx.spending_requests(pid)
        if emit_json(args, rows):
            return OK
        if not rows:
            say("No spending requests.")
        for r in rows:
            asks = f"a monthly limit of {r.get('requested_cap')} credits" if r.get("kind") == "cap" else "spending access"
            say(f"#{r.get('id')}  {r.get('status'):<9} {r.get('name')} asks for {asks}"
                + (f" — “{r.get('message')}”" if r.get("message") else "")
                + (f" · decided: {r.get('decided_cap')} / month" if r.get("status") == "approved" else ""))
        return OK
    if args.verb == "approve":
        out = tx.approve_spending_request(pid, args.request_id, monthly_cap=args.cap, note=args.note or "")
    elif args.verb == "decline":
        out = tx.decline_spending_request(pid, args.request_id, note=args.note or "")
    else:
        out = tx.withdraw_spending_request(pid, args.request_id)
    if emit_json(args, out):
        return OK
    say(f"Request #{out.get('id')} {out.get('status')}" + (f" · monthly limit {out.get('decided_cap') or 'none'}" if out.get("status") == "approved" else "") + ".")
    return OK


def cmd_roles(args) -> int:
    """V101.1 G2 — `roles`: what owner / admin / editor / viewer may do, in plain words, and who grants them."""
    out = client(args).roles()
    if emit_json(args, out):
        return OK
    for r in out.get("roles") or []:
        say(f"{r['role']}: {r['summary']}")
        for c in r.get("can") or []:
            say(f"   can {c['text']}")
        say(f"   spending: {r.get('spending')} · granted by {r.get('granted_by')}")
    for rule in out.get("rules") or []:
        say(f"- {rule}")
    return OK


def cmd_invites(args) -> int:
    """V101 F12 — `invites list|show|accept|revoke`: invitations to you, and revoking one you sent."""
    tx = client(args)
    if args.verb == "revoke":
        project = tx.resolve_project(args.project)
        out = tx.revoke_invite(project["id"], args.invite_id)
        if emit_json(args, out):
            return OK
        say(f"Invitation {args.invite_id} revoked; its link no longer works.")
        return OK
    if args.verb == "decline":
        out = tx.decline_invite(args.token.rsplit("/", 1)[-1])
        if emit_json(args, out):
            return OK
        say(f"Declined the invitation to {out.get('project')}; its link no longer works.")
        return OK
    if args.verb in ("show", "accept"):
        token = args.token.rsplit("/", 1)[-1]   # the whole link works too
        out = tx.invite_info(token) if args.verb == "show" else tx.accept_invite(token, accept_terms=args.accept_terms)
        if emit_json(args, out):
            return OK
        if args.verb == "show":
            say(f"{(out.get('project') or {}).get('name')} · as {out.get('role')} · from {out.get('invited_by') or '?'}"
                f" · until {str(out.get('expires_at') or '')[:10]}")
            rt = out.get("role_text") or {}
            if rt.get("summary"):
                say(f"  {rt['summary']}")
            if out.get("role") in ("admin", "editor"):
                say("  spending the owner's credits: " + ("on" if out.get("can_spend") else "off"))
            if out.get("terms"):
                say(f"  {out['terms']}  (accept with --accept-terms)")
        else:
            say(f"You are now {out.get('role')} of project {out.get('project_id')}.")
        return OK
    out = tx.my_invites()
    if emit_json(args, out):
        return OK
    rows = out.get("invites") or []
    if not rows:
        say("No open invitations to your address.")
    for i in rows:
        say(f"  invite {i['id']:<5} {i.get('project') or i.get('project_id')} · as {i.get('role')} · until "
            f"{str(i.get('expires_at'))[:10]}" + ("  (medical: add --accept-terms)" if i.get("medical") else ""))
    if rows:
        say("  accept one: invites accept INVITE_ID")
    return OK


def cmd_onboarding(args) -> int:
    """V101 F9 / V132 — `onboarding show [--project P] [--task T] [--hide | --show]`: project- and
    task-scoped getting-started / guided continuation state."""
    tx = client(args)
    if args.hide or args.show:
        out = tx.onboarding_set_dismissed(bool(args.hide))
    else:
        pid = None
        if getattr(args, "project", None):
            pid = tx.resolve_project(args.project)["id"]
        out = tx.onboarding(project_id=pid, task=getattr(args, "task", None))
    if emit_json(args, out):
        return OK
    proj = out.get("project") if isinstance(out.get("project"), dict) else None
    header = f"Getting started · {out.get('done', 0)} of {out.get('total', 0)} done"
    if proj:
        header += f" · project={proj.get('name')} ({out.get('task') or proj.get('task_type')})"
    if out.get("dismissed"):
        header += " · hidden in the app"
    say(header)
    if out.get("ruo_notice"):
        say(f"  [RUO] {out['ruo_notice']}")
    for st in out.get("steps") or []:
        mark = "x" if st.get("done") else (">" if st.get("id") == out.get("current") else " ")
        detail = ""
        if not st.get("done"):
            g = st.get("guidance") if isinstance(st.get("guidance"), dict) else None
            detail = f" — {(g or {}).get('message') or st.get('why', '')}"
        say(f"  [{mark}] {st['title']}{detail}")
    blocker = out.get("blocker") if isinstance(out.get("blocker"), dict) else None
    if blocker and not out.get("complete"):
        say(f"  next action: {blocker.get('next_action') or blocker.get('deep_link')}")
    say(out.get("next_step", ""))
    return OK


def cmd_sample(args) -> int:
    """V101 F9 / V101.2 H2 — `sample create [--kind K] [--wait]`: a labeled, split sample project drawn from a fixed
    seed, made by a background job with steps. Without --wait the job id is printed; with --wait every step is printed
    as it runs ("[4/8] Drawing pictures 12 of 36") and the project at the end.

    V102.14.21 — three kinds, each READY for a different task: shapes (boxes / outlines), classes (one label per
    picture), slices (medical volumes, 10 series split 6/2/2). `--medical` still means `--kind slices`."""
    tx = client(args)
    if not args.wait:
        out = tx.sample_create(medical=args.medical, kind=args.kind, wait=False, idempotency_key=_idem(args))
        if emit_json(args, out):
            return OK
        jid = out.get("job_id") or out.get("id")
        if out.get("already_running"):
            say(f"That sample is already being created as job #{jid}.")
        else:
            say(f"Sample project queued as job #{jid} (\"{out.get('title', '')}\").")
        say(f"  follow it:  python trainox_cli.py wait {jid}      (or: sample create --wait)")
        say(f"  its steps:  python trainox_cli.py status --job {jid}")
        return OK
    seen = {"key": None}

    def show(job) -> None:
        cur = job.current_step or {}
        key = (cur.get("index"), cur.get("detail"))
        if key == seen["key"] or not cur:
            return
        seen["key"] = key
        say(f"  [{cur.get('index')}/{cur.get('total')}] {cur.get('detail') or cur.get('label') or job.message}")

    try:
        out = tx.sample_create(medical=args.medical, kind=args.kind, wait=True,
                               on_step=show if not args.json else None, idempotency_key=_idem(args))
    except TrainoxError as exc:
        return show_error(exc)
    if emit_json(args, out):
        return OK
    res = out.get("result") if isinstance(out.get("result"), dict) else {}
    pid = out.get("project_id") or res.get("project_id")
    ready = ", ".join(res.get("ready_for") or []) or "training"
    say(f"Done. Project #{pid} \"{res.get('name', '')}\" with {res.get('pictures')} synthetic pictures "
        f"(job #{out.get('job_id') or out.get('id')}). Ready for: {ready}.")
    say(res.get("next_step", "") or out.get("next_step", ""))
    say(f"What training it would cost (free): estimate -p {pid}")
    return OK


def cmd_catalog(args) -> int:
    """V101 F9 — `catalog`: public datasets you can try, and which importer takes each."""
    tx = client(args)
    out = tx.dataset_catalog()
    if emit_json(args, out):
        return OK
    for d in out.get("datasets") or []:
        say(f"{d['name']} — {d['task']} · {d['size']}")
        say(f"    license: {d['license']}")
        say(f"    source:  {d['source_url']}")
        say(f"    import:  {d['importer_label']}")
    say(out.get("future", ""))
    return OK


def cmd_active(args) -> int:
    """V101 F6 — `active next|mistakes|show`: which pictures to label next / where labels are probably wrong."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    pid = project["id"]
    if args.verb == "dismiss":
        out = tx.active_dismiss(pid, args.run_id, args.image, args.kind, args.label)
        if emit_json(args, out):
            return OK
        say(f"Kept your label: picture {args.image} ({args.kind}) is hidden from check {args.run_id}. "
            "Nothing about the labels changed.")
        return OK
    if args.verb == "show":
        doc = tx.active_wait(pid, args.run_id) if args.wait else tx.active_run(pid, args.run_id)
        if emit_json(args, doc):
            return OK
        _print_active(doc)
        return OK
    model = tx.resolve_model(pid, args.model)
    splits = [x for x in str(args.splits or "").replace(",", " ").split() if x] or None
    est = tx.active_estimate(pid, model["id"], args.verb, splits)
    if not JSON_MODE:
        e = est.get("estimate") or {}
        say(f"{'Label next' if args.verb == 'next' else 'Label mistakes'} with {model.get('display_name') or model['id']}: "
            f"{est.get('pictures')} pictures · about {e.get('credits')} credits ({e.get('hold_credits')} held, the "
            "unused part returns)")
    if not args.yes:
        if not interactive():
            if local_refusal("confirmation_required", "This check spends credits like a prediction; pass -y to confirm.",
                             "Run it with -y.", "active next -p NAME --model M -y"):
                return FAILED
            warn("This check spends credits like a prediction; pass -y to confirm.")
            return BAD_USAGE
        if input("Start it? [y/N] ").strip().lower() not in ("y", "yes"):
            say("Nothing started.")
            return OK
    doc = tx.active_start(pid, model["id"], args.verb, args.limit, splits, idempotency_key=_idem(args))
    if args.wait and doc.get("status") in ("queued", "running"):
        doc = tx.active_wait(pid, doc["id"])
    if emit_json(args, doc):
        return OK if doc.get("status") != "failed" else JOB_FAILED
    if doc.get("deduplicated"):
        say("The same check on the same data already exists — showing it (nothing spent).")
    _print_active(doc)
    if doc.get("status") in ("queued", "running"):
        say(f"follow it:  python trainox_cli.py active show {doc['id']} -p \"{project['name']}\" --wait")
    return OK if doc.get("status") != "failed" else JOB_FAILED


def add_common(parser) -> None:
    parser.add_argument("--key", default="", metavar="TX_KEY",
                        help="use this API key instead of the saved one")
    parser.add_argument("--base-url", default="", metavar="URL",
                        help=f"API address (default {BASE_URL})")
    # SUPPRESS, not False: --debug also exists on the top-level parser, and a
    # subparser default would overwrite `trainox_cli.py --debug projects` back
    # to off. With SUPPRESS the attribute is only set when it is actually
    # typed, so it works in either position.
    parser.add_argument("--debug", action="store_true",
                        default=argparse.SUPPRESS,
                        help="show what the server actually sent")
    # V100 T9 — the same answer as the table, as JSON on stdout (for scripts and agents)
    parser.add_argument("--json", action="store_true", default=False,
                        help="print the result as JSON instead of a table")


def add_spend(parser) -> None:
    parser.add_argument("-y", "--yes", action="store_true",
                        help="do not ask before spending credits")
    parser.add_argument("--no-wait", action="store_true",
                        help="start the job and exit instead of watching it")
    add_idem(parser)


def add_idem(parser) -> None:
    """V102 P3.3 — a creating / spending command takes --idempotency-key: a retry with the same key gets the first
    answer back (Idempotent-Replay) instead of a second job or a second charge."""
    parser.add_argument("--idempotency-key", default="", metavar="KEY",
                        help="send this Idempotency-Key; repeat the SAME command with the same key to get the first answer back")



# ---------------------------------------------------------------------------
# V100 T9 — every command says in --help which API-key scope it needs and shows one example.
# (scope: read = look, write = change your data, run = spend credits; "browser" = not for keys)
# ---------------------------------------------------------------------------
COMMAND_META = {
    "login": ("—", "python trainox_cli.py login tx_live_…"),
    "logout": ("—", "python trainox_cli.py logout"),
    "whoami": ("read", "python trainox_cli.py whoami --json"),
    "wait": ("read", "python trainox_cli.py wait 812"),
    "doctor": ("read", "python trainox_cli.py doctor --json"),
    "projects": ("read", "python trainox_cli.py projects"),
    "project create": ("write", 'python trainox_cli.py project create "Chest X-ray study"'),
    "project archive": ("write", "python trainox_cli.py project archive -p helmets -y"),
    "project restore": ("write", "python trainox_cli.py project restore -p helmets"),
    "project archived": ("read", "python trainox_cli.py project archived"),
    "project modality": ("write", "python trainox_cli.py project modality -p helmets radiology"),
    "project delete": ("browser", "(not available to API keys)"),
    "project show": ("read", "python trainox_cli.py project show -p helmets --json"),
    "project scope": ("read", "python trainox_cli.py project scope -p helmets --kind auto_label --splits train"),
    "datasets": ("read", "python trainox_cli.py datasets -p helmets"),
    "datasets create": ("write", "python trainox_cli.py datasets create -p helmets batch-2 --split train"),
    "datasets clear": ("write", "python trainox_cli.py datasets clear -p helmets batch-2 -y"),
    "classes": ("read", "python trainox_cli.py classes -p helmets"),
    "classes add": ("write", "python trainox_cli.py classes add -p helmets helmet"),
    "classes rename": ("write", "python trainox_cli.py classes rename 12 hard-hat"),
    "classes delete": ("write", "python trainox_cli.py classes delete 12 -y"),
    "images": ("read", "python trainox_cli.py images -p helmets -d batch-2 -n 20 --has masks"),
    "images counts": ("read", "python trainox_cli.py images counts -p helmets -d batch-2"),
    "images filter-show": ("read", "python trainox_cli.py images filter-show TOKEN"),
    "images filter-create": ("read", "python trainox_cli.py images filter-create -p helmets --status needs_review"),
    "images delete": ("write", "python trainox_cli.py images delete 501 502 -y"),
    "images upload": ("write", "python trainox_cli.py images upload a.jpg b.jpg -p helmets -d batch-2"),
    "images move": ("write", "python trainox_cli.py images move 501 502 -p helmets --to batch-3"),
    "images restore": ("write", "python trainox_cli.py images restore 501"),
    "images archived": ("read", "python trainox_cli.py images archived -p helmets"),
    "labels list": ("read", "python trainox_cli.py labels list 501"),
    "labels add-box": ("write", "python trainox_cli.py labels add-box 501 --class 12 --xywh 0.5 0.5 0.2 0.3"),
    "labels add-polygon": ("write", 'python trainox_cli.py labels add-polygon 501 --class 12 --points "0.1,0.1 0.5,0.1 0.5,0.6"'),
    "labels update": ("write", "python trainox_cli.py labels update 9001 --class 13"),
    "labels set-class": ("write", "python trainox_cli.py labels set-class --to 13 --from 12 -p helmets -d batch-2"),
    "labels delete": ("write", "python trainox_cli.py labels delete 9001 9002"),
    "label open": ("read", "python trainox_cli.py label open 501 --open"),
    "seg open": ("read", "python trainox_cli.py seg open 501"),
    "seg preview": ("run", "python trainox_cli.py seg preview 501 --point 0.42,0.43"),
    "seg status": ("read", "python trainox_cli.py seg status 77"),
    "seg refine": ("run", "python trainox_cli.py seg refine 77 --point 0.10,0.78:neg"),
    "seg assign": ("write", "python trainox_cli.py seg assign 77 --class 12"),
    "seg discard": ("write", "python trainox_cli.py seg discard 77"),
    "upload": ("write", "python trainox_cli.py upload ./my-dataset -p helmets"),
    "import status": ("read", "python trainox_cli.py import status medical-12 --watch"),
    "import discard": ("write", "python trainox_cli.py import discard 712"),
    "medical terms": ("write", "python trainox_cli.py medical terms accept -p study -y"),
    "medical import": ("write", "python trainox_cli.py medical import dicom ./scans.zip -p study --wait"),
    "medical imports": ("read", "python trainox_cli.py medical imports list -p study"),
    "series list": ("read", "python trainox_cli.py series list -p study"),
    "series show": ("read", "python trainox_cli.py series show 7 -p study"),
    "series rename": ("write", "python trainox_cli.py series rename 7 -p study --label \"Chest CT\""),
    "series delete": ("write", "python trainox_cli.py series delete 7 -p study -y"),
    "estimate": ("read", "python trainox_cli.py estimate -p helmets --epochs 50"),
    "train": ("run", "python trainox_cli.py train -p helmets --epochs 50 -y"),
    "autolabel": ("run", "python trainox_cli.py autolabel -p helmets --prompt \"the cat on the car\" --plan-only"),
    "autoseg": ("run", "python trainox_cli.py autoseg -p helmets --prompt \"polyp\" -y"),
    "review": ("read", "python trainox_cli.py review -p helmets"),
    "review approve": ("write", "python trainox_cli.py review approve 501 502 -p helmets"),
    "review reject": ("write", "python trainox_cli.py review reject 503 -p helmets"),
    "review edit": ("write", "python trainox_cli.py review edit 77 --class 12"),
    "approve": ("write", "python trainox_cli.py approve -p helmets --above 0.8 -y"),
    "models": ("read", "python trainox_cli.py models -p helmets"),
    # V102 P9 — V101 F5 / F13 became real verbs when `models` became a group; their scopes were always read
    "models compare": ("read", "python trainox_cli.py models compare 66 67 -p helmets"),
    "models zoo": ("read", "python trainox_cli.py models zoo"),
    "download": ("read", "python trainox_cli.py download -p helmets -o ."),
    "predict": ("run", "python trainox_cli.py predict -p helmets --folder ./photos -y"),
    "detect": ("run", "python trainox_cli.py detect -p helmets -i ./one.jpg"),
    "runs": ("read", "python trainox_cli.py runs -p helmets"),
    "results": ("read", "python trainox_cli.py results 702 -o ./out"),
    "eval": ("read", "python trainox_cli.py eval report -p helmets -m latest"),
    "export": ("run", "python trainox_cli.py export -p helmets --format yolo -o ./export"),
    "backup": ("read", "python trainox_cli.py backup -p helmets -o ./backup"),
    "archive restore-projects": ("write", "python trainox_cli.py archive restore-projects 5 6"),
    "archive restore-images": ("write", "python trainox_cli.py archive restore-images 501 502"),
    "usage": ("read", "python trainox_cli.py usage --days 30"),
    "status": ("read", "python trainox_cli.py status --json"),
    "cancel": ("write", "python trainox_cli.py cancel 702 -y"),
    # V101
    "health show": ("read", "python trainox_cli.py health show -p helmets --json"),
    "health refresh": ("read", "python trainox_cli.py health refresh -p helmets -d batch-2"),
    "split preview": ("read", "python trainox_cli.py split preview -p helmets --ratio 70/20/10 --seed 7"),
    "split apply": ("write", "python trainox_cli.py split apply -p helmets --ratio 70/20/10 --keep-test -y"),
    "split undo": ("write", "python trainox_cli.py split undo -p helmets"),
    "version list": ("read", "python trainox_cli.py version list -p helmets"),
    "version create": ("write", 'python trainox_cli.py version create -p helmets --name "after review"'),
    "version show": ("read", "python trainox_cli.py version show -p helmets v3 --json"),
    "version export": ("run", "python trainox_cli.py version export -p helmets v3 --format coco -o ./out"),
    "active next": ("run", "python trainox_cli.py active next -p helmets -m latest --limit 50 -y --wait"),
    "active mistakes": ("run", "python trainox_cli.py active mistakes -p helmets -m latest --splits val,test -y"),
    "active show": ("read", "python trainox_cli.py active show 12 -p helmets --json"),
    "active dismiss": ("write", "python trainox_cli.py active dismiss 12 -p helmets --image 501 --kind class_mismatch --label 77"),
    "augment preview": ("read", "python trainox_cli.py augment preview -p helmets --images 501,502 --augment light -o ./preview"),
    "onboarding show": ("read", "python trainox_cli.py onboarding show --project helmets --task detect"),
    "sample create": ("write", "python trainox_cli.py sample create --wait --kind classes"),
    "catalog": ("read", "python trainox_cli.py catalog --json"),
    "review list": ("read", "python trainox_cli.py review list -p helmets --status needs_review"),
    "review history": ("read", "python trainox_cli.py review history 501 -p helmets"),
    "review mark": ("write", "python trainox_cli.py review mark 501 502 -p helmets --as approved"),
    "notifications list": ("read", "python trainox_cli.py notifications list --unread"),
    "notifications read": ("write", "python trainox_cli.py notifications read --all"),
    "notifications prefs": ("read", "python trainox_cli.py notifications prefs --on predict_finished --off export_ready"),
    "members": ("read", "python trainox_cli.py members list -p helmets"),
    "members list": ("read", "python trainox_cli.py members list -p helmets --json"),
    "members invite": ("write", "python trainox_cli.py members invite ada@example.com --role editor -p helmets"),
    "members role": ("browser", "(not available to API keys — change member roles in the web app)"),
    "members remove": ("write", "python trainox_cli.py members remove 42 -p helmets"),
    "members leave": ("write", "python trainox_cli.py members leave -p helmets"),
    "members transfer": ("browser", "(not available to API keys — transfer project ownership in the web app)"),
    "members sharing": ("read", "python trainox_cli.py members sharing -p helmets --viewer-can-export on"),
    "members audit": ("read", "python trainox_cli.py members audit -p helmets"),
    "members spending": ("browser", "(not available to API keys — manage member spending in the web app)"),
    "audit": ("read", "python trainox_cli.py audit list -p helmets"),
    "audit list": ("read", "python trainox_cli.py audit list -p helmets --group data --json"),
    "audit trace": ("browser", "(not available to API keys — trace audit grant chains in the web app)"),
    "roles": ("read", "python trainox_cli.py roles --json"),
    "allowance show": ("read", "python trainox_cli.py allowance show -p helmets"),
    "spending request": ("write", "python trainox_cli.py spending request -p helmets --cap 500 --message \"for the cat model\""),
    "spending requests": ("read", "python trainox_cli.py spending requests -p helmets"),
    "spending approve": ("browser", "(not available to API keys — approve spending requests in the web app)"),
    "spending decline": ("write", "python trainox_cli.py spending decline 7 -p helmets --note \"not this month\""),
    "spending withdraw": ("write", "python trainox_cli.py spending withdraw 7 -p helmets"),
    "invites decline": ("browser", "(not available to API keys — decline invitations in the web app)"),
    "invites": ("read", "python trainox_cli.py invites"),
    "invites list": ("read", "python trainox_cli.py invites list"),
    "invites show": ("read", "python trainox_cli.py invites show 12"),
    "invites accept": ("write", "python trainox_cli.py invites accept 12"),
    "invites revoke": ("write", "python trainox_cli.py invites revoke 12 -p helmets"),
    "account show": ("read", "python trainox_cli.py account show --json"),
    "account update": ("write", "python trainox_cli.py account update --name \"Ada Lovelace\" --timezone Europe/Berlin"),
    "account avatar": ("write", "python trainox_cli.py account avatar ./me.png"),
    "account export": ("write", "python trainox_cli.py account export -o ./my-trainox-data.json"),
}


def _walk_subparsers(parser, prefix=""):
    for action in [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]:
        for name, sp in action.choices.items():
            full = (prefix + " " + name).strip()
            nested = [a for a in sp._actions if isinstance(a, argparse._SubParsersAction)]
            yield full, sp, bool(nested)
            if nested:
                yield from _walk_subparsers(sp, full)


def _apply_command_meta(parser) -> None:
    """Append `scope:` and `example:` to every leaf command's --help, from COMMAND_META."""
    for full, sp, has_children in _walk_subparsers(parser):
        meta = COMMAND_META.get(full)
        if meta is None:
            # a group with verbs (project, datasets, …) explains itself; a leaf must be in the table
            continue
        scope, example = meta
        base = sp.description or (sp.format_usage() if False else "") or ""
        extra = f"scope: {scope} API key\nexample: {example}"
        sp.description = (base.rstrip() + "\n\n" + extra) if base else extra
        sp.formatter_class = argparse.RawDescriptionHelpFormatter


# =============================================================================
#  V102 P3 — every key-reachable route has a CLI verb (R-PARITY). One small
#  function per command, so the parity index can read which library method it
#  calls; `_register_v102_verbs` hangs them under the existing nouns.
# =============================================================================
def _kv(values) -> dict:
    """`--set key=value …` → {key: value}; a JSON value is parsed, anything else stays a string."""
    out: dict = {}
    for item in values or []:
        if "=" not in item:
            raise SystemExit(f"--set wants key=value, got {item!r}")
        k, v = item.split("=", 1)
        try:
            out[k.strip()] = json.loads(v)
        except ValueError:
            out[k.strip()] = v
    return out


def _done(args, out, line: str = "") -> int:
    if emit_json(args, out):
        return OK
    if line:
        say(line)
    elif isinstance(out, dict):
        for k, v in list(out.items())[:20]:
            row(k, v if not isinstance(v, (dict, list)) else json.dumps(v)[:120])
    return OK


def cmd_review_show(args) -> int:
    """One auto-label / auto-segment suggestion."""
    return _done(args, client(args).suggestion(int(args.suggestion_id), kind=args.kind))


def cmd_review_delete(args) -> int:
    """Delete one suggestion (not a label)."""
    client(args).delete_suggestion(int(args.suggestion_id), kind=args.kind)
    return _done(args, {"deleted": int(args.suggestion_id)}, f"Suggestion {args.suggestion_id} deleted.")


def cmd_review_replace(args) -> int:
    """Replace a whole suggestion (PUT): --set label=12 --set x_center=0.5 …"""
    return _done(args, client(args).replace_suggestion(int(args.suggestion_id), _kv(args.set), kind=args.kind))


def cmd_review_pending_images(args) -> int:
    """Pictures with pending suggestions."""
    tx = client(args)
    out = tx.pending_images(tx.resolve_project(args.project)["id"], kind=args.kind, page_size=args.limit)
    return _done(args, out, f"{out.get('count', len(out.get('results', [])))} picture(s) with pending {args.kind} suggestions.")


def cmd_review_summary(args) -> int:
    """Pending suggestions per dataset and class."""
    tx = client(args)
    return _done(args, tx.pending_summary(tx.resolve_project(args.project)["id"], kind=args.kind))


def cmd_review_approve_all(args) -> int:
    """Approve every pending suggestion of the project (--kind label | segment; held-out splits stay protected)."""
    tx = client(args)
    if not args.yes and live_output():
        say("This approves every pending suggestion. Add -y to confirm.")
        return BAD_USAGE
    return _done(args, tx.approve_all_suggestions(
        tx.resolve_project(args.project)["id"],
        kind=getattr(args, "kind", "label") or "label",
    ))


def cmd_review_approve_bulk(args) -> int:
    """Approve the listed pending auto-segment suggestion IDs (`--kind segment`)."""
    tx = client(args)
    return _done(args, tx.approve_bulk_suggestions(
        tx.resolve_project(args.project)["id"],
        _ids(args.suggestion_ids),
        kind=getattr(args, "kind", "segment") or "segment",
    ))


def cmd_review_reject_all(args) -> int:
    """Reject every suggestion of the project (--kind label | segment)."""
    tx = client(args)
    if not args.yes and live_output():
        say("This rejects every suggestion. Add -y to confirm.")
        return BAD_USAGE
    return _done(args, tx.reject_all_suggestions(tx.resolve_project(args.project)["id"], kind=args.kind))


def cmd_review_reject_pending(args) -> int:
    """Auto-segment: reject every PENDING suggestion (approved ones stay)."""
    tx = client(args)
    if not args.yes and live_output():
        say("This rejects every pending auto-segment suggestion. Add -y to confirm.")
        return BAD_USAGE
    return _done(args, tx.reject_all_pending_suggestions(tx.resolve_project(args.project)["id"]))


def cmd_datasets_delete(args) -> int:
    """Delete an EMPTY dataset."""
    if not args.yes and live_output():
        say("Add -y to confirm; a dataset with pictures is refused (dataset_not_empty).")
        return BAD_USAGE
    client(args).delete_dataset(int(args.dataset_id))
    return _done(args, {"deleted": int(args.dataset_id)}, f"Dataset {args.dataset_id} deleted.")


def cmd_datasets_update(args) -> int:
    """Rename / change a dataset: --set name=… [--replace for the PUT form]."""
    return _done(args, client(args).update_dataset(int(args.dataset_id), _kv(args.set), replace=args.replace))


def cmd_datasets_download(args) -> int:
    """The dataset's pictures as one zip (SPENDS: a `run` key)."""
    out = client(args).download_dataset_images(int(args.dataset_id), os.path.expanduser(args.out))
    return _done(args, {"file": out}, f"Saved {out}.")


def cmd_images_update(args) -> int:
    """Change a picture's row: --set key=value [--replace]."""
    return _done(args, client(args).update_image(int(args.image_id), _kv(args.set), replace=args.replace))


def cmd_images_locate(args) -> int:
    """Which page of the (filtered) list a picture sits on."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    extra = {}
    if args.dataset:
        extra["dataset"] = _dataset_of(tx, project, args.dataset)["id"]
    if getattr(args, "filter", ""):
        extra["filter"] = args.filter
    return _done(args, tx.locate_image(project["id"], int(args.image_id), **extra))


def cmd_images_status(args) -> int:
    """Set one picture's label status (PUT form; `review mark` is the PATCH form)."""
    return _done(args, client(args).replace_image_status(int(args.image_id), args.status, comment=args.comment or ""))


def cmd_labels_show(args) -> int:
    return _done(args, client(args).label(int(args.label_id)))


def cmd_labels_replace(args) -> int:
    """Replace a whole label (PUT): --set label=12 --set x_center=… ; `labels update` is the PATCH form."""
    return _done(args, client(args).replace_label(int(args.label_id), _kv(args.set)))


def cmd_labels_by_images(args) -> int:
    """The labels of many pictures in one call."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    return _done(args, tx.labels_by_images(project["id"], _dataset_of(tx, project, args.dataset)["id"], _ids(args.image_ids)))


def cmd_labels_import(args) -> int:
    """Import labels from a JSON file scoped to a project (and optional dataset): boxes and/or polygons."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    dataset_id = _dataset_of(tx, project, args.dataset)["id"] if getattr(args, "dataset", "") else 0
    with open(os.path.expanduser(args.file), encoding="utf-8") as fh:
        rows = json.load(fh)
    return _done(args, tx.import_labels(rows, project["id"], dataset_id=dataset_id))


def cmd_classes_show(args) -> int:
    return _done(args, client(args).class_label(int(args.class_id)))


def cmd_classes_replace(args) -> int:
    """Replace a class (PUT): --name … [--color #hex]; `classes rename` is the PATCH form."""
    fields = {"name": args.name}
    if args.color:
        fields["color"] = args.color
    return _done(args, client(args).replace_class(int(args.class_id), fields))


def cmd_project_update(args) -> int:
    """Change the project row: --set name=… --set description=… [--replace for the PUT form]."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    fields = _kv(args.set)
    return _done(args, tx.replace_project(pid, fields) if args.replace else tx.update_project(pid, **fields))


def cmd_project_terms(args) -> int:
    """The research-use terms of a medical project and whether you accepted them; --accept to accept."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    if args.accept:
        return _done(args, tx.accept_project_terms(pid))
    return _done(args, tx.project_terms(pid))


def cmd_project_heldout(args) -> int:
    """Were val / test pictures ever bulk-labelled? The held-out guard's report."""
    tx = client(args)
    return _done(args, tx.heldout_integrity(tx.resolve_project(args.project)["id"]))


def cmd_project_scope_get(args) -> int:
    """The scope preview, GET form (`project scope` posts a body)."""
    tx = client(args)
    return _done(args, tx.scope_preview_get(tx.resolve_project(args.project)["id"], scope=args.scope))


def cmd_active_runs(args) -> int:
    """The active-learning runs of a project."""
    tx = client(args)
    return _done(args, tx.active_runs(tx.resolve_project(args.project)["id"]))


def cmd_archive_summary(args) -> int:
    return _done(args, client(args).archive_summary())


def cmd_archive_jobs(args) -> int:
    return _done(args, client(args).archive_jobs())


def cmd_archive_images_scope(args) -> int:
    """What restore-all-images would touch."""
    tx = client(args)
    extra = {"project": tx.resolve_project(args.project)["id"]} if args.project else {}
    return _done(args, tx.archive_images_scope(**extra))


def cmd_archive_restore_all_images(args) -> int:
    tx = client(args)
    if not args.yes and live_output():
        say("This restores every archived picture. Add -y to confirm.")
        return BAD_USAGE
    extra = {"project": tx.resolve_project(args.project)["id"]} if args.project else {}
    return _done(args, tx.restore_all_images(**extra))


def cmd_archive_restore_all_projects(args) -> int:
    if not args.yes and live_output():
        say("This restores every archived project. Add -y to confirm.")
        return BAD_USAGE
    return _done(args, client(args).restore_all_projects())


def cmd_account_export_status(args) -> int:
    """Where the account-data export stands."""
    return _done(args, client(args).account_export_status(int(args.export_id) if args.export_id else 0))


def cmd_account_replace(args) -> int:
    """Replace the whole profile (PUT): --set display_name=…; `account update` is the PATCH form."""
    return _done(args, client(args).replace_profile(_kv(args.set)))


def cmd_notifications_prefs_set(args) -> int:
    """Replace every notification preference at once (PUT): --set train_done=false …"""
    return _done(args, client(args).replace_notification_prefs(_kv(args.set)))


def cmd_usage_transactions(args) -> int:
    """The credit ledger, newest first."""
    out = client(args).transactions()
    return _done(args, out, f"{len(out) if isinstance(out, list) else out.get('count', '?')} ledger row(s).")


def cmd_usage_deposits(args) -> int:
    """Your on-chain deposits, credited or not, each with one plain sentence (V104.5)."""
    out = client(args).deposits(limit=int(args.limit), status=args.status)
    if emit_json(args, out):
        return OK
    rows = out.get("results") or []
    for r in rows:
        say(f"{r['created_at'][:16].replace('T', ' ')}  {r['amount_usdt']:>14} USDT  {r['chain']:<4}  {r['status']:<13}  {r['sentence']}")
    rules = out.get("rules") or {}
    say(f"{out.get('count', len(rows))} deposit(s). No minimum, no maximum. Deposits under {rules.get('email_min_usdt', '?')} USDT "
        "are credited too, but no e-mail is sent for them.")
    return OK


def cmd_usage_credit_requests(args) -> int:
    """Your pay-by-invoice requests."""
    return _done(args, client(args).credit_requests())


def cmd_artifacts_download_url(args) -> int:
    """A short-lived link to a model's weights (`--artifact-id` / positional `ID`, or `--job-id`)."""
    pos_id = str(getattr(args, "id", "") or "").strip()
    art_id = str(getattr(args, "artifact_id", "") or "").strip()
    job_id = str(getattr(args, "job_id", "") or "").strip()
    if pos_id and art_id and pos_id != art_id:
        if local_refusal("bad_usage", "Conflicting positional ID and --artifact-id.",
                         "Pass either positional ID or --artifact-id, not two different IDs."):
            return BAD_USAGE
        warn("Conflicting positional ID and --artifact-id.")
        return BAD_USAGE
    resolved_art = art_id or pos_id
    if resolved_art and job_id:
        if local_refusal("bad_usage", "Pass either --artifact-id (or positional ID) or --job-id, not both.",
                         "Use --artifact-id for a ModelArtifact ID, or --job-id for a training Job ID."):
            return BAD_USAGE
        warn("Pass either --artifact-id (or positional ID) or --job-id, not both.")
        return BAD_USAGE
    if not resolved_art and not job_id:
        if local_refusal("bad_usage", "Pass a model artifact ID (`artifacts download-url 66` or `--artifact-id 66`) or `--job-id <id>`.",
                         "List model IDs with `trainox models`."):
            return BAD_USAGE
        warn("Pass a model artifact ID (`artifacts download-url 66` or `--artifact-id 66`) or `--job-id <id>`.")
        return BAD_USAGE
    if job_id:
        return _done(args, client(args).artifact_download_url(job_id=int(job_id)))
    return _done(args, client(args).artifact_download_url(artifact_id=int(resolved_art)))


def cmd_artifacts_upload_limits(args) -> int:
    """How many models you may upload and how large."""
    return _done(args, client(args).model_upload_limits())


def cmd_status_cancel_preview(args) -> int:
    """What cancelling a job would cost / refund."""
    return _done(args, client(args).cancel_preview(int(args.job_id)))


def cmd_status_medical(args) -> int:
    """A medical import as Activity shows it (jobs/medical-<n>)."""
    return _done(args, client(args).medical_import_job(int(args.n)))


def cmd_runs_preview(args) -> int:
    """A prediction's preview through the server (handles JSON and binary ZIP/CSV previews)."""
    out_path = os.path.expanduser(args.out) if getattr(args, "out", "") else None
    kind = getattr(args, "kind", "") or ""
    res = client(args).results_preview(int(args.job_id), kind=kind, out_path=out_path)
    line = f"Saved {res['out_path']} ({res.get('bytes_written', 0):,} bytes)." if out_path and isinstance(res, dict) and res.get("out_path") else ""
    return _done(args, res, line)


def cmd_runs_show(args) -> int:
    return _done(args, client(args).predict_run(int(args.run_id)))


def cmd_predict_inputs(args) -> int:
    """One uploaded prediction input."""
    return _done(args, client(args).predict_input(int(args.input_id)))


def cmd_import_resumable(args) -> int:
    """Picture imports that stopped and can continue."""
    return _done(args, client(args).resumable_imports())


def cmd_storage_status(args) -> int:
    return _done(args, client(args).storage_status())


def cmd_upload_status(args) -> int:
    return _done(args, client(args).upload_status(args.upload_id))


def cmd_upload_abort(args) -> int:
    return _done(args, client(args).abort_upload(args.upload_id))


def cmd_import_dataset_multipart(args) -> int:
    return _done(args, client(args).import_dataset_multipart(os.path.expanduser(args.file), args.project_id))


def cmd_import_images_multipart(args) -> int:
    return _done(args, client(args).import_images_multipart(os.path.expanduser(args.file), args.dataset_id))


def cmd_storage_enable(args) -> int:
    state = client(args).enable_storage()
    _done(args, state, state.get("notice", ""))
    return 0 if state.get("metered_storage_active") is True else 5


def cmd_import_continue(args) -> int:
    return _done(args, client(args).continue_import(int(args.job_id)))


def cmd_import_images(args) -> int:
    """A zip of pictures into one dataset (the dataset-level route)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.import_images_zip(_dataset_of(tx, project, args.dataset)["id"],
                               os.path.expanduser(args.file),
                               idempotency_key=_idem(args),
                               chunk_mb=int(getattr(args, "chunk_mb", 0) or 0),
                               parallel=int(getattr(args, "parallel", 1) or 1),
                               on_progress=_chunk_progress())
    say()
    return _done(args, out, f"Import queued: job {out.get('job', out).get('id', '?') if isinstance(out, dict) else '?'}.")


def cmd_cancel_try(args) -> int:
    """Cancel a 'Try this model' request."""
    return _done(args, client(args).cancel_model_try(int(args.request_id)))


def cmd_medical_export_coco(args) -> int:
    """The project's labels as COCO JSON (with the research-use flag)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    pid = project["id"]
    out_file = os.path.expanduser(args.out) if getattr(args, "out", "") else ""
    doc = tx.export_coco(pid, split=args.split or "", out_path=out_file or None)
    if out_file:
        payload = {
            "ok": True,
            "project_id": pid,
            "split": (args.split or "all").strip() or "all",
            "out_path": os.path.abspath(out_file),
            "bytes_written": os.path.getsize(out_file) if os.path.exists(out_file) else 0,
            "images_count": len(doc.get("images") or []),
            "annotations_count": len(doc.get("annotations") or []),
            "categories_count": len(doc.get("categories") or []),
            "research_use_only": bool((doc.get("info") or {}).get("research_use_only", True)),
        }
        return _done(args, payload, f"Saved {out_file}.")
    return _done(args, doc)


def cmd_medical_import_coco(args) -> int:
    """Labels from a COCO JSON file into the project."""
    tx = client(args)
    with open(os.path.expanduser(args.file), encoding="utf-8") as fh:
        doc = json.load(fh)
    return _done(args, tx.import_coco(tx.resolve_project(args.project)["id"], doc, mode=args.mode))


def cmd_medical_presign(args) -> int:
    """A presigned PUT for a large medical file (then `medical import --via-storage` does the whole flow)."""
    tx = client(args)
    return _done(args, tx.medical_import_presign(tx.resolve_project(args.project)["id"], kind=args.kind, filename=args.filename,
                                                 size_bytes=int(args.size_bytes)))


def cmd_split_state(args) -> int:
    """The current automatic split (seed, ratio, fingerprint)."""
    tx = client(args)
    return _done(args, tx.split_state(tx.resolve_project(args.project)["id"]))


def cmd_version_compare(args) -> int:
    """Two dataset versions side by side (accepts database ID '9'/'#9', sequence 'v1', or 'latest')."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    v1 = tx.resolve_version(pid, args.version_id)
    v2 = tx.resolve_version(pid, args.other)
    return _done(args, tx.compare_versions(pid, int(v1["id"]), int(v2["id"])))


def cmd_pack_show(args) -> int:
    """V102 P6 — the reproducibility pack of a trained model."""
    tx = client(args)
    out = tx.model_pack(int(args.model_id))
    if emit_json(args, out):
        return OK
    dv = out.get("dataset_version") or {}
    row("pack", f"{out.get('pack_id')}  {out.get('content_hash')}")
    row("model", f"#{(out.get('model') or {}).get('artifact_id')} {(out.get('model') or {}).get('name')} "
                 f"({(out.get('model') or {}).get('architecture')} {(out.get('model') or {}).get('variant')})")
    if isinstance(dv, dict) and dv.get("number"):
        sv = dv.get("schema_version")
        leg = " [legacy_exploratory]" if dv.get("legacy_exploratory") else (f" [schema v{sv}]" if sv else "")
        row("data", f"v{dv.get('number')}{leg} · {dv.get('images')} pictures · membership {str(dv.get('membership_hash'))[:16]}…")
    tr_cfg = out.get("training") or {}
    if isinstance(tr_cfg, dict) and tr_cfg.get("flip_policy"):
        row("flip_policy", str(tr_cfg.get("flip_policy")))
    tp = (out.get("metrics") or {}).get("threshold_provenance")
    if isinstance(tp, dict) and (tp.get("source") or tp.get("threshold_source")):
        row("thresholds", f"{tp.get('source') or tp.get('threshold_source')} ({tp.get('split') or tp.get('threshold_split') or 'unrecorded'})")
    test = (out.get("metrics") or {}).get("test")
    row("test", json.dumps(test) if isinstance(test, dict) else str(test))
    say()
    say(out.get("methods", ""))
    say()
    say(f"  download:  python trainox_cli.py pack download {args.model_id} -o pack.zip")
    say(f"  verify:    python trainox_cli.py pack verify {args.model_id}")
    return OK


def cmd_pack_download(args) -> int:
    """The pack as a zip (pack.json, methods.md, citation.bib, the datasheet)."""
    tx = client(args)
    out = tx.download_model_pack(int(args.model_id), args.out)
    return _done(args, out, f"Wrote {out.get('saved_to')} — {out.get('pack_id')} "
                            f"({out.get('bytes'):,} bytes, {out.get('content_hash')})")


def cmd_pack_verify(args) -> int:
    """Does a pack still match the server? With --file (pack.json or pack.zip), the pack a reviewer holds; without it, the stored state."""
    tx = client(args)
    doc = None
    if args.file:
        import zipfile

        path = os.path.expanduser(args.file)
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path, "r") as zf:
                member = "pack.json" if "pack.json" in zf.namelist() else next(
                    (n for n in zf.namelist() if n.endswith("/pack.json")), ""
                )
                if not member:
                    if local_refusal("bad_pack", f"{path} is a zip archive with no pack.json inside.",
                                     "Pass a pack.json or a zip created by `pack download`."):
                        return BAD_USAGE
                    warn(f"{path} is a zip archive with no pack.json inside.")
                    return BAD_USAGE
                doc = json.loads(zf.read(member).decode("utf-8"))
        else:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
    out = tx.verify_model_pack(int(args.model_id), doc)
    if emit_json(args, out):
        return OK if out.get("verified") else FAILED
    row("pack", out.get("pack_id") or "—")
    row("verdict", out.get("verdict") or "")
    for check in out.get("checks") or []:
        if not check.get("matches"):
            warn(f"  {check['field']}: stored {str(check.get('stored'))[:40]!r} vs in the pack "
                 f"{str(check.get('in_pack'))[:40]!r} — {check.get('means')}")
    rec = out.get("recomputed") or {}
    if rec.get("changed_count"):
        warn(f"  {rec['changed_count']} picture(s) have different labels now: {rec.get('images_with_changed_labels')}")
    return OK if out.get("verified") else FAILED


def cmd_datasheet_show(args) -> int:
    """The datasheet of a dataset version: what the data is, and what it is not for."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    vid = int(tx.resolve_version(pid, args.version_ref)["id"])
    if args.markdown:
        text = tx.datasheet(pid, vid, fmt="md")
        if args.out:
            with open(os.path.expanduser(args.out), "w", encoding="utf-8") as fh:
                fh.write(text)
            return _done(args, {"saved_to": args.out, "bytes": len(text)}, f"Wrote {args.out} ({len(text):,} bytes)")
        say(text)
        return OK
    out = tx.datasheet(pid, vid)
    if emit_json(args, out):
        return OK
    c_ = out.get("counts") or {}
    row("version", f"v{(out.get('version') or {}).get('number')} {(out.get('version') or {}).get('name') or ''}")
    row("counts", f"{c_.get('pictures')} pictures · {c_.get('instances')} instances · {c_.get('classes')} classes · "
                  + ", ".join(f"{k} {v}" for k, v in (c_.get("by_split") or {}).items()))
    row("hashes", json.dumps({k: (v or "—")[:16] for k, v in (out.get("hashes") or {}).items()}))
    for field, value in (out.get("provenance") or {}).items():
        row(field, value or "not stated")
    for line in out.get("limitations") or []:
        warn(f"  limitation: {line}")
    say()
    say(f"  as markdown:  python trainox_cli.py datasheet show {vid} -p \"{args.project}\" --markdown")
    return OK


def cmd_datasheet_set(args) -> int:
    """Record where the data came from and under what licence (the datasheet's owner-entered fields)."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    vid = int(tx.resolve_version(pid, args.version_ref)["id"])
    fields = _kv(args.set or [])
    out = tx.set_version_provenance(pid, vid, **fields)
    return _done(args, out, "Recorded: " + ", ".join(sorted(fields)) +
                 (f" · still not stated: {', '.join(out.get('still_not_stated') or [])}"
                  if out.get("still_not_stated") else ""))


def cmd_masks_propagate(args) -> int:
    """V102 P4.2 — carry a mask along the slices of a volume (a job; no credits)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    class_id = int(tx.resolve_class(project["id"], args.cls)["id"])
    out = tx.propagate_masks(project["id"], int(args.series_id), image_id=int(args.image), class_id=class_id,
                             direction=args.direction, slices=args.slices, stop_iou=args.stop_iou,
                             idempotency_key=_idem(args))
    job = out.get("job") or {}
    if emit_json(args, out):
        return OK
    plan = out.get("plan") or {}
    say(f"Job #{job.get('id')} queued: {plan.get('slices')} slice(s) {plan.get('direction')} from slice "
        f"{plan.get('seed_index')} — no credits.")
    say(f"  {out.get('note')}")
    if args.wait and job.get("id"):
        return watch(tx, int(job["id"]), "Propagation")
    say(f"  follow it:  python trainox_cli.py wait {job.get('id')}")
    say(f"  review it:  python trainox_cli.py review summary -p \"{args.project}\" --kind segment")
    return OK


# ---- V102 P4 — a series in three planes, measured, labelled as a whole ---------------------------------------
def cmd_series_planes(args) -> int:
    """What the three-plane view can show, without decoding a picture."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.series_planes(pid, int(args.series_id), force=bool(getattr(args, "force", False)))
    if emit_json(args, out):
        return OK
    g = out.get("geometry") or {}
    row("series", f"#{out.get('series_id')} {out.get('label')}  ({out.get('kind')})")
    row("geometry", f"plane {g.get('plane') or '?'} · pixel {g.get('pixel_spacing_mm') or 'not available'} mm · "
                    f"slice {g.get('slice_spacing_mm') if g.get('slice_spacing_mm') is not None else 'not available'} mm")
    if not out.get("available"):
        say(f"No three-plane view: {out.get('why_not')}.")
        return OK
    # V102.4.7 — when a cut across the stack would only show the sampling, the server draws the stored plane
    # alone and says why. Print the same sentence, and the figures behind it, rather than a shorter list of
    # planes the reader cannot explain.
    rf = out.get("reformat") or {}
    if rf and not rf.get("ok") and rf.get("message"):
        warn(rf["message"])
        lim = rf.get("limits") or {}
        row("why", f"{rf.get('slices')} slices · {rf.get('slice_spacing_mm')} mm apart · "
                   f"anisotropy {rf.get('anisotropy')} (limit {lim.get('max_anisotropy')}, "
                   f"minimum {lim.get('min_slices')} slices)")
        say("  show them anyway:  add --force  (they are not reliable; do not measure on them)")
    if rf and rf.get("forced"):
        warn("Low quality: these planes are only here because --force was given. Do not measure on them.")
    for p_ in out.get("planes") or []:
        row(p_["name"], f"{p_['count']} cuts · {p_['width']}×{p_['height']} px · "
                        f"{p_['mm_per_pixel']} mm/px{'  (the stored slices)' if p_.get('stored') else ''}")
    for m in g.get("missing") or []:
        warn(f"  not available: {m}")
    say()
    say(f"  one cut:  python trainox_cli.py series plane {out.get('series_id')} -p \"{args.project}\" "
        f"--plane {out['planes'][-1]['name']} --index 0 -o cut.png")
    return OK


def cmd_series_plane(args) -> int:
    """One cut of one plane, saved as a PNG."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.series_plane(pid, int(args.series_id), args.plane, int(args.index), args.out,
                          window=args.window or "", level=args.level, width=args.width, scale=not args.no_scale,
                          force=bool(getattr(args, "force", False)))
    return _done(args, out, f"Wrote {out.get('saved_to')} — {args.plane} {out.get('position')} "
                            f"({out.get('bytes'):,} bytes, {out.get('mm_per_pixel')} mm/px)")


def cmd_series_crosshair(args) -> int:
    """Where a point of one plane is in the other two."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    return _done(args, tx.series_crosshair(pid, int(args.series_id), args.plane, int(args.index), int(args.x), int(args.y)))


def cmd_series_measure(args) -> int:
    """Every label of a series in millimetres, and the volume per class."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    # `series view` calls this one too, and its parser has no --class: a flag another verb owns is read defensively
    out = tx.series_measurements(pid, int(args.series_id), class_filter=getattr(args, "cls", "") or "")
    if emit_json(args, out):
        return OK
    row("series", f"#{out.get('series_id')} {out.get('label')}")
    row("unit", out.get("unit", ""))
    for c in out.get("classes") or []:
        vol = c.get("volume_mm3")
        row(c.get("class_name") or f"#{c.get('class_id')}",
            f"{c.get('objects')} object(s) on {c.get('slices_with_this_class')} slice(s) · "
            f"area {c.get('area_mm2_total') if c.get('area_mm2_total') is not None else 'not available'} mm² · "
            f"volume {vol if vol is not None else 'not available'}"
            + (f" mm³ ({c.get('volume_ml')} ml)" if vol is not None else "")
            + (f" · {c.get('unconfirmed_objects')} unconfirmed, not counted" if c.get("unconfirmed_objects") else ""))
    if not out.get("classes"):
        say("No labels on this series yet.")
    for m in out.get("missing") or []:
        warn(f"  not available: {m}")
    return OK


def cmd_series_finding(args) -> int:
    """Set or read a series-level label ("this series contains a lesion")."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    if not args.cls:
        return _done(args, tx.series_findings(pid, int(args.series_id)))
    class_id = int(tx.resolve_class(pid, args.cls)["id"])
    value = {"yes": True, "no": False, "true": True, "false": False, "none": None, "": True}.get(
        str(args.value or "").strip().lower(), str(args.value or "").strip())
    out = tx.set_series_finding(pid, int(args.series_id), class_id, value, note=args.note or "")
    return _done(args, out, "Answered: " + ", ".join(
        f"{f['class_name']}={f['value']}" for f in out.get("findings") or []) or "cleared")


def cmd_series_review(args) -> int:
    """The series' own review state (not the per-picture one)."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.set_series_review(pid, int(args.series_id), args.status, comment=args.comment or "")
    return _done(args, out, f"Series #{out.get('series_id')}: {out.get('review_status') or 'cleared'}")


def cmd_series_view(args) -> int:
    """V102 P4 — one series, whole: its geometry, its three planes, and every measurement."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    sid = int(args.series_id)
    planes = tx.series_planes(pid, sid)
    measure = tx.series_measurements(pid, sid)
    findings = tx.series_findings(pid, sid)
    out = {"series_id": sid, "label": planes.get("label"), "kind": planes.get("kind"),
           "geometry": planes.get("geometry"), "planes": planes.get("planes"),
           "available": planes.get("available"), "why_not": planes.get("why_not"),
           "reformat": planes.get("reformat"),          # V102.4.7 — is a cut across the stack worth drawing
           "window": planes.get("window"), "classes": measure.get("classes"), "unit": measure.get("unit"),
           "slices_with_labels": len(measure.get("slices") or []), "findings": findings.get("findings"),
           "review_status": findings.get("review_status"), "missing": measure.get("missing")}
    if emit_json(args, out):
        return OK
    cmd_series_planes(args)
    say()
    cmd_series_measure(args)
    if out["findings"]:
        say()
        row("series labels", ", ".join(f"{f['class_name']}={f['value']}" for f in out["findings"]))
    if out["review_status"]:
        row("review", out["review_status"])
    return OK


# ---- V102 P13 — the same object through the frames of a clip -------------------------------------------------
def _box_arg(raw: str):
    """`0.5,0.5,0.2,0.3` → a normalised centre box. The order is the one a YOLO line uses, so a person who
    has copied a label out of a .txt can paste the four numbers across."""
    parts = [p.strip() for p in str(raw or "").split(",") if p.strip()]
    if len(parts) != 4:
        return None, "a box is four numbers: cx,cy,w,h (the order a YOLO line uses)"
    try:
        values = [float(p) for p in parts]
    except ValueError:
        return None, "a box is four NUMBERS: cx,cy,w,h"
    if not all(0.0 <= v <= 1.0 for v in values) or values[2] <= 0 or values[3] <= 0:
        return None, "every number is between 0 and 1, and the width and height are above 0"
    return dict(zip(("x_center", "y_center", "width", "height"), values)), None


def cmd_video_import(args) -> int:
    """Import a video into ANY project — the same path `medical import video` uses, under the name somebody
    with a conveyor belt would look for (V102 P13.2)."""
    args.kind = "video"
    args.source = args.source
    for name, default in (("window", ""), ("windows", ""), ("axis", ""), ("labels", ""), ("class_map", ""),
                          ("via_storage", False), ("yes", True)):
        if not hasattr(args, name):
            setattr(args, name, default)
    return cmd_medical_import(args)


def cmd_video_tracks(args) -> int:
    """Every object tracked through one clip."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.tracks(pid, int(args.series_id))
    if emit_json(args, out):
        return OK
    rows = out.get("tracks") or []
    row("clip", f"#{out.get('series_id')} {out.get('label') or ''} · {out.get('frames')} frames")
    if not rows:
        say("No tracks yet.")
        say()
        say(f"  draw one:  python trainox_cli.py video draw {args.series_id} -p \"{args.project}\" "
            f"--frame 0 --class CLASS --box 0.5,0.5,0.2,0.3")
        return OK
    say()
    say(f"{'TRACK':<8}{'CLASS':<16}{'FRAMES':<9}{'DRAWN':<8}{'GUESSED':<10}{'FIRST..LAST':<14}GAPS")
    for t in rows:
        say(f"{t['track_id']:<8}{str(t.get('class_name') or '')[:14]:<16}{t['frames_seen']:<9}"
            f"{t['drawn']:<8}{t['interpolated']:<10}"
            f"{str(t['first_frame']) + '..' + str(t['last_frame']):<14}{len(t.get('gaps') or [])}")
    say()
    if out.get("untracked_labels"):
        say(f"  {out['untracked_labels']} box(es) in this clip belong to no track — ordinary labels, left alone.")
    say(f"  {out.get('note', '')}")
    return OK


def cmd_video_draw(args) -> int:
    """Draw one object on one frame (a keyframe)."""
    box, why = _box_arg(args.box)
    if why:
        warn(why)
        return BAD_USAGE
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.draw_keyframe(pid, int(args.series_id), frame=args.frame, image_id=args.image,
                           cls=args.cls, box=box, track_id=args.track)
    if emit_json(args, out):
        return OK
    say(f"Track {out.get('track_id')} on frame {out.get('frame')} ({out.get('class', {}).get('name')}).")
    if out.get("replaced_on_this_frame"):
        say("  (it was already on this frame, so it moved rather than doubling)")
    row("keyframes", ", ".join(str(k) for k in out.get("keyframes") or []))
    if out.get("fillable"):
        say(f"  fill the {out['fillable']} frames between them:")
        say(f"    python trainox_cli.py video fill {args.series_id} -p \"{args.project}\" "
            f"--track {out.get('track_id')}")
    else:
        say("  draw it on another frame, then `video fill`.")
    return OK


def cmd_video_fill(args) -> int:
    """Fill the frames between a track's keyframes."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.fill_track(pid, int(args.series_id), int(args.track))
    if emit_json(args, out):
        return OK
    say(f"Filled {out.get('filled')} frame(s) of track {out.get('track_id')}"
        + (f", replacing {out['replaced_guesses']} earlier guess(es)" if out.get("replaced_guesses") else "")
        + ".")
    say(f"  {out.get('means', '')}")
    for g in out.get("needs_a_look") or []:
        warn(f"  look at frames {g['from']}-{g['to']} ({g['frames']} filled): the object moved "
             f"{g['travel_box_widths']} of its own width between the frames you drew")
    for g in out.get("skipped") or []:
        warn(f"  frames {g['from']}-{g['to']} were NOT filled: {g['frames']} is over the {g['max']} a single "
             f"call will do. Draw a keyframe in the middle.")
    return OK


def cmd_video_untrack(args) -> int:
    """Remove a track, or only the boxes nobody drew."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.clear_track(pid, int(args.series_id), int(args.track), guesses_only=bool(args.guesses_only))
    if emit_json(args, out):
        return OK
    say(f"Removed {out.get('removed')} label(s) of track {out.get('track_id')}"
        + (" (the guesses only)" if out.get("guesses_only") else "")
        + (f"; {out['kept']} kept." if out.get("kept") else "."))
    return OK


def cmd_video_predicted(args) -> int:
    """What a finished video prediction saw: objects across frames, and counts over time."""
    tx = client(args)
    out = tx.predicted_tracks(int(args.job_id), iou=args.iou, skip=args.skip)
    if emit_json(args, out):
        return OK
    rows = out.get("tracks") or []
    row("frames", str(out.get("frames")))
    row("objects followed", f"{out.get('track_count')} · " +
        ", ".join(f"{n}: {c}" for n, c in (out.get("per_class_tracks") or {}).items()))
    row("settings", f"overlap {out['settings']['iou']}, allowed to miss {out['settings']['max_skip']} frame(s)")
    if not rows:
        say("Nothing was followed. Try a looser overlap: --iou 0.2")
        return OK
    say()
    say(f"{'TRACK':<8}{'CLASS':<16}{'FRAMES':<9}{'FIRST..LAST':<14}MEAN CONFIDENCE")
    for t in rows[:40]:
        say(f"{t['track_id']:<8}{str(t['class_name'])[:14]:<16}{t['frames_seen']:<9}"
            f"{str(t['first_frame']) + '..' + str(t['last_frame']):<14}{t.get('mean_confidence')}")
    say()
    busiest = max(out.get("over_time") or [{}], key=lambda f: f.get("detections") or 0)
    if busiest.get("detections"):
        say(f"  busiest frame: {busiest['frame']} with {busiest['detections']} — {busiest['per_class']}")
    say(f"  {out.get('note', '')}")
    return OK


def cmd_video_export(args) -> int:
    """The clip as per-frame YOLO plus a tracks JSON."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.download_tracks(pid, int(args.series_id), args.out, guesses=not args.no_guesses)
    return _done(args, out, f"Wrote {out.get('saved_to')} — {out.get('frames')} frames, "
                            f"{out.get('tracks')} track(s), {out.get('boxes')} box(es) "
                            f"({out.get('bytes'):,} bytes)")


# ---- V102 P12 — a worker on your own machine -----------------------------------------------------------------
def _say_contact(out: dict) -> None:
    """V102.14.13 — the one way the CLI offers the dedicated-worker conversation.

    The address is never written here: it arrives in the answer (`contact`, built by the server from ONE
    setting). When the server has none configured, this prints nothing rather than a dead instruction.
    """
    c = out.get("contact") or {}
    if not c.get("available"):
        return
    say()
    say(f"  A dedicated worker run by Trainox: email {c.get('email')} — subject “{c.get('subject')}”.")
    say("  We agree the terms with you by email, then connect a reserved worker to your token.")
    say("  the guide: /guide/workers/")


def cmd_worker_tokens(args) -> int:
    """The machines allowed to take this account's jobs."""
    tx = client(args)
    out = tx.worker_tokens()
    if emit_json(args, out):
        return OK
    rows = out.get("tokens") or []
    if not rows:
        say("No worker tokens. A worker reserved for this account needs one; nothing else does.")
        say()
        say("  Worker tokens are created by Trainox staff when a dedicated worker is set up (V120).")
        _say_contact(out)
        return OK
    say(f"{out.get('live', 0)} live of {len(rows)} (limit {out.get('limit')}):")
    say()
    say(f"{'ID':<6}{'NAME':<26}{'TOKEN':<18}{'TIER':<9}{'VERSION':<10}STATE")
    for r in rows:
        say(f"{r['id']:<6}{str(r['name'])[:24]:<26}{str(r['hint']):<18}"
            f"{str(r.get('tier') or '—'):<9}{str(r.get('last_version') or '—'):<10}{r['state']}")
    say()
    say(f"  {out.get('note', '')}")
    if out.get("unreachable_after_minutes"):
        say(f"  You are e-mailed when one goes quiet for {out['unreachable_after_minutes']} minutes.")
    size = ((out.get("help") or {}).get("size") or "")
    if size:
        say(f"  {size}")
    _say_contact(out)
    return OK


def cmd_worker_token_create(args) -> int:
    """Mint a token for one machine. The secret is shown ONCE."""
    tx = client(args)
    out = tx.create_worker_token(args.name, worker_id=args.worker_id or "", tier=args.tier or "",
                                 for_user=getattr(args, "for_user", "") or "")
    if emit_json(args, out):
        return OK
    row = out.get("worker_token") or {}
    say(f"Created worker token #{row.get('id')} “{row.get('name')}”.")
    say()
    say("  " + str(out.get("token") or ""))
    say()
    warn("  This is the only time it will be shown. Store it in the worker's ENVIRONMENT, not on a command")
    warn("  line: a command line is in the shell history and in the process list.")
    say()
    say(f"  {(out.get('how') or {}).get('env', '')}")
    _say_contact(out)
    return OK


def cmd_worker_token_revoke(args) -> int:
    """Stop a token now."""
    tx = client(args)
    out = tx.revoke_worker_token(int(args.token_id))
    if emit_json(args, out):
        return OK
    say(out.get("message") or "Revoked.")
    return OK


def cmd_worker_doctor(args) -> int:
    """Can a worker on this machine reach the server, and is this token live?

    Deliberately runs the checks a person actually gets stuck on, in the order they fail: the address, the
    server, the token, and the clock. Exit 7 when the server cannot be reached, 1 when something is refused.
    """
    import os

    tx = client(args)
    rows = []
    worst = OK

    base = getattr(tx, "base_url", "") or ""
    rows.append(("server address", base, True))
    try:
        health = tx.health()
        if not health.get("ok") or int(health.get("status") or 0) != 200:
            raise TrainoxError(f"HTTP {health.get('status')}", code=Code.UNREACHABLE)
        rows.append(("the server answers", f"yes · {health.get('status', 'ok')}", True))
    except Exception as exc:  # noqa: BLE001
        why = str(exc).strip() or type(exc).__name__
        rows.append(("the server answers", f"NO — {why[:90]}", False))
        advice = ("The worker cannot reach the server from here. Check the address and "
                  "whether anything outbound is blocked; the worker needs no inbound port.")
        _doctor_print(
            args,
            rows,
            advice,
            extra={
                "ok": False,
                "status": "unreachable",
                "configured_token_present": bool((os.environ.get("TRAINOX_WORKER_TOKEN") or "").strip()),
                "personal_workers_online": 0,
                "platform_routing_available": False,
                "code": "server_unreachable",
                "hint": advice,
                "next_action": "Verify network connectivity and TRAINOX_BASE_URL, then re-run `trainox worker doctor`.",
            },
        )
        return UNREACHABLE

    env_token = (os.environ.get("TRAINOX_WORKER_TOKEN") or "").strip()
    rows.append(("TRAINOX_WORKER_TOKEN is set", "yes" if env_token else "no — the worker will not start",
                 bool(env_token)))
    if not env_token:
        worst = FAILED
    personal_online: Optional[int] = None
    live_count: Optional[int] = None
    try:
        listed = tx.worker_tokens()
        live = [t for t in (listed.get("tokens") or []) if not t["revoked"]]
        live_count = len(live)
        personal_online = sum(
            1 for t in live if str(t.get("state") or "").lower() in ("online", "connected", "busy", "idle")
        )
        rows.append(("live worker tokens on this account", str(len(live)), bool(live)))
        for t in live:
            rows.append((f"  #{t['id']} {t['name']}", t["state"], True))
        if not live:
            worst = FAILED
    except Exception as exc:  # noqa: BLE001
        # being signed out or using an API key (worker tokens are browser-only) is not a broken worker
        why = (str(exc).strip() or type(exc).__name__)[:70]
        rows.append(("this account's token list", f"not readable from here ({why}); log in to see it", True))

    if worst == OK:
        code_s = "ok"
        hint_s = "Worker environment and server connectivity look healthy."
        next_s = "Start the GPU worker or check project runs-on routing."
    elif not env_token:
        code_s = "worker_token_missing"
        hint_s = "TRAINOX_WORKER_TOKEN is not set in this shell environment. Platform GPU routing remains available."
        next_s = "Set TRAINOX_WORKER_TOKEN on the GPU host if running a dedicated worker, or use the platform fleet."
    else:
        code_s = "no_live_worker_tokens"
        hint_s = "No active dedicated worker tokens exist on this account."
        next_s = "Use the platform fleet or contact support to provision a dedicated worker token."

    _doctor_print(
        args,
        rows,
        "" if worst == OK else hint_s,
        extra={
            "ok": worst == OK,
            "status": "ok" if worst == OK else "degraded",
            "configured_token_present": bool(env_token),
            "personal_workers_online": personal_online if personal_online is not None else 0,
            "live_worker_tokens": live_count,
            "platform_routing_available": True,
            "code": code_s,
            "hint": hint_s,
            "next_action": next_s,
        },
    )
    return worst


def _doctor_print(args, rows, advice: str, extra: Optional[dict] = None) -> None:
    payload = {"checks": [{"check": c, "value": v, "ok": ok} for c, v, ok in rows], "advice": advice}
    if extra:
        payload.update(extra)
    if emit_json(args, payload):
        return
    for check, value, ok in rows:
        say(f"  {'ok  ' if ok else 'FAIL'} {check:<40} {value}")
    if advice:
        # `say`, not `warn`: this is the last line of a report, and `warn` writes to stderr, which a pipe
        # reorders to the top where it reads as the first thing that happened
        say()
        say("  " + advice)


# ---- V102 P11 — picture vectors: search, look-alikes, a diverse sample --------------------------------------
def _coverage_line(cov: dict) -> str:
    return (f"{cov.get('embedded', 0):,} of {cov.get('images', 0):,} pictures embedded "
            f"({cov.get('percent', 0)}%) with {cov.get('model_label') or cov.get('model')}")


def cmd_search_status(args) -> int:
    """How much of this project can be searched, and what a vector is."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.embeddings(project["id"], dataset=args.dataset)
    # the server's registry: which model, what counts as a duplicate, and the floor a search will not go below
    registry = tx.embedding_models()
    out = {**out, "duplicate_at": registry.get("duplicate_at"), "search_floor": registry.get("search_floor"),
           "privacy": registry.get("note", "")}
    if emit_json(args, out):
        return OK
    row("project", project.get("name", ""))
    if out.get("dataset_id"):
        row("dataset", str(out["dataset_id"]))
    row("embedded", _coverage_line(out))
    row("stored", out.get("stored_human", ""))
    if out.get("research_use_only"):
        warn("  research use only: this project's pictures are medical, and so are their vectors")
    job = out.get("active_job") or {}
    if job:
        row("running", f"job #{job.get('id')} · {job.get('status')} · {job.get('progress', 0)}%")
    row("a duplicate is", f"two pictures scoring {out.get('duplicate_at')} or more alike")
    say()
    say(f"  {out.get('licence', '')}")
    say(f"  {out.get('privacy', '')}")
    say()
    if out.get("missing"):
        say(f"  embed the rest:  python trainox_cli.py search embed -p \"{args.project}\"")
    if out.get("can_search"):
        say(f"  find similar:    python trainox_cli.py search like 501 -p \"{args.project}\"")
        say(f"  describe it:     python trainox_cli.py search text \"a ruler\" -p \"{args.project}\"")
    return OK


def cmd_search_embed(args) -> int:
    """Compute a vector for every picture that has none (a job; no credits)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.embed_project(project["id"], dataset=args.dataset, idempotency_key=_idem(args))
    if emit_json(args, out):
        return OK
    if out.get("nothing_to_do"):
        say(out.get("message") or "Nothing to embed.")
        return OK
    job = out.get("job") or {}
    say(f"Job #{job.get('id')} queued: {out.get('pictures', 0):,} pictures, about "
        f"{out.get('eta_seconds', 0)} seconds — no credits.")
    row("stored after", out.get("storage_after", ""))
    row("licence", out.get("licence", ""))
    if args.wait and job.get("id"):
        return watch(tx, int(job["id"]), "Embedding")
    say(f"  follow it:  python trainox_cli.py wait {job.get('id')}")
    return OK


def _print_hits(args, out) -> int:
    if out.get("pending"):
        job = out.get("job") or {}
        say(out.get("message") or "Looking these words up for the first time.")
        say(f"  follow it:  python trainox_cli.py wait {job.get('id')}")
        say("  then ask again — it is instant from now on.")
        return OK
    hits = out.get("results") or []
    if not hits:
        say(f"Nothing in {out.get('searched', 0):,} pictures scored above {out.get('floor')}.")
        return OK
    say(f"Searched {out.get('searched', 0):,} pictures — showing what scored "
        f"{out.get('relative')} of the best or more (cut at {out.get('cut_at')}):")
    say()
    say(f"{'SCORE':<9}IMAGE")
    for h in hits:
        say(f"{h['score']:<9}{h['image_id']}")
    say()
    if out.get("research_use_only"):
        warn("  research use only")
    say(f"  {out.get('note', '')}")
    return OK


def cmd_search_like(args) -> int:
    """Pictures like this one."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.search_images(project["id"], like=int(args.image_id), limit=args.limit,
                           relative=args.relative, dataset=args.dataset)
    if emit_json(args, out):
        return OK
    return _print_hits(args, out)


def cmd_search_text(args) -> int:
    """Pictures like a description.

    V102.11.8 — `--wait` makes ONE command enough for words nobody has used before. The first use of a
    phrase answers 202 + a job, because the WORDS have to be read into a vector by a worker (measured:
    30 ms cached, 7.4 s the first time with a worker idle, never without one). Without --wait the command
    prints that and stops, exactly as it did; with it, the job is followed and the search re-asked.
    Exit codes are the shared ones: 3 the job failed, 4 it was cancelled, 2 the timeout ran out while it
    was still queued (the job is still coming), 0 a result.
    """
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.search_images(project["id"], text=args.words, limit=args.limit, relative=args.relative,
                           dataset=args.dataset)
    if out.get("pending") and getattr(args, "wait", False):
        job_id = int((out.get("job") or {}).get("id") or 0)
        if job_id:
            if not JSON_MODE:
                say(f"These words have not been read before — job #{job_id} is doing it once.")
            try:
                job = tx.wait_for(job_id, poll_seconds=max(1, int(getattr(args, "poll", 1) or 1)),
                                  timeout_seconds=max(1, int(getattr(args, "timeout", 60) or 60)))
            except TrainoxError as exc:
                return show_error(exc)
            if not job.ok:
                say(f"The job ended {job.status}: {job.error or job.message or 'no reason given'}")
                return CANCELED if job.status == "canceled" else JOB_FAILED
            out = tx.search_images(project["id"], text=args.words, limit=args.limit,
                                   relative=args.relative, dataset=args.dataset)
            if out.get("pending"):
                say("The job finished but these words still cannot be read.")
                return FAILED
    if emit_json(args, out):
        return OK
    return _print_hits(args, out)


def cmd_search_duplicates(args) -> int:
    """Groups of pictures the model cannot tell apart."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.duplicate_images(project["id"], threshold=args.threshold, dataset=args.dataset)
    if emit_json(args, out):
        return OK
    groups = out.get("groups") or []
    if not groups:
        say(f"No look-alikes among {out.get('scanned', 0):,} pictures at {out.get('threshold')}.")
        return OK
    say(f"{len(groups)} group(s) among {out.get('scanned', 0):,} pictures at {out.get('threshold')} — "
        f"{out.get('extra_copies', 0)} more pictures than distinct ones:")
    say()
    say(f"{'SIZE':<6}{'TIGHTEST':<10}{'LOOSEST':<10}PICTURES")
    for g in groups[:40]:
        shown = ", ".join(str(i) for i in g["image_ids"][:8])
        more = f" (+{g['size'] - 8})" if g["size"] > 8 else ""
        say(f"{g['size']:<6}{g['tightest']:<10}{g['loosest']:<10}{shown}{more}")
    say()
    if out.get("crowded"):
        warn("  " + out.get("crowded_note", ""))
    say(f"  {out.get('means', '')}")
    return OK


def cmd_search_diverse(args) -> int:
    """The n pictures least like each other: label these first."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.diverse_images(project["id"], n=args.n, unlabeled=bool(args.unlabeled),
                            dataset=args.dataset)
    if emit_json(args, out):
        return OK
    ids = out.get("image_ids") or []
    if not ids:
        say(out.get("message") or "Nothing to choose from.")
        return OK
    say(f"{len(ids)} pictures out of {out.get('pool', 0):,}"
        f"{' (unlabelled only)' if out.get('unlabeled_only') else ''}:")
    say()
    say("  " + ", ".join(str(i) for i in ids))
    say()
    say(f"  {out.get('means', '')}")
    return OK


def cmd_models_capabilities(args) -> int:
    """List approved 100% permissive model families, size tiers, licenses, pretraining posture, and rights matrix."""
    tx = client(args)
    out = tx.model_capabilities(task=args.task or None)
    if emit_json(args, out):
        return OK
    say(f"Approved permissive capabilities (rights revision {out.get('rights_revision') or '—'}):")
    say(f"  format: {out.get('format_version') or 'trainox-safetensors/1'} · "
        f"licenses: {', '.join(out.get('approved_licenses') or [])}")
    say()
    for m in out.get("models") or []:
        phone = "phone" if m.get("phone_eligible") else "desktop/server"
        if m.get("server_only"):
            phone = "server-only"
        ruo = " · RUO" if m.get("research_use_only") else ""
        say(f"  {m.get('capability', ''):<21} {m.get('size_tier', ''):<9} {m.get('arch_family', ''):<34} "
            f"{m.get('weights_license', ''):<12} {phone}{ruo}")
        say(f"    upstream: {m.get('upstream_checkpoint', '')} · pretraining: {m.get('pretraining_dataset', '')}")
    say()
    say("  inspect one model's rights:  python trainox_cli.py models rights <MODEL_ID> --notice")
    return OK


def cmd_models_rights(args) -> int:
    """Show the truthful rights record and deterministic LICENSE_NOTICE.txt for a trained model."""
    tx = client(args)
    out = tx.model_rights(int(args.model_id), include_ort_web=bool(getattr(args, "include_ort_web", False)))
    if emit_json(args, out):
        return OK
    if getattr(args, "notice", False):
        sys.stdout.write(str(out.get("license_notice") or ""))
        return OK
    row("model", f"#{out.get('artifact_id')} · {out.get('display_label') or out.get('arch_family') or '—'}")
    row("weights format", str(out.get("weights_format") or "legacy_pt"))
    row("arch family", f"{out.get('arch_family') or '—'} ({out.get('size_tier') or 'unspecified'})")
    row("licenses", f"code={out.get('code_license') or '—'} · weights={out.get('weights_license') or '—'}")
    row("pretraining", str(out.get("pretraining_dataset") or "—"))
    row("permissive", "yes" if out.get("permissive") else "no")
    row("commercial use", "allowed (royalty-free)" if out.get("commercial_use_allowed") else "not cleared")
    row("copyleft", "yes" if out.get("copyleft") else "no")
    row("research use only", "yes (RUO)" if out.get("research_use_only") else "no")
    row("phone eligible", "yes" if out.get("phone_eligible") else "no")
    actions = out.get("actions") or {}
    if actions:
        say()
        say("  Actions:")
        for k, v in actions.items():
            say(f"    {k:<18} {v}")
    say()
    say(f"  full notice:  python trainox_cli.py models rights {args.model_id} --notice")
    return OK


def cmd_models_formats(args) -> int:
    """Every deployment format this server can export to, with what it needs and whose licence applies."""
    tx = client(args)
    out = tx.export_formats()
    if emit_json(args, out):
        return OK
    say("Deployment formats:")
    say()
    for f in out.get("formats") or []:
        # V104.10 — offered here or not, first: a format that cannot be exported here is refused before any job
        why = f.get("unavailable") or {}
        state = "available" if f.get("available", True) else f"not offered here ({why.get('reason_code') or 'not_offered'})"
        say(f"  {f['format']:<9} {f['label']:<17} {f['suffix']:<10} {state}")
        if why:
            say(f"            {why.get('reason') or ''}")
            say(f"            instead: {why.get('instead') or ''}")
        say(f"            needs on the worker: {', '.join(f.get('requires') or []) or 'nothing extra'}")
        say(f"            {f.get('pip') or ''}")
        say(f"            licence: {f.get('runtime_licence') or ''}")
        say(f"            {f.get('note') or ''}")
        # no extra warning line here: the format's own `note` above already says an engine is built for one card,
        # and a terminal that prints it twice is a terminal nobody reads twice
        say()
    sanity = out.get("sanity") or {}
    row("sanity check", sanity.get("method") or f"up to {sanity.get('images')} pictures, tolerance {sanity.get('tolerance')}")
    row("your model", out.get("model_licence") or "")
    say()
    say("  export one:  python trainox_cli.py models export 66 --format onnx")
    return OK


def cmd_models_exports(args) -> int:
    """The exports of one trained model: each job, its sanity numbers and the file it produced."""
    tx = client(args)
    out = tx.model_exports(int(args.model_id))
    if emit_json(args, out):
        return OK
    rows_ = out.get("exports") or []
    if not rows_:
        say(f"Model #{out.get('artifact_id')} has no exports yet.")
        say(f"  formats:  python trainox_cli.py models formats")
        say(f"  export:   python trainox_cli.py models export {out.get('artifact_id')} --format onnx")
        return OK
    say(f"Exports of model #{out.get('artifact_id')}:")
    say()
    say(f"{'JOB':<7}{'FORMAT':<10}{'STATUS':<12}{'FILE':<9}{'SIZE':<10}{'READY UNTIL':<27}CHECKED AGAINST THE ORIGINAL")
    unverified = False
    for e in rows_:
        sanity = e.get("sanity") or {}
        diff = sanity.get("max_abs_diff")
        if sanity and not sanity.get("checked", True):
            checked = "not on this worker *"
            unverified = True
        elif diff is not None:
            checked = f"yes · largest difference {diff} (allowed {sanity.get('tolerance')})"
        elif sanity:
            checked = "yes · same detections"
        else:
            checked = "—"
        say(f"{str(e.get('job_id') or ''):<7}"
            f"{str(e.get('format') or ''):<10}"
            f"{str(e.get('status') or ''):<12}"
            f"{('#' + str(e['artifact_id'])) if e.get('artifact_id') else '—':<9}"
            f"{human_size(e.get('size_bytes') or 0):<10}"
            f"{('expired - export again' if e.get('expired') else ('no end date' if e.get('no_end_date') else str(e.get('ready_until') or '—')[:25])):<27}"
            f"{checked}")
        if e.get("next_step"):
            say(f"       {e.get('message') or ''} {e.get('next_step')}")
    limits = out.get("limits") or {}
    if limits:
        say()
        say(f"  new exports in the last day: {limits.get('new_today')} of {limits.get('new_per_day')} · "
            f"files are kept {limits.get('file_ttl_hours')} hours")
    if unverified:
        say()
        warn("* the conversion succeeded, but this worker cannot load that format back, so nobody has run it "
             "yet. Test it on the machine it is for before you rely on it.")
    say()
    # V104.10 — this line used to say `download --model <FILE-ID>`, which refuses without -p (it means a model name
    # inside a project); `--model-id` is the id this table prints, and it brings the sidecar along
    say("  download one (with its sidecar):  python trainox_cli.py download --model-id <FILE-ID> -o .")
    return OK


def cmd_models_export(args) -> int:
    """Convert a trained model to a deployment format (a job; costs no credits)."""
    tx = client(args)
    profile = str(getattr(args, "profile", "standard_onnx") or "standard_onnx").strip().lower()
    out = tx.export_model(int(args.model_id), fmt=args.format, imgsz=args.imgsz, half=bool(args.half),
                          opset=args.opset, profile=profile, idempotency_key=_idem(args))
    job = out.get("job") or {}
    should_wait = not bool(getattr(args, "no_wait", False))
    if getattr(args, "wait", False):
        should_wait = True

    if out.get("reused"):
        reused_doc = {
            **out,
            "ok": True,
            "accepted": True,
            "completed": True,
            "timed_out": False,
            "phase": "succeeded",
            "status": "succeeded",
            "waited": False,
        }
        if emit_json(args, reused_doc):
            return OK
        # V102.9.4 — this exact export already exists and has not expired: no job, nothing counted
        say(out.get("message") or "Using the file you exported earlier.")
        say(f"  download it (with its sidecar):  python trainox_cli.py download --model-id {out.get('artifact_id')} -o .")
        return OK

    if not should_wait or not job.get("id"):
        queued_phase = str(job.get("status") or "queued").lower()
        queued_doc = {
            **out,
            "ok": True,
            "accepted": bool(job.get("id")),
            "job_id": job.get("id"),
            "completed": queued_phase == "succeeded",
            "timed_out": False,
            "phase": queued_phase,
            "status": queued_phase,
            "waited": False,
        }
        if emit_json(args, queued_doc):
            return OK
        sanity = out.get("sanity") or {}
        prof_txt = f" ({out.get('profile')})" if out.get("profile") and out.get("profile") != "standard_onnx" else ""
        say(f"Job #{job.get('id')} queued: exporting model #{args.model_id} to {out.get('format')}{prof_txt} — no credits.")
        if out.get("research_use_only"):
            row("notice", "Research Use Only (RUO) — not for clinical diagnosis.")
        row("needs on the worker", ", ".join(out.get("requires_on_worker") or []) or "nothing extra")
        row("runtime licence", out.get("runtime_licence") or "")
        row("your model", out.get("model_licence") or "")
        row("checked with", f"up to {sanity.get('images')} of the model's own pictures, tolerance {sanity.get('tolerance')}")
        if out.get("typical_seconds"):
            row("usually takes", f"about {out.get('typical_seconds')} s once a worker has it")
        say(f"  {out.get('note') or ''}")
        if out.get("ready_for_hours"):
            row("file kept for", f"about {out.get('ready_for_hours')} hours after it is made")
        say(f"  follow it:  python trainox_cli.py wait {job.get('id')}")
        say(f"  then:       python trainox_cli.py models exports {args.model_id}")
        return OK

    jid = int(job["id"])
    init_status = str(job.get("status") or "queued").lower()
    if JSON_MODE:
        # G2.10 (P2-06): Emit accepted job marker on stderr right away so even an outer MCP timeout
        # preserves job_id & phase without polluting stdout JSON.
        accepted_marker = {
            "job_id": jid,
            "phase": init_status,
            "status": init_status,
            "format": out.get("format"),
            "profile": out.get("profile"),
            "job": job,
            "next_action": f"trainox models exports {int(args.model_id)} --json",
        }
        print(f"[accepted_job] {json.dumps(accepted_marker, default=str, ensure_ascii=False)}", file=sys.stderr, flush=True)
    else:
        prof_txt = f" ({out.get('profile')})" if out.get("profile") and out.get("profile") != "standard_onnx" else ""
        say(f"Job #{jid} queued: exporting model #{args.model_id} to {out.get('format')}{prof_txt} — no credits.")
        if out.get("research_use_only"):
            row("notice", "Research Use Only (RUO) — not for clinical diagnosis.")

    wait_timeout = int(getattr(args, "timeout", 0) or 0)
    if wait_timeout <= 0:
        try:
            wait_timeout = int(os.environ.get("TRAINOX_EXPORT_WAIT_TIMEOUT", "0") or 0)
        except ValueError:
            wait_timeout = 0
    try:
        raw_poll = int(os.environ.get("TRAINOX_POLL_SECONDS", "2") or 2)
    except ValueError:
        raw_poll = 2
    export_poll = max(1, min(raw_poll, 5))

    try:
        code = watch(
            tx,
            jid,
            "Export",
            emit_result_json=False,
            poll_seconds=export_poll,
            timeout_seconds=(wait_timeout if wait_timeout > 0 else None),
            reraise_errors=True,
        )
    except (TrainoxError, KeyboardInterrupt) as exc:
        last_snap = getattr(exc, "last_job", None)
        snap_doc: Dict[str, Any] = _jsonable(last_snap) if last_snap is not None else dict(job)
        if last_snap is None:
            try:
                refreshed = tx.job(jid)
                snap_doc = _jsonable(refreshed)
            except Exception:
                pass
        cur_status = str(snap_doc.get("status") or init_status or "running").lower()
        is_done = cur_status == "succeeded"
        cur_phase = "succeeded" if is_done else str(snap_doc.get("phase") or cur_status or "running")
        is_timeout = isinstance(exc, TrainoxError) and str(getattr(exc, "code", "") or "") == Code.TIMED_OUT
        err_code = "export_wait_timed_out" if is_timeout else (
            str(getattr(exc, "code", "") or "poll_interrupted") if isinstance(exc, TrainoxError) else "wait_interrupted"
        )
        err_msg = str(exc) if isinstance(exc, TrainoxError) else f"Stopped waiting for export job #{jid}; it is still {cur_status}."
        next_cmd = f"trainox models exports {int(args.model_id)} --json"
        pending_doc = {
            **out,
            "ok": is_done,
            "accepted": True,
            "job_id": jid,
            "completed": is_done,
            "timed_out": bool(is_timeout),
            "phase": cur_phase,
            "status": cur_status,
            "waited": True,
            "job": snap_doc,
            "export": None,
            "next_action": next_cmd,
            "error": {
                "code": err_code,
                "message": err_msg,
                "hint": f"Export job #{jid} was accepted on the server ({cur_status}). Do not start a duplicate export; check status with `trainox wait {jid} --json` or `{next_cmd}`.",
                "next_action": next_cmd,
                "status": int(getattr(exc, "status", 0) or 0) if isinstance(exc, TrainoxError) else 0,
            },
        }
        if emit_json(args, pending_doc):
            return OK if is_done else (UNREACHABLE if (isinstance(exc, TrainoxError) and exc.code == Code.UNREACHABLE) else FAILED)
        say(f"Export job #{jid} was accepted and is still {cur_status}.")
        say(f"  follow it:  python trainox_cli.py wait {jid}")
        say(f"  check it:   python trainox_cli.py models exports {int(args.model_id)}")
        return OK if is_done else FAILED

    try:
        final_job = tx.job(jid)
        final_status = str(final_job.status or ("succeeded" if code == OK else "failed")).lower()
        final_job_doc = _jsonable(final_job)
    except Exception:
        final_status = "succeeded" if code == OK else ("canceled" if code == CANCELED else "failed")
        final_job_doc = dict(job)
        final_job_doc["status"] = final_status
    matched_export = None
    if final_status == "succeeded":
        try:
            exp_rows = (tx.model_exports(int(args.model_id)) or {}).get("exports") or []
            for row_item in exp_rows:
                if int((row_item or {}).get("job_id") or 0) == jid:
                    matched_export = row_item
                    break
        except Exception:
            matched_export = None
    final_doc = {
        **out,
        "ok": code == OK,
        "accepted": True,
        "job_id": jid,
        "completed": final_status == "succeeded",
        "timed_out": False,
        "phase": final_status,
        "status": final_status,
        "waited": True,
        "job": final_job_doc,
        "export": matched_export,
    }
    if matched_export and matched_export.get("artifact_id"):
        final_doc["artifact_id"] = matched_export["artifact_id"]
    if emit_json(args, final_doc):
        return code
    if code == OK and matched_export and matched_export.get("artifact_id"):
        say(f"  download it (with its sidecar):  python trainox_cli.py download --model-id {matched_export['artifact_id']} -o .")
    return code


# --------------------------------------------------------------------------------------------------------
# V102 P5 — several people read the same pictures blind, then the disagreement is measured
def _progress_bar(done: int, total: int) -> str:
    total = max(total, 1)
    filled = round(10 * done / total)
    return "#" * filled + "." * (10 - filled)


def cmd_images_set_class(args) -> int:
    """One class per picture (classification): set it, or clear it with --none."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    if args.none:
        out = tx.set_image_class(int(args.image_id), None)
    else:
        if not args.cls:
            warn("say the class (--class NAME|ID) or --none to clear")
            return BAD_USAGE
        cls = tx.resolve_class(pid, args.cls)
        out = tx.set_image_class(int(args.image_id), int(cls["id"]))
    if emit_json(args, out):
        return OK
    row("picture", out["image"])
    row("class", out.get("class_name") or "— (cleared)")
    return OK


# ---- V102 P8 — the measured curves, the threshold picker and the error doors ----

def cmd_models_eval(args) -> int:
    """The deep evaluation of one model: per-class AP / ROC-AUC / ECE, the F1-optimal suggestion, what is stored."""
    tx = client(args)
    out = tx.evaluation(int(args.model_id))
    if getattr(args, "thresholds", False):
        th = tx.model_thresholds(int(args.model_id))
        if emit_json(args, th):
            return OK
    if emit_json(args, out):
        return OK
    v1 = out.get("v1") or {}
    curves = v1.get("curves") or {}
    meta = v1.get("curves_meta") or {}
    if not curves:
        say(f"Model #{args.model_id} carries no measured curves.")
        say("  Curves are measured at training's test evaluation — models trained before this platform "
            "version, or with no labelled test split, have none.")
        return FAILED
    say(f"Curves of model #{args.model_id} — measured on {meta.get('images', '?')} test pictures"
        + (" (capped)" if meta.get("capped") else "") + ":")
    rel = v1.get("curves_reliability") or {}
    if rel and not rel.get("reliable"):   # V109 A — the server's minimum, never a number written here
        warn(f"{rel.get('warning')} (measured on {rel.get('test_pictures', '?')} test pictures; "
             f"this server asks for at least {rel.get('min_test_pictures')})")
    no_objects = set(rel.get("classes_without_test_objects") or [])
    say()
    say(f"{'CLASS':<20}{'AP':<8}{'ROC-AUC':<9}{'ECE':<7}{'OBJECTS':<9}{'SUGGESTED (F1)':<17}STORED")
    stored = v1.get("thresholds") or {}
    for name in sorted(curves):
        c = curves[name] or {}
        sug = {} if name in no_objects else (c.get("suggested") or {})   # V109 A — no test objects: no suggestion
        roc = c.get("roc") or {}
        say(f"{name[:19]:<20}"
            f"{str(c.get('ap') if c.get('ap') is not None else '—'):<8}"
            f"{str(roc.get('auc') if roc.get('auc') is not None else '—'):<9}"
            f"{str(c.get('ece') if c.get('ece') is not None else '—'):<7}"
            f"{str((c.get('pr') or {}).get('n_gt', '—')):<9}"
            f"{(str(sug.get('threshold')) + ' (' + str(sug.get('f1')) + ')') if sug else '—':<17}"
            f"{stored.get(name, '—')}")
    say()
    say(str(v1.get("threshold_rule") or ""))
    say("  store one:  python trainox_cli.py models thresholds-set "
        f"{args.model_id} --suggested   (or --set <class>=0.4)")
    return OK


def cmd_models_thresholds(args) -> int:
    """The per-class thresholds Predict applies for one model: stored + suggested."""
    tx = client(args)
    out = tx.model_thresholds(int(args.model_id))
    if emit_json(args, out):
        return OK
    if not out.get("has_curves"):
        say(f"Model #{args.model_id} carries no measured curves, so there is nothing to suggest.")
    rel = out.get("reliability") or {}
    if rel and not rel.get("reliable"):   # V109 A
        warn(f"{rel.get('warning')} (measured on {rel.get('test_pictures', '?')} test pictures; "
             f"this server asks for at least {rel.get('min_test_pictures')})")
    if rel.get("classes_without_test_objects"):
        row("no test objects", ", ".join(rel["classes_without_test_objects"]) + " — no suggested threshold")
    row("stored", json.dumps(out.get("stored")) if out.get("stored") else "— (Predict uses the request's conf alone)")
    row("suggested", json.dumps(out.get("suggested")) if out.get("suggested") else "—")
    say(str(out.get("rule") or ""))
    return OK


def cmd_models_thresholds_set(args) -> int:
    """Store per-class thresholds on a model (Predict and /detect/ apply them), apply the suggestions, or clear."""
    tx = client(args)
    if getattr(args, "suggested", False):
        out = tx.set_model_thresholds(int(args.model_id), apply_suggested=True)
    elif getattr(args, "clear", False):
        out = tx.set_model_thresholds(int(args.model_id), clear=True)
    else:
        wanted: dict = {}
        for pair in (getattr(args, "pairs", None) or []):
            if "=" not in pair:
                warn(f"--set wants <class>=<0-1>, got {pair!r}")
                return BAD_USAGE
            name, _, val = pair.partition("=")
            try:
                wanted[name.strip()] = float(val)
            except ValueError:
                warn(f"--set wants a number after '=', got {pair!r}")
                return BAD_USAGE
        if not wanted:
            warn("say what to store: --set <class>=<0-1> (repeatable), --suggested, or --clear")
            return BAD_USAGE
        out = tx.set_model_thresholds(int(args.model_id), wanted)
    if emit_json(args, out):
        return OK
    row("stored", json.dumps(out.get("stored")) if out.get("stored") else "— (cleared)")
    say(str(out.get("note") or ""))
    return OK


def cmd_models_errors(args) -> int:
    """The pictures one model got wrong (fp | fn | loc), opened as a saved list in the gallery."""
    tx = client(args)
    out = tx.open_model_errors(int(args.model_id), args.cls, args.kind)
    if emit_json(args, out):
        return OK
    row("pictures", out.get("images"))
    row("label", out.get("label"))
    row("filter token", out.get("token"))
    row("open", out.get("app_link"))
    say(str(out.get("note") or ""))
    return OK


def cmd_project_runs_on(args) -> int:
    """Where this project's GPU work runs; --set pins it (owner only, binds at lease time)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.set_runs_on(project["id"], args.set) if args.set else tx.runs_on(project["id"])
    if emit_json(args, out):
        return OK
    w = out.get("worker") or {}
    row("runs on", "your own workers" if out.get("pinned") else "the platform fleet")
    row("your machines", w.get("sentence") or "")
    if out.get("own_worker_meaning"):
        row("what that means", out["own_worker_meaning"])
    if out.get("warning"):
        warn(out["warning"])
    say(str(out.get("note") or ""))
    if out.get("medical"):
        say("Medical data should only run on workers the owner controls.")
    _say_contact(out)
    return OK


# ---- V102 P10 — connected data sources (a bucket, a PACS), read-only ----

def _source_secrets(kind: str) -> dict:
    """Secrets come from the ENVIRONMENT (or an interactive prompt), NEVER from argv: a command line is
    visible in `ps` and lands in the shell history — the worker-token lesson, applied again."""
    import getpass

    out: dict = {}
    if kind == "s3":
        access = os.environ.get("TRAINOX_SOURCE_ACCESS_KEY", "")
        secret = os.environ.get("TRAINOX_SOURCE_SECRET_KEY", "")
        if (not access or not secret) and sys.stdin.isatty():
            access = access or input("read-only access key: ").strip()
            secret = secret or getpass.getpass("read-only secret key (not shown): ").strip()
        if not access or not secret:
            warn("Set TRAINOX_SOURCE_ACCESS_KEY and TRAINOX_SOURCE_SECRET_KEY in the environment "
                 "(never on the command line) and run this again.")
            raise SystemExit(BAD_USAGE)
        out = {"access_key": access, "secret_key": secret}
    else:
        auth = os.environ.get("TRAINOX_SOURCE_AUTHORIZATION", "")
        if not auth and sys.stdin.isatty():
            auth = getpass.getpass("Authorization header value (empty for an open server): ").strip()
        if auth:
            out = {"authorization": auth}
    return out


def cmd_source_list(args) -> int:
    """This project's connected sources — hints only, never a secret."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.data_sources(project["id"])
    if emit_json(args, out):
        return OK
    rows_ = out.get("sources") or []
    if not rows_:
        say("No connected sources.")
        say(f"  connect one:  python trainox_cli.py source add \"my bucket\" -p \"{args.project}\" --kind s3 "
            f"--endpoint https://s3… --bucket NAME --prefix scans/")
        return OK
    say(f"{'ID':<5}{'KIND':<10}{'NAME':<22}{'STATE':<10}{'LAST CHECKED':<22}WHERE")
    for r in rows_:
        cfg = r.get("config") or {}
        where = cfg.get("bucket") and f"{cfg['bucket']}/{cfg.get('prefix') or ''}" or cfg.get("base_url") or ""
        say(f"{r['id']:<5}{r['kind']:<10}{(r['name'] or '')[:21]:<22}"
            f"{'revoked' if r.get('revoked') else 'active':<10}"
            f"{(r.get('last_checked_at') or '—')[:19]:<22}{where}")
    return OK


def cmd_source_add(args) -> int:
    """Connect a source. The secret comes from the environment, is sealed at rest, and is never shown again."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    kind = args.kind
    if kind == "s3":
        config = {"endpoint": args.endpoint, "bucket": args.bucket, "prefix": args.prefix,
                  "region": args.region}
    else:
        config = {"base_url": args.pacs_url}
    creds = _source_secrets(kind)
    out = tx.create_data_source(project["id"], kind=kind, name=args.name, config=config, credentials=creds)
    if emit_json(args, out):
        return OK
    s = out.get("source") or {}
    say(f"Connected source #{s.get('id')} ({s.get('kind')}) — {out.get('note', '')}")
    say(f"  test it:  python trainox_cli.py source test {s.get('id')} -p \"{args.project}\"")
    return OK


def cmd_source_test(args) -> int:
    """One real read-only call: can Trainox see it, and what did it find?"""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.test_data_source(project["id"], int(args.source_id))
    if emit_json(args, out):
        return OK
    say(out.get("message") or "Reachable.")
    return OK


def cmd_source_browse(args) -> int:
    """What the source holds: bucket objects under the prefix, or a PACS's studies / one study's series."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    params: dict = {}
    for k in ("under", "after", "study", "modality", "date"):
        v = getattr(args, k, "")
        if v:
            params[k] = v
    if args.limit:
        params["limit"] = args.limit
    out = tx.browse_data_source(project["id"], int(args.source_id), **params)
    if emit_json(args, out):
        return OK
    if "objects" in out:
        say(f"{out['bucket']}/{out.get('prefix') or ''} — {len(out['objects'])} object(s)"
            + (" (more exist: page with --after)" if out.get("truncated") else "") + ":")
        for o in out["objects"]:
            say(f"  {human_size(o['size_bytes']):<10}{o['key']}")
    elif "series" in out:
        say(f"Series of study …{(out.get('study_uid') or '')[-16:]}:")
        for s in out["series"]:
            say(f"  {s['series_uid']}  {s.get('modality') or '':<4} {s.get('instance_count') or '?':>5} instance(s)  {s.get('description') or ''}")
    else:
        say(f"{len(out.get('studies') or [])} stud(ies):")
        for s in out.get("studies") or []:
            say(f"  {s['study_uid']}  {s.get('date') or '':<10} {','.join(s.get('modalities') or []):<8} "
                f"{s.get('series_count') or '?'} series")
    return OK


def cmd_source_recheck(args) -> int:
    """What is NEW since the last look (this look is remembered)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.recheck_data_source(project["id"], int(args.source_id))
    if emit_json(args, out):
        return OK
    say(out.get("message") or "")
    for k in (out.get("new") or [])[:20]:
        say(f"  new: {k}")
    if (out.get("new_count") or 0) > 20:
        say(f"  … and {out['new_count'] - 20} more (--json for all)")
    say(out.get("note") or "")
    return OK


def cmd_source_import(args) -> int:
    """Fetch a selection and hand it to the existing importer (a job with steps; the import follows in Activity)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    ds_arg = str(getattr(args, "dataset", "") or "").strip()
    ds = _pick_dataset(tx, project, ds_arg) if ds_arg else None
    out = tx.import_from_source(
        project["id"], int(args.source_id), dataset_id=(ds["id"] if ds else None),
        keys=list(args.keys or []) or None, study_uid=args.study or "", series_uid=args.series or "",
        import_as=str(getattr(args, "import_as", "auto") or "auto"),
        auto_release=bool(getattr(args, "auto_release", False)),
        confirm_deidentified=bool(getattr(args, "confirm_deidentified", False)),
        idempotency_key=getattr(args, "idempotency_key", "") or None)
    if emit_json(args, out):
        return OK
    job = out.get("job") or {}
    say(f"Fetch job #{job.get('id')} queued — {out.get('note', '')}")
    say(f"  follow it:  python trainox_cli.py status --job {job.get('id')} -f")
    return OK


def cmd_source_revoke(args) -> int:
    """Cut a source off; the row and its import history stay."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    out = tx.revoke_data_source(project["id"], int(args.source_id))
    if emit_json(args, out):
        return OK
    say(out.get("note") or "Revoked.")
    return OK


def cmd_readers_sets(args) -> int:
    """This project's reader sets."""
    if not getattr(args, "project", ""):
        warn("say which project: readers -p NAME")
        return BAD_USAGE
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.reader_sets(pid)
    if emit_json(args, out):
        return OK
    rows = out.get("sets") or []
    if not rows:
        say("No reader sets.")
        say()
        say(f"  make one:  python trainox_cli.py readers create -p \"{args.project}\" --name \"study 1\" "
            f"--dataset train --reader 12 --reader 15")
        return OK
    say(f"{'ID':<6}{'NAME':<24}{'STATUS':<9}{'PICTURES':<10}{'READERS':<9}PROGRESS")
    for s in rows:
        done = sum(a["done"] for a in s.get("readers") or [])
        total = s["images"] * max(1, len(s.get("readers") or []))
        say(f"{s['id']:<6}{str(s['name'])[:22]:<24}{s['status']:<9}{s['images']:<10}"
            f"{len(s.get('readers') or []):<9}{_progress_bar(done, total)} {done}/{total}")
    say()
    say("  Readers label the same pictures without seeing each other; the report measures the disagreement.")
    return OK


def cmd_readers_create(args) -> int:
    """Create a reader set: 2-5 members read the same pictures blind."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    pid = project["id"]
    ds = _pick_dataset(tx, project, args.dataset)
    image_ids = None
    if args.images:
        try:
            image_ids = [int(i) for i in str(args.images).split(",") if i.strip()]
        except ValueError:
            warn("--images is a comma list of picture ids")
            return BAD_USAGE
    out = tx.create_reader_set(pid, args.name, ds["id"], [int(r) for r in args.reader],
                               image_ids=image_ids, count=args.count)
    if emit_json(args, out):
        return OK
    row("set", f"#{out['id']} {out['name']!r} — {out['images']} pictures, {len(out['readers'])} readers")
    for a in out.get("readers") or []:
        row(f"reader {a['position']}", a["reader"] or f"user (assignment {a['id']})")
    say()
    say(f"  each reader starts with:  python trainox_cli.py readers open {out['id']} -p \"{args.project}\"")
    say(f"  when everyone is done:    python trainox_cli.py readers close {out['id']} -p \"{args.project}\"")
    return OK


def cmd_readers_show(args) -> int:
    """One set: status and per-reader progress."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.reader_set(pid, int(args.set_id))
    if emit_json(args, out):
        return OK
    row("set", f"#{out['id']} {out['name']!r} ({out['status']})")
    row("pictures", out["images"])
    if out.get("research_use_only"):
        row("terms", "research use only — each reader accepts them before labelling")
    for a in out.get("readers") or []:
        state = "" if not a.get("consent_required") else (" · consented" if a.get("consented") else " · consent pending")
        say(f"  reader {a['position']:<3}{str(a['reader'])[:20]:<22}"
            f"{_progress_bar(a['done'], a['total'])} {a['done']}/{a['total']}{state}")
    if out.get("adjudicated"):
        row("adjudicated", out["adjudicated"])
    say()
    if out["status"] == "open":
        say(f"  close it:  python trainox_cli.py readers close {out['id']} -p \"{args.project}\"")
    else:
        say(f"  report:    python trainox_cli.py readers report {out['id']} -p \"{args.project}\"")
    return OK


def cmd_readers_open(args) -> int:
    """My way into a set: the studio link and my assignment id."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.open_reader_set(pid, int(args.set_id))
    if emit_json(args, out):
        return OK
    a = out.get("assignment") or {}
    row("you are", f"reader {a.get('position')} — assignment {a.get('id')}")
    row("progress", f"{a.get('done')}/{a.get('total')} pictures done")
    row("studio", out.get("app_link") or "")
    if out.get("consent_needed"):
        say()
        for line in a.get("terms") or []:
            say(f"  · {line}")
        say(f"  accept them:  python trainox_cli.py readers consent {a.get('id')} -p \"{args.project}\"")
    return OK


def cmd_readers_close(args) -> int:
    """End the blind phase: labels freeze, the report becomes readable."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.close_reader_set(pid, int(args.set_id))
    if emit_json(args, out):
        return OK
    row("set", f"#{out['id']} {out['name']!r} is now {out['status']}")
    say(f"  the report:  python trainox_cli.py readers report {out['id']} -p \"{args.project}\"")
    return OK


def cmd_readers_report(args) -> int:
    """The agreement report, or --csv FILE for the ranking as CSV."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    if args.csv:
        saved = tx.reader_report_csv(pid, int(args.set_id), args.csv)
        if emit_json(args, saved):
            return OK
        row("saved", f"{saved['saved_to']} ({saved['bytes']} bytes)")
        return OK
    out = tx.reader_report(pid, int(args.set_id))
    if emit_json(args, out):
        return OK
    if out.get("ruo"):
        say(f"  {out['ruo']}")
        say()
    k = out.get("headline_kappa")
    row("agreement", f"kappa {k if k is not None else 'not measurable'} — {out.get('headline_words')}")
    for name, line in (out.get("formulas") or {}).items():
        row(name, line)
    names = out.get("reader_names") or {}
    say()
    say("  per pair:")
    for pair, d in (out.get("pairs") or {}).items():
        p1, p2 = pair.split("-", 1)
        say(f"    {names.get(p1, p1)} vs {names.get(p2, p2)}: "
            f"F1 {d.get('detection_f1') if d.get('detection_f1') is not None else '—'}, "
            f"matched IoU {d.get('mean_matched_iou') if d.get('mean_matched_iou') is not None else '—'}, "
            f"Dice {d.get('mean_dice') if d.get('mean_dice') is not None else '—'} "
            f"({d.get('matched_pairs')} matched, {d.get('unmatched_boxes')} unmatched)")
    rows = out.get("disagreements") or []
    say()
    if not rows:
        say("  No disagreements — nothing to adjudicate.")
        return OK
    say(f"  {len(rows)} disagreement(s), worst first:")
    for r in rows[:15]:
        mark = "resolved" if r.get("adjudicated") else "open"
        say(f"    picture {r['image_id']:<8} disagreement {r['disagreement']:<8} {mark}")
    if len(rows) > 15:
        say(f"    … and {len(rows) - 15} more (--json has them all)")
    say()
    say(f"  resolve one:  python trainox_cli.py readers adjudicate {args.set_id} -p \"{args.project}\" "
        f"--image {rows[0]['image_id']} --from-reader 1")
    return OK


def cmd_readers_mine(args) -> int:
    """My seats in this project."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.my_reader_assignments(pid)
    if emit_json(args, out):
        return OK
    rows = out.get("assignments") or []
    if not rows:
        say("No seats — nobody has named you a reader in this project.")
        return OK
    for a in rows:
        s = a.get("set") or {}
        state = "" if not a.get("consent_required") else (" · consented" if a.get("consented") else " · CONSENT PENDING")
        say(f"  assignment {a['id']:<6} set #{s.get('id')} {str(s.get('name'))[:20]:<22} ({s.get('status')}) "
            f"{_progress_bar(a['done'], a['total'])} {a['done']}/{a['total']}{state}")
    return OK


def cmd_readers_consent(args) -> int:
    """Accept the research-use terms for my seat."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.reader_consent(pid, int(args.assignment_id))
    if emit_json(args, out):
        return OK
    row("consented", out.get("consent_at") or "yes")
    return OK


def cmd_readers_done(args) -> int:
    """Tick (or --undo) one picture as finished on my seat."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.reader_done(pid, int(args.assignment_id), int(args.image), done=not args.undo)
    if emit_json(args, out):
        return OK
    p = out.get("progress") or {}
    row("picture", f"{out['image_id']} — {'done' if out['done'] else 'not done'}")
    row("progress", f"{p.get('done')}/{p.get('total')}")
    return OK


def cmd_readers_mark(args) -> int:
    """One blind box on my seat (training and export never see it)."""
    box, why = _box_arg(args.box)
    if why:
        warn(why)
        return BAD_USAGE
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    cls = tx.resolve_class(pid, args.cls)
    out = tx.add_reader_label(int(args.assignment_id), int(args.image), int(cls["id"]),
                              box["x_center"], box["y_center"], box["width"], box["height"])
    if emit_json(args, out):
        return OK
    row("saved", f"reader label #{out['id']} on picture {out['image']} ({cls.get('name')})")
    return OK


def cmd_readers_unmark(args) -> int:
    """Remove one of my blind boxes."""
    tx = client(args)
    tx.resolve_project(args.project)   # membership check; the label's own seat scopes the delete
    out = tx.delete_reader_label(int(args.label_id))
    if emit_json(args, out):
        return OK
    row("removed", f"reader label #{out['deleted']}")
    return OK


def cmd_readers_labels(args) -> int:
    """My blind labels on one seat (optionally one picture)."""
    tx = client(args)
    tx.resolve_project(args.project)   # membership check; the seat itself scopes the read
    out = tx.reader_labels(int(args.assignment_id),
                           image_id=int(args.image) if args.image else None)
    if emit_json(args, out):
        return OK
    if not out:
        say("No labels on this seat yet.")
        return OK
    say(f"{'ID':<8}{'PICTURE':<10}{'CLASS':<8}BOX")
    for l in out:
        say(f"{l['id']:<8}{l['image']:<10}{l['label']:<8}"
            f"{l['x_center']:.3f},{l['y_center']:.3f},{l['width']:.3f},{l['height']:.3f}")
    return OK


def cmd_readers_image(args) -> int:
    """One picture of a closed set: every reader's boxes side by side (what adjudication looks at)."""
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.reader_set_image(pid, int(args.set_id), int(args.image))
    if emit_json(args, out):
        return OK
    row("picture", out["image_id"])
    for pos, block in sorted((out.get("readers") or {}).items()):
        say(f"  reader {pos} ({block.get('reader')}): {len(block.get('labels') or [])} label(s)")
        for l in block.get("labels") or []:
            say(f"    class {l['label']}  {l['x_center']:.3f},{l['y_center']:.3f},"
                f"{l['width']:.3f},{l['height']:.3f}")
    gold = out.get("gold") or []
    say(f"  gold: {len(gold)} label(s)" + (" — not adjudicated yet" if not out.get("adjudicated") else ""))
    return OK


def cmd_readers_adjudicate(args) -> int:
    """Resolve one picture: a reader's labels become the gold, or --waive."""
    if not args.waive and args.from_reader is None:
        warn("say whose reading becomes gold (--from-reader N) or --waive")
        return BAD_USAGE
    tx = client(args)
    pid = tx.resolve_project(args.project)["id"]
    out = tx.reader_adjudicate(pid, int(args.set_id), int(args.image),
                               from_reader=args.from_reader, waive=bool(args.waive))
    if emit_json(args, out):
        return OK
    if out.get("waived"):
        row("picture", f"{out['image_id']} — waived (no gold written)")
    else:
        row("picture", f"{out['image_id']} — {out['gold_labels']} gold label(s) written")
    row("left", f"{out['disagreements_left']} disagreement(s); the set is {out['status']}")
    return OK


def cmd_readers_promote(args) -> int:
    """Move the set's gold pictures into a split (the held-out confirm applies)."""
    tx = client(args)
    project = tx.resolve_project(args.project)
    pid = project["id"]
    ds = _pick_dataset(tx, project, args.dataset)
    try:
        out = tx.reader_promote_test(pid, int(args.set_id), ds["id"], confirm=bool(args.confirm))
    except TrainoxError as exc:
        body = exc.detail if isinstance(exc.detail, dict) else {}
        if body.get("code") == "heldout_move_confirm" or body.get("confirm_required"):
            if emit_json(args, body):
                return BAD_USAGE
            say(f"  {body.get('title') or exc.message}")
            text = body.get("body") or body.get("detail") or ""
            for line in (text if isinstance(text, list) else [text]):   # the dialog body is a list of sentences
                say(f"  {line}")
            say()
            say(f"  go ahead:  python trainox_cli.py readers promote-test {args.set_id} -p \"{args.project}\" "
                f"--dataset \"{args.dataset}\" --confirm")
            return BAD_USAGE
        raise
    if emit_json(args, out):
        return OK
    row("moved", f"{out['moved']} picture(s) into dataset {out['target_dataset']}")
    say(f"  {out.get('note') or ''}")
    return OK


V102_VERBS = [
    # (noun, verb, function, help, [(flags, kwargs)...], scope, example)
    # V102 P5 — several people read the same pictures blind; the disagreement is measured
    ("readers", "sets", cmd_readers_sets, "this project's reader sets (also the bare `readers`)",
     [("project", {})], "read", "python trainox_cli.py readers -p mri"),
    ("readers", "create", cmd_readers_create, "2-5 members read the same pictures without seeing each other",
     [("project", {}),
      (["--name"], {"required": True, "metavar": "NAME"}),
      (["--dataset"], {"required": True, "metavar": "NAME|ID", "help": "where the pictures come from"}),
      (["--reader"], {"action": "append", "required": True, "metavar": "USER_ID",
                      "help": "a member's user id; repeat it, 2-5 readers"}),
      (["--images"], {"default": "", "metavar": "ID,ID", "help": "exactly these pictures"}),
      (["--count"], {"type": int, "default": None, "metavar": "N", "help": "a random sample instead"})],
     "write", "python trainox_cli.py readers create -p mri --name \"study 1\" --dataset train --reader 12 --reader 15"),
    ("readers", "show", cmd_readers_show, "one set: status and per-reader progress",
     [(["set_id"], {"metavar": "SET"}), ("project", {})],
     "read", "python trainox_cli.py readers show 3 -p mri"),
    ("readers", "open", cmd_readers_open, "my way in: the studio link and my assignment id",
     [(["set_id"], {"metavar": "SET"}), ("project", {})],
     "write", "python trainox_cli.py readers open 3 -p mri"),
    ("readers", "close", cmd_readers_close, "end the blind phase: labels freeze, the report opens",
     [(["set_id"], {"metavar": "SET"}), ("project", {})],
     "write", "python trainox_cli.py readers close 3 -p mri"),
    ("readers", "report", cmd_readers_report, "the agreement report (kappa, per-pair stats, disagreements)",
     [(["set_id"], {"metavar": "SET"}), ("project", {}),
      (["--csv"], {"default": "", "metavar": "FILE", "help": "save the ranking as CSV instead"})],
     "read", "python trainox_cli.py readers report 3 -p mri"),
    ("readers", "mine", cmd_readers_mine, "my seats in this project",
     [("project", {})], "read", "python trainox_cli.py readers mine -p mri"),
    ("readers", "consent", cmd_readers_consent, "accept the research-use terms for my seat",
     [(["assignment_id"], {"metavar": "ASSIGNMENT"}), ("project", {})],
     "write", "python trainox_cli.py readers consent 7 -p mri"),
    ("readers", "done", cmd_readers_done, "tick one picture as finished on my seat",
     [(["assignment_id"], {"metavar": "ASSIGNMENT"}), ("project", {}),
      (["--image"], {"type": int, "required": True, "metavar": "ID"}),
      (["--undo"], {"action": "store_true", "help": "untick it"})],
     "write", "python trainox_cli.py readers done 7 -p mri --image 410"),
    ("readers", "mark", cmd_readers_mark, "one blind box on my seat",
     [(["assignment_id"], {"metavar": "ASSIGNMENT"}), ("project", {}),
      (["--image"], {"type": int, "required": True, "metavar": "ID"}),
      (["--class"], {"dest": "cls", "required": True, "metavar": "NAME|ID"}),
      (["--box"], {"required": True, "metavar": "cx,cy,w,h", "help": "normalised, the order a YOLO line uses"})],
     "write", "python trainox_cli.py readers mark 7 -p mri --image 410 --class lesion --box 0.4,0.5,0.2,0.3"),
    ("readers", "unmark", cmd_readers_unmark, "remove one of my blind boxes",
     [(["label_id"], {"metavar": "LABEL"}), ("project", {})],
     "write", "python trainox_cli.py readers unmark 91 -p mri"),
    ("readers", "labels", cmd_readers_labels, "my blind labels on one seat",
     [(["assignment_id"], {"metavar": "ASSIGNMENT"}), ("project", {}),
      (["--image"], {"type": int, "default": None, "metavar": "ID"})],
     "read", "python trainox_cli.py readers labels 7 -p mri"),
    ("readers", "image", cmd_readers_image, "one picture of a closed set: every reader's boxes side by side",
     [(["set_id"], {"metavar": "SET"}), ("project", {}),
      (["--image"], {"type": int, "required": True, "metavar": "ID"})],
     "read", "python trainox_cli.py readers image 3 -p mri --image 410"),
    ("readers", "adjudicate", cmd_readers_adjudicate, "a reader's labels become the picture's gold, or --waive",
     [(["set_id"], {"metavar": "SET"}), ("project", {}),
      (["--image"], {"type": int, "required": True, "metavar": "ID"}),
      (["--from-reader"], {"dest": "from_reader", "type": int, "default": None, "metavar": "N"}),
      (["--waive"], {"action": "store_true", "help": "no gold needed for this picture"})],
     "write", "python trainox_cli.py readers adjudicate 3 -p mri --image 410 --from-reader 1"),
    ("readers", "promote-test", cmd_readers_promote, "move the gold pictures into a split (held-out confirm applies)",
     [(["set_id"], {"metavar": "SET"}), ("project", {}),
      (["--dataset"], {"required": True, "metavar": "NAME|ID"}),
      (["--confirm"], {"action": "store_true"})],
     "write", "python trainox_cli.py readers promote-test 3 -p mri --dataset test --confirm"),
    # V102 P7.2 — one class per picture (the classify studio's click, from a terminal)
    ("images", "set-class", cmd_images_set_class, "set (or clear) the picture's ONE class for classification",
     [(["image_id"], {"metavar": "IMAGE"}), ("project", {}),
      (["--class"], {"dest": "cls", "default": "", "metavar": "NAME|ID"}),
      (["--none"], {"action": "store_true", "help": "clear it"})],
     "write", "python trainox_cli.py images set-class 410 -p shapes --class circle"),
    # V102 P13 — labelling a clip: the same object through its frames
    ("video", "import", cmd_video_import, "sample a video into frames — any project, no consent step",
     [(["source"], {"metavar": "FILE"}), ("project", {}),
      (["--dataset"], {"default": "", "metavar": "NAME", "help": "dataset name, id or split (default: train)"}),
      (["--stride-s"], {"dest": "stride_s", "type": float, "default": None, "metavar": "SECONDS",
                        "help": "keep one frame every N seconds (default 1.0)"}),
      (["--every-n"], {"dest": "every_n", "type": int, "default": None, "metavar": "N",
                       "help": "keep every Nth frame instead of a time stride"}),
      (["--max-frames"], {"dest": "max_frames", "type": int, "default": None, "metavar": "N"}),
      (["--auto-release"], {"dest": "auto_release", "action": "store_true",
                            "help": "put the frames in the dataset without the report step"}),
      (["--wait"], {"action": "store_true", "help": "watch until it ends"}),
      (["--idempotency-key"], {"default": "", "metavar": "KEY"})],
     "write", "python trainox_cli.py video import clip.mp4 -p site --every-n 5 --wait"),
    ("video", "tracks", cmd_video_tracks, "every object tracked through one clip",
     [(["series_id"], {"metavar": "CLIP"}), ("project", {})],
     "read", "python trainox_cli.py video tracks 7 -p site"),
    ("video", "draw", cmd_video_draw, "draw one object on one frame (a keyframe)",
     [(["series_id"], {"metavar": "CLIP"}), ("project", {}),
      (["--frame"], {"type": int, "default": None, "metavar": "N", "help": "its number in the clip"}),
      (["--image"], {"type": int, "default": None, "metavar": "ID", "help": "or the picture's id"}),
      (["--class"], {"dest": "cls", "required": True, "metavar": "NAME|ID"}),
      (["--box"], {"required": True, "metavar": "cx,cy,w,h", "help": "normalised, the order a YOLO line uses"}),
      (["--track"], {"type": int, "default": None, "metavar": "N",
                     "help": "the object this is; leave it out for a new one"})],
     "write", "python trainox_cli.py video draw 7 -p site --frame 0 --class van --box 0.4,0.5,0.2,0.3"),
    ("video", "fill", cmd_video_fill, "fill the frames between a track's keyframes (every one a marked guess)",
     [(["series_id"], {"metavar": "CLIP"}), ("project", {}),
      (["--track"], {"type": int, "required": True, "metavar": "N"})],
     "write", "python trainox_cli.py video fill 7 -p site --track 1"),
    ("video", "untrack", cmd_video_untrack, "remove a track, or only the boxes nobody drew",
     [(["series_id"], {"metavar": "CLIP"}), ("project", {}),
      (["--track"], {"type": int, "required": True, "metavar": "N"}),
      (["--guesses-only"], {"dest": "guesses_only", "action": "store_true",
                            "help": "keep what you drew, throw away the straight line"})],
     "write", "python trainox_cli.py video untrack 7 -p site --track 1 --guesses-only"),
    ("video", "predicted", cmd_video_predicted,
     "what a finished video prediction saw: objects across frames, counts over time",
     [(["job_id"], {"metavar": "JOB"}),
      (["--iou"], {"type": float, "default": None, "metavar": "0-1",
                   "help": "how much two boxes must overlap to be the same object (default 0.3)"}),
      (["--skip"], {"type": int, "default": None, "metavar": "N",
                    "help": "how many frames an object may be missed on and still be the same (default 2)"})],
     "read", "python trainox_cli.py video predicted 702"),
    ("video", "export", cmd_video_export, "per-frame YOLO + a tracks JSON, as a zip",
     [(["series_id"], {"metavar": "CLIP"}), ("project", {}),
      (["-o", "--out"], {"default": "tracks.zip", "metavar": "FILE"}),
      (["--no-guesses"], {"dest": "no_guesses", "action": "store_true",
                          "help": "leave the interpolated boxes out of the YOLO files"})],
     "read", "python trainox_cli.py video export 7 -p site -o tracks.zip"),
    # V102 P12 — the tokens a worker reserved for this account runs with (browser-session only; never API keys)
    ("worker", "tokens", cmd_worker_tokens, "the machines allowed to take this account's jobs (browser session only)",
     [], "browser", "python trainox_cli.py worker tokens"),
    ("worker", "token-create", cmd_worker_token_create,
     "STAFF ONLY (browser session only): mint the key a dedicated worker runs with for one account",
     [(["name"], {"metavar": "NAME"}),
      (["--for-user"], {"dest": "for_user", "default": "", "metavar": "ID_OR_EMAIL",
                        "help": "the account the worker serves (required)"}),
      (["--worker-id"], {"dest": "worker_id", "default": "", "metavar": "ID",
                         "help": "bind it to one worker_id and its two side lanes (required)"}),
      (["--tier"], {"default": "", "choices": ["small", "medium", "large"],
                    "help": "a label only: a rough size, and it changes nothing about scheduling"})],
     "browser", "python trainox_cli.py worker token-create \"the ward machine\" --for-user 42 --worker-id ded-42-a"),
    ("worker", "token-revoke", cmd_worker_token_revoke,
     "stop a token now (browser session only; the worker holding it is refused on its next frame)",
     [(["token_id"], {"metavar": "ID"})],
     "browser", "python trainox_cli.py worker token-revoke 3"),
    ("worker", "doctor", cmd_worker_doctor, "can a worker here reach the server, and is its token live?",
     [], "read", "python trainox_cli.py worker doctor"),
    # V102 P11 — searching a project by meaning
    ("search", "status", cmd_search_status, "how much of this project can be searched, and with what model",
     [("project", {}),
      (["--dataset"], {"type": int, "default": None, "metavar": "ID", "help": "only this dataset (the dataset page asks it this way)"})],
     "read", "python trainox_cli.py search status -p helmets"),
    ("search", "embed", cmd_search_embed, "compute a vector for every picture that has none (no credits)",
     [("project", {}),
      (["--dataset"], {"type": int, "default": None, "metavar": "ID", "help": "only this dataset"}),
      (["--wait"], {"action": "store_true", "help": "follow the job to the end"}),
      (["--idempotency-key"], {"default": "", "metavar": "KEY"})],
     "run", "python trainox_cli.py search embed -p helmets --wait"),
    ("search", "like", cmd_search_like, "pictures like this one",
     [(["image_id"], {"metavar": "IMAGE"}), ("project", {}),
      (["--dataset"], {"type": int, "default": None, "metavar": "ID", "help": "only this dataset (the dataset page asks it this way)"}),
      (["--limit"], {"type": int, "default": 20, "metavar": "N"}),
      (["--relative"], {"type": float, "default": None, "metavar": "0-1",
                        "help": "keep what scores at least this fraction of the best (default 0.85; 0 = all)"})],
     "read", "python trainox_cli.py search like 501 -p helmets"),
    ("search", "text", cmd_search_text, "pictures like a description (\"a ruler\", \"blurry\")",
     [(["words"], {"metavar": "WORDS"}), ("project", {}),
      (["--dataset"], {"type": int, "default": None, "metavar": "ID", "help": "only this dataset (the dataset page asks it this way)"}),
      (["--limit"], {"type": int, "default": 20, "metavar": "N"}),
      (["--relative"], {"type": float, "default": None, "metavar": "0-1",
                        "help": "keep what scores at least this fraction of the best (default 0.85; 0 = all)"}),
      (["--wait"], {"action": "store_true",
                    "help": "words used for the first time need a worker: follow that job and print the result"}),
      (["--timeout"], {"type": int, "default": 60, "metavar": "S",
                       "help": "how long --wait waits before giving up (default 60; exit 2)"}),
      (["--poll"], {"type": int, "default": 1, "metavar": "S", "help": "how often --wait asks (default 1)"})],
     "read", "python trainox_cli.py search text \"a ruler\" -p helmets --wait"),
    ("search", "duplicates", cmd_search_duplicates, "groups of pictures the model cannot tell apart",
     [("project", {}),
      (["--dataset"], {"type": int, "default": None, "metavar": "ID", "help": "only this dataset (the dataset page asks it this way)"}),
      (["--threshold"], {"type": float, "default": None, "metavar": "0.5-1.0",
                         "help": "how alike counts as the same picture (the measured default is 0.96)"})],
     "read", "python trainox_cli.py search duplicates -p helmets"),
    ("search", "diverse", cmd_search_diverse, "the N pictures least like each other: label these first",
     [("project", {}),
      (["--dataset"], {"type": int, "default": None, "metavar": "ID", "help": "only this dataset (the dataset page asks it this way)"}),
      (["-n", "--number"], {"dest": "n", "type": int, "default": 50, "metavar": "N"}),
      (["--unlabeled"], {"action": "store_true", "help": "only pictures that have no label yet"})],
     "read", "python trainox_cli.py search diverse -p helmets -n 50 --unlabeled"),
    # V130A — permissive capabilities catalog & per-artifact rights / attribution
    ("models", "capabilities", cmd_models_capabilities,
     "approved permissive model families, tiers, licenses, and rights matrix",
     [(["--task"], {"default": None,
                    "choices": ["detect", "segment", "classification", "segmentation-medical",
                                "interactive_segment", "open_vocab_detect", "semantic_search"],
                    "help": "filter by capability (omit to list all)"})],
     "read", "python trainox_cli.py models capabilities --task detect"),
    ("models", "rights", cmd_models_rights,
     "truthful rights record, LICENSE_NOTICE.txt, and export license metadata for a trained model",
     [(["model_id"], {"metavar": "MODEL"}),
      (["--notice"], {"action": "store_true", "help": "print the deterministic LICENSE_NOTICE.txt text directly"}),
      (["--include-ort-web"], {"action": "store_true",
                               "help": "include ONNX Runtime Web (MIT) browser runtime attribution"})],
     "read", "python trainox_cli.py models rights 66 --notice"),
    # V102 P9 — a trained model as a file somebody else's runtime can load
    ("models", "formats", cmd_models_formats, "the deployment formats a model can be exported to",
     [], "read", "python trainox_cli.py models formats"),
    ("models", "exports", cmd_models_exports, "the exports of one trained model, with their sanity numbers",
     [(["model_id"], {"metavar": "MODEL"})], "read", "python trainox_cli.py models exports 66"),
    ("models", "export", cmd_models_export, "convert a permissive .safetensors model (all 4 tasks) to ONNX (no credits)",
     [(["model_id"], {"metavar": "MODEL"}),
      (["--format"], {"default": "onnx", "choices": ["onnx", "tensorrt", "coreml", "tflite"]}),
      (["--profile"], {"default": "standard_onnx", "choices": ["standard_onnx", "phone_pwa"],
                       "help": "ONNX profile: standard_onnx (desktop/server, default) or phone_pwa (<10 MB on D-FINE-Nano & MobileNetV3-Large only)"}),
      (["--imgsz"], {"type": int, "default": None, "metavar": "PX",
                     "help": "the picture size to trace at (default: what the model was trained at, else task default)"}),
      (["--opset"], {"type": int, "default": None, "metavar": "N", "help": "ONNX opset version"}),
      (["--half"], {"action": "store_true", "help": "half precision (fp16)"}),
      (["--wait"], {"action": "store_true", "help": "follow the job to terminal completion (default)"}),
      (["--no-wait"], {"action": "store_true", "help": "return immediately after queueing without waiting"}),
      (["--timeout"], {"type": int, "default": 0, "metavar": "SEC",
                       "help": "max seconds to wait before returning the accepted job snapshot (0 = default wait ceiling)"}),
      (["--idempotency-key"], {"default": "", "metavar": "KEY"})],
     "run", "python trainox_cli.py models export 66 --format onnx --profile standard_onnx --wait"),
    # V102 P8 — the measured curves, the threshold picker, the error doors
    ("models", "eval", cmd_models_eval, "the measured curves of one model: AP, ROC-AUC, ECE, suggested + stored thresholds",
     [(["model_id"], {"metavar": "MODEL"}),
      (["--thresholds"], {"action": "store_true", "help": "with --json, print the thresholds block instead"})],
     "read", "python trainox_cli.py models eval 66"),
    ("models", "thresholds", cmd_models_thresholds, "the per-class thresholds Predict applies: stored + suggested",
     [(["model_id"], {"metavar": "MODEL"})], "read", "python trainox_cli.py models thresholds 66"),
    ("models", "thresholds-set", cmd_models_thresholds_set, "store per-class thresholds on a model (Predict and /detect/ apply them)",
     [(["model_id"], {"metavar": "MODEL"}),
      (["--set"], {"dest": "pairs", "action": "append", "metavar": "CLASS=0-1", "default": [],
                   "help": "one class and its threshold, repeatable"}),
      (["--suggested"], {"action": "store_true", "help": "store the F1-optimal suggestion of every class"}),
      (["--clear"], {"action": "store_true", "help": "remove the stored thresholds"})],
     "write", "python trainox_cli.py models thresholds-set 66 --suggested"),
    ("models", "errors", cmd_models_errors, "the pictures a model got wrong, opened as a saved list in the gallery",
     [(["model_id"], {"metavar": "MODEL"}),
      (["--class"], {"dest": "cls", "required": True, "metavar": "NAME"}),
      (["--kind"], {"default": "fp", "choices": ["fp", "fn", "loc"],
                    "help": "fp false alarm · fn miss · loc loose match"})],
     "read", "python trainox_cli.py models errors 66 --class cat --kind fp"),
    ("models", "set-default", cmd_models_set_default,
     "make a trained model the project default for Auto-Label, Auto-Seg, and /detect/ ('none' clears it)",
     [(["model_id"], {"metavar": "MODEL", "help": "trained model id, or 'none' to clear the project default"}),
      ("project", {})],
     "write", "python trainox_cli.py models set-default 66 -p helmets"),
    ("models", "upload", cmd_models_upload,
     "upload permissive .safetensors model weights into a project",
     [(["file"], {"metavar": "FILE", "help": "path to a permissive .safetensors checkpoint"}),
      ("project", {})],
     "write", "python trainox_cli.py models upload ./best.safetensors -p helmets"),
    # V102 P6 — the reproducibility pack and the datasheet
    ("pack", "show", cmd_pack_show, "the reproducibility pack of a trained model",
     [(["model_id"], {"metavar": "MODEL"})], "read", "python trainox_cli.py pack show 66 --json"),
    ("pack", "download", cmd_pack_download, "the pack as a zip (pack.json, methods.md, citation.bib, datasheet)",
     [(["model_id"], {"metavar": "MODEL"}), (["-o", "--out"], {"default": "pack.zip", "metavar": "FILE"})],
     "read", "python trainox_cli.py pack download 66 -o pack.zip"),
    ("pack", "verify", cmd_pack_verify, "does a pack still match the server? (exit 1 when it does not)",
     [(["model_id"], {"metavar": "MODEL"}),
      (["-p", "--project"], {"default": "", "metavar": "NAME",
                             "help": "optional project label (accepted for compatibility)"}),
      (["--file"], {"default": "", "metavar": "pack.json|pack.zip",
                    "help": "the pack JSON or zip a reviewer holds; without it, the stored state"})],
     "read", "python trainox_cli.py pack verify 66 --file pack.json"),
    ("datasheet", "show", cmd_datasheet_show, "the datasheet of a dataset version",
     [(["version_ref"], {"metavar": "VERSION", "help": "dataset version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest'"}), ("project", {}),
      (["--markdown"], {"action": "store_true", "help": "print (or save with -o) the Markdown page"}),
      (["-o", "--out"], {"default": "", "metavar": "FILE"})],
     "read", "python trainox_cli.py datasheet show 41 -p helmets --markdown"),
    ("datasheet", "set", cmd_datasheet_set, "record the source / licence fields of a version",
     [(["version_ref"], {"metavar": "VERSION", "help": "dataset version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest'"}), ("project", {}),
      (["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []})],
     "write", "python trainox_cli.py datasheet set 41 -p helmets --set licence=CC-BY-4.0 --set source=\"our clinic, 2026\""),
    # V102 P12.2 — where a project's GPU work runs
    ("project", "runs-on", cmd_project_runs_on, "where this project's GPU work runs; --set pins it to your own workers (owner only)",
     [("project", {}),
      (["--set"], {"dest": "set", "default": "", "choices": ["", "platform", "own_worker"],
                   "help": "pin to your own machines, or back to the platform fleet"})],
     "read", "python trainox_cli.py project runs-on -p study"),
    # V102 P10 — connected data sources (a bucket, a PACS), read-only, SSRF-gated
    ("source", "list", cmd_source_list, "this project's connected data sources (never a secret)",
     [("project", {})], "read", "python trainox_cli.py source list -p study"),
    ("source", "add", cmd_source_add, "connect a bucket or a PACS read-only (secret from the ENVIRONMENT, sealed at rest)",
     [(["name"], {"metavar": "NAME"}), ("project", {}),
      (["--kind"], {"default": "s3", "choices": ["s3", "dicomweb"]}),
      (["--endpoint"], {"default": "", "metavar": "URL", "help": "s3: the endpoint, e.g. https://s3.amazonaws.com (GCS: https://storage.googleapis.com with an HMAC key)"}),
      (["--bucket"], {"default": "", "metavar": "NAME"}),
      (["--prefix"], {"default": "", "metavar": "PATH/", "help": "the ONE prefix this source may read under"}),
      (["--region"], {"default": "", "metavar": "NAME"}),
      (["--url"], {"dest": "pacs_url", "default": "", "metavar": "URL", "help": "dicomweb: the DICOMweb root, e.g. https://pacs…/dicom-web"})],
     "write", "python trainox_cli.py source add \"lab bucket\" -p study --kind s3 --endpoint https://s3.amazonaws.com --bucket scans --prefix 2026/"),
    ("source", "test", cmd_source_test, "one real read-only call: can Trainox see it?",
     [(["source_id"], {"metavar": "ID"}), ("project", {})], "read", "python trainox_cli.py source test 3 -p study"),
    ("source", "browse", cmd_source_browse, "what the source holds (objects, or studies / one study's series)",
     [(["source_id"], {"metavar": "ID"}), ("project", {}),
      (["--under"], {"default": "", "metavar": "PATH/", "help": "s3: list deeper under the prefix"}),
      (["--after"], {"default": "", "metavar": "KEY", "help": "s3: page after this key"}),
      (["--study"], {"default": "", "metavar": "UID", "help": "dicomweb: this study's series"}),
      (["--modality"], {"default": "", "metavar": "CT|MR|…", "help": "dicomweb: filter studies"}),
      (["--date"], {"default": "", "metavar": "YYYYMMDD[-YYYYMMDD]", "help": "dicomweb: StudyDate filter"}),
      (["--limit"], {"type": int, "default": 0, "metavar": "N"})],
     "read", "python trainox_cli.py source browse 3 -p study"),
    ("source", "recheck", cmd_source_recheck, "what is NEW since the last look (no scheduled sync — you ask)",
     [(["source_id"], {"metavar": "ID"}), ("project", {})], "read", "python trainox_cli.py source recheck 3 -p study"),
    ("source", "import", cmd_source_import, "fetch a selection and hand it to the existing importer",
     [(["source_id"], {"metavar": "ID"}), ("project", {}),
      (["-d", "--dataset"], {"default": "", "metavar": "DATASET",
                             "help": "target split for raw images or DICOM (optional for dataset_zip or 0-dataset projects)"}),
      (["--import-as"], {"dest": "import_as", "default": "auto", "choices": ["auto", "dataset_zip", "images"],
                         "help": "auto (detect YOLO dataset ZIP, raw images, or DICOM) | dataset_zip (YOLO/class-folder archive) | images (raw pictures into a split)"}),
      (["--object"], {"dest": "keys", "action": "append", "default": [], "metavar": "PATH",
                      "help": "s3: one object under the prefix, repeatable"}),
      (["--study"], {"default": "", "metavar": "UID", "help": "dicomweb: the study"}),
      (["--series"], {"default": "", "metavar": "UID", "help": "dicomweb: the series to fetch"}),
      (["--auto-release"], {"dest": "auto_release", "action": "store_true",
                            "help": "medical: release into the dataset without the manual review stop"}),
      (["--confirm-deidentified"], {"dest": "confirm_deidentified", "action": "store_true",
                                    "help": "medical: the once-per-project de-identification statement"}),
      (["--idempotency-key"], {"default": "", "metavar": "KEY"})],
     "write", "python trainox_cli.py source import 3 -p study -d train --object 2026/a.jpg --object 2026/b.jpg"),
    ("source", "revoke", cmd_source_revoke, "cut a source off (its import history stays)",
     [(["source_id"], {"metavar": "ID"}), ("project", {})], "write", "python trainox_cli.py source revoke 3 -p study"),
    # V102 P4 — series / 3D
    ("masks", "propagate", cmd_masks_propagate, "carry a mask to the adjacent slices of a series (no credits)",
     [(["series_id"], {"metavar": "SERIES"}), ("project", {}),
      (["--image"], {"required": True, "metavar": "ID", "help": "the slice whose mask is the seed"}),
      (["--class"], {"dest": "cls", "required": True, "metavar": "NAME|ID"}),
      (["--direction"], {"default": "both", "choices": ["forward", "back", "both"]}),
      (["--slices"], {"type": int, "default": None, "metavar": "N", "help": "how many slices in total (default: the server's cap)"}),
      (["--stop-iou"], {"dest": "stop_iou", "type": float, "default": None, "metavar": "0-0.95",
                        "help": "stop when the overlap with the slice before falls below this"}),
      (["--wait"], {"action": "store_true", "help": "follow the job, one line per slice"}),
      (["--idempotency-key"], {"default": "", "metavar": "KEY"})],
     "run", "python trainox_cli.py masks propagate 7 -p study --image 501 --class lesion --slices 8"),
    ("series", "view", cmd_series_view, "one series whole: geometry, planes, measurements, its own labels",
     [(["series_id"], {"metavar": "ID"}), ("project", {})], "read", "python trainox_cli.py series view 7 -p study --json"),
    ("series", "planes", cmd_series_planes, "the three planes this series can show",
     [(["series_id"], {"metavar": "ID"}), ("project", {}),
      (["--force"], {"action": "store_true", "help": "show the reformatted planes even when the quality rule says they are unreliable; do not measure on them"})],
     "read", "python trainox_cli.py series planes 7 -p study"),
    ("series", "plane", cmd_series_plane, "one cut of one plane, as a PNG",
     [(["series_id"], {"metavar": "ID"}), ("project", {}),
      (["--plane"], {"default": "axial", "choices": ["axial", "coronal", "sagittal"]}),
      (["--index"], {"type": int, "default": 0, "metavar": "N"}),
      (["-o", "--out"], {"default": "cut.png", "metavar": "FILE"}),
      (["--window"], {"default": "", "metavar": "NAME", "help": "stored | soft_tissue | lung | bone | brain"}),
      (["--level"], {"type": float, "default": None, "metavar": "0-255"}),
      (["--width"], {"type": float, "default": None, "metavar": "0-255"}),
      (["--no-scale"], {"action": "store_true", "help": "do not stretch the stack axis by the slice spacing"}),
      (["--force"], {"action": "store_true", "help": "show the reformatted planes even when the quality rule says they are unreliable; do not measure on them"})],
     "read", "python trainox_cli.py series plane 7 -p study --plane coronal --index 12 -o cut.png"),
    ("series", "crosshair", cmd_series_crosshair, "where a point of one plane is in the other two",
     [(["series_id"], {"metavar": "ID"}), ("project", {}),
      (["--plane"], {"default": "axial", "choices": ["axial", "coronal", "sagittal"]}),
      (["--index"], {"type": int, "default": 0, "metavar": "N"}),
      (["--x"], {"type": int, "default": 0}), (["--y"], {"type": int, "default": 0})],
     "read", "python trainox_cli.py series crosshair 7 -p study --plane coronal --index 12 --x 100 --y 40"),
    ("series", "measure", cmd_series_measure, "every label of a series in mm, and the volume per class",
     [(["series_id"], {"metavar": "ID"}), ("project", {}), (["--class"], {"dest": "cls", "default": "", "metavar": "NAME"})],
     "read", "python trainox_cli.py series measure 7 -p study --json"),
    ("series", "finding", cmd_series_finding, "a series-level label: --class NAME --value yes|no|WORD|none",
     [(["series_id"], {"metavar": "ID"}), ("project", {}), (["--class"], {"dest": "cls", "default": "", "metavar": "NAME|ID"}),
      (["--value"], {"default": "yes", "metavar": "yes|no|WORD|none"}), (["--note"], {"default": "", "metavar": "TEXT"})],
     "write", "python trainox_cli.py series finding 7 -p study --class lesion --value yes"),
    ("series", "review", cmd_series_review, "the series' own review state",
     [(["series_id"], {"metavar": "ID"}), ("project", {}),
      (["--status"], {"default": "approved", "choices": ["needs_review", "approved", "rejected", ""]}),
      (["--comment"], {"default": "", "metavar": "TEXT"})],
     "write", "python trainox_cli.py series review 7 -p study --status approved"),
    ("review", "show", cmd_review_show, "one suggestion", [(["suggestion_id"], {"metavar": "ID"}), (["--kind"], {"default": "label", "choices": ["label", "segment"]})], "read", "python trainox_cli.py review show 501"),
    ("review", "delete", cmd_review_delete, "delete one suggestion", [(["suggestion_id"], {"metavar": "ID"}), (["--kind"], {"default": "label", "choices": ["label", "segment"]})], "write", "python trainox_cli.py review delete 501"),
    ("review", "replace", cmd_review_replace, "replace a whole suggestion (PUT)", [(["suggestion_id"], {"metavar": "ID"}), (["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []}), (["--kind"], {"default": "label", "choices": ["label", "segment"]})], "write", "python trainox_cli.py review replace 501 --set label=12"),
    ("review", "pending-images", cmd_review_pending_images, "pictures with pending suggestions", [("project", {}), (["--kind"], {"default": "label", "choices": ["label", "segment"]}), (["-n", "--limit"], {"type": int, "default": 50, "metavar": "N"})], "read", "python trainox_cli.py review pending-images -p helmets"),
    ("review", "summary", cmd_review_summary, "pending suggestions per dataset and class", [("project", {}), (["--kind"], {"default": "label", "choices": ["label", "segment"]})], "read", "python trainox_cli.py review summary -p helmets"),
    ("review", "approve-all", cmd_review_approve_all, "approve every pending suggestion (--kind label | segment; train split, held-out protected)", [("project", {}), (["--kind"], {"default": "label", "choices": ["label", "segment"]}), (["-y", "--yes"], {"action": "store_true"})], "write", "python trainox_cli.py review approve-all -p helmets -y"),
    ("review", "approve-bulk", cmd_review_approve_bulk, "approve the listed pending auto-segment suggestion IDs (`--kind segment`)", [("project", {}), (["suggestion_ids"], {"metavar": "ID", "nargs": "+", "help": "auto-segment suggestion IDs to approve"}), (["--kind"], {"default": "segment", "choices": ["segment", "label"], "help": "suggestion type (default: segment)"})], "write", "python trainox_cli.py review approve-bulk 501 502 -p helmets"),
    ("review", "reject-all", cmd_review_reject_all, "reject every suggestion", [("project", {}), (["--kind"], {"default": "label", "choices": ["label", "segment"]}), (["-y", "--yes"], {"action": "store_true"})], "write", "python trainox_cli.py review reject-all -p helmets -y"),
    ("review", "reject-pending", cmd_review_reject_pending, "auto-segment: reject every pending suggestion", [("project", {}), (["-y", "--yes"], {"action": "store_true"})], "write", "python trainox_cli.py review reject-pending -p helmets -y"),
    ("datasets", "delete", cmd_datasets_delete, "delete an empty dataset", [(["dataset_id"], {"metavar": "ID"}), (["-y", "--yes"], {"action": "store_true"})], "write", "python trainox_cli.py datasets delete 12 -y"),
    ("datasets", "update", cmd_datasets_update, "rename / change a dataset (--replace = PUT)", [(["dataset_id"], {"metavar": "ID"}), (["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []}), (["--replace"], {"action": "store_true"})], "write", "python trainox_cli.py datasets update 12 --set name=batch-3"),
    ("datasets", "download", cmd_datasets_download, "the dataset's pictures as one zip (SPENDS CREDITS)", [(["dataset_id"], {"metavar": "ID"}), (["-o", "--out"], {"required": True, "metavar": "FILE"})], "run", "python trainox_cli.py datasets download 12 -o batch.zip"),
    ("images", "update", cmd_images_update, "change a picture's row (--replace = PUT)", [(["image_id"], {"metavar": "ID"}), (["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []}), (["--replace"], {"action": "store_true"})], "write", "python trainox_cli.py images update 501 --set source_name=cam-2.jpg"),
    ("images", "locate", cmd_images_locate, "which page of the (filtered) list a picture is on", [(["image_id"], {"metavar": "ID"}), ("project", {}), (["-d", "--dataset"], {"default": "", "metavar": "DATASET"}), (["--filter"], {"default": "", "metavar": "TOKEN"})], "read", "python trainox_cli.py images locate 501 -p helmets -d train"),
    ("images", "status", cmd_images_status, "set a picture's label status (PUT form)", [(["image_id"], {"metavar": "ID"}), (["--status"], {"required": True, "choices": ["needs_review", "approved", "rejected", "labeled"]}), (["--comment"], {"default": ""})], "write", "python trainox_cli.py images status 501 --status approved"),
    ("labels", "show", cmd_labels_show, "one label", [(["label_id"], {"metavar": "ID"})], "read", "python trainox_cli.py labels show 9001"),
    ("labels", "replace", cmd_labels_replace, "replace a whole label (PUT)", [(["label_id"], {"metavar": "ID"}), (["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []})], "write", "python trainox_cli.py labels replace 9001 --set label=12 --set x_center=0.5"),
    ("labels", "by-images", cmd_labels_by_images, "the labels of many pictures in one call", [("project", {}), (["-d", "--dataset"], {"required": True, "metavar": "DATASET"}), (["--images"], {"dest": "image_ids", "required": True, "metavar": "IDS"})], "read", "python trainox_cli.py labels by-images -p helmets -d train --images 501,502"),
    ("labels", "import", cmd_labels_import, "bulk-import JSON box or polygon labels scoped to a project", [(["file"], {"metavar": "FILE", "help": "JSON file with [{image, label, x_center, y_center, width, height} or polygon points]"}), ("project", {}), (["-d", "--dataset"], {"default": "", "metavar": "DATASET", "help": "optional target dataset to restrict image IDs"})], "write", "python trainox_cli.py labels import labels.json -p helmets"),
    ("classes", "show", cmd_classes_show, "one class", [(["class_id"], {"metavar": "ID"})], "read", "python trainox_cli.py classes show 12"),
    ("classes", "replace", cmd_classes_replace, "replace a class (PUT): --name [--color]", [(["class_id"], {"metavar": "ID"}), (["--name"], {"required": True}), (["--color"], {"default": ""})], "write", "python trainox_cli.py classes replace 12 --name helmet --color \"#ff0000\""),
    ("project", "update", cmd_project_update, "change the project row (--replace = PUT)", [("project", {}), (["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []}), (["--replace"], {"action": "store_true"})], "write", "python trainox_cli.py project update -p helmets --set description=\"site A\""),
    ("project", "terms", cmd_project_terms, "the research-use terms of a medical project (--accept)", [("project", {}), (["--accept"], {"action": "store_true"})], "read", "python trainox_cli.py project terms -p ct-liver"),
    ("project", "heldout", cmd_project_heldout, "the held-out guard's integrity report", [("project", {})], "read", "python trainox_cli.py project heldout -p helmets"),
    ("project", "scope-get", cmd_project_scope_get, "the scope preview (GET form)", [("project", {}), (["--scope"], {"default": "unlabeled", "choices": ["unlabeled", "all"]})], "read", "python trainox_cli.py project scope-get -p helmets"),
    ("active", "runs", cmd_active_runs, "the active-learning runs of a project", [("project", {})], "read", "python trainox_cli.py active runs -p helmets"),
    ("archive", "summary", cmd_archive_summary, "what the trash holds", [], "read", "python trainox_cli.py archive summary"),
    ("archive", "jobs", cmd_archive_jobs, "deletion jobs in flight", [], "read", "python trainox_cli.py archive jobs"),
    ("archive", "images-scope", cmd_archive_images_scope, "what restore-all-images would touch", [(["-p", "--project"], {"default": "", "metavar": "NAME"})], "read", "python trainox_cli.py archive images-scope -p helmets"),
    ("archive", "restore-all-images", cmd_archive_restore_all_images, "restore every archived picture", [(["-p", "--project"], {"default": "", "metavar": "NAME"}), (["-y", "--yes"], {"action": "store_true"})], "write", "python trainox_cli.py archive restore-all-images -p helmets -y"),
    ("archive", "restore-all-projects", cmd_archive_restore_all_projects, "restore every archived project", [(["-y", "--yes"], {"action": "store_true"})], "write", "python trainox_cli.py archive restore-all-projects -y"),
    ("account", "export-status", cmd_account_export_status, "where the account-data export stands", [(["export_id"], {"metavar": "ID", "nargs": "?", "default": ""})], "read", "python trainox_cli.py account export-status"),
    ("account", "replace", cmd_account_replace, "replace the whole profile (PUT)", [(["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []})], "write", "python trainox_cli.py account replace --set display_name=Sa"),
    ("notifications", "prefs-set", cmd_notifications_prefs_set, "replace every notification preference (PUT)", [(["--set"], {"action": "append", "metavar": "KEY=VALUE", "default": []})], "write", "python trainox_cli.py notifications prefs-set --set train_done=false"),
    ("usage", "transactions", cmd_usage_transactions, "the credit ledger", [], "read", "python trainox_cli.py usage transactions"),
    ("usage", "deposits", cmd_usage_deposits, "your on-chain deposits, credited or not, each with one sentence", [(["--limit"], {"default": "20"}), (["--status"], {"default": "", "choices": ["", "credited", "dust_zero", "failed_sanity"]})], "read", "python trainox_cli.py usage deposits --limit 20"),
    ("usage", "credit-requests", cmd_usage_credit_requests, "your pay-by-invoice requests", [], "read", "python trainox_cli.py usage credit-requests"),
    ("artifacts", "download-url", cmd_artifacts_download_url,
     "a short-lived link to a model's weights (by ModelArtifact ID or --job-id)",
     [(["id"], {"nargs": "?", "default": "", "metavar": "ID",
                "help": "ModelArtifact ID (same ID shown by `models`)"}),
      (["--artifact-id"], {"dest": "artifact_id", "default": "", "metavar": "ARTIFACT_ID",
                           "help": "ModelArtifact ID (/billing/models/<id>/download/)"}),
      (["--job-id"], {"dest": "job_id", "default": "", "metavar": "JOB_ID",
                      "help": "training Job ID (/billing/artifacts/<id>/download/)"})],
     "read", "python trainox_cli.py artifacts download-url 66"),
    ("artifacts", "upload-limits", cmd_artifacts_upload_limits, "how many models you may upload and how large", [], "read", "python trainox_cli.py artifacts upload-limits"),
    ("status", "cancel-preview", cmd_status_cancel_preview, "what cancelling a job would cost / refund", [(["job_id"], {"metavar": "ID"})], "read", "python trainox_cli.py status cancel-preview 812"),
    ("status", "medical", cmd_status_medical, "a medical import as Activity shows it", [(["n"], {"metavar": "N"})], "read", "python trainox_cli.py status medical 3"),
    ("runs", "preview", cmd_runs_preview, "a prediction's preview through the server (handles JSON and binary ZIP/CSV previews)", [(["job_id"], {"metavar": "ID"}), (["--kind"], {"default": "", "choices": ["", "annotated_zip", "per_second_csv", "heatmaps_zip"], "help": "preview output kind (default: annotated_zip)"}), (["-o", "--out"], {"default": "", "metavar": "FILE", "help": "optional file path to save binary preview bytes"})], "read", "python trainox_cli.py runs preview 812"),
    ("runs", "show", cmd_runs_show, "one prediction run", [(["run_id"], {"metavar": "ID"})], "read", "python trainox_cli.py runs show 44"),
    ("runs", "inputs", cmd_predict_inputs, "one uploaded prediction input", [(["input_id"], {"metavar": "ID"})], "read", "python trainox_cli.py runs inputs 7"),
    ("storage", "status", cmd_storage_status, "show storage usage and metering", [], "read", "python trainox_cli.py storage status"),
    ("import", "upload-status", cmd_upload_status, "show received ZIP parts", [(["upload_id"], {})], "write", "python trainox_cli.py import upload-status UPLOAD_ID"),
    ("import", "abort-upload", cmd_upload_abort, "abort an unfinished ZIP upload", [(["upload_id"], {})], "write", "python trainox_cli.py import abort-upload UPLOAD_ID"),
    ("import", "multipart-dataset", cmd_import_dataset_multipart, "send a dataset ZIP in a single request", [(["project_id"], {"type":int}), (["file"], {})], "write", "python trainox_cli.py import multipart-dataset 7 dataset.zip"),
    ("import", "multipart-images", cmd_import_images_multipart, "send an images ZIP in a single request", [(["dataset_id"], {"type":int}), (["file"], {})], "write", "python trainox_cli.py import multipart-images 5 images.zip"),
    ("storage", "enable", cmd_storage_enable, "Opt in to paid storage at the account storage rate", [], "run", "python trainox_cli.py storage enable"),
    ("import", "resumable", cmd_import_resumable, "picture imports that can continue", [], "write", "python trainox_cli.py import resumable"),
    ("import", "continue", cmd_import_continue, "continue a stopped picture import", [(["job_id"], {"metavar": "ID"})], "write", "python trainox_cli.py import continue 512"),
    ("import", "images", cmd_import_images, "a zip of pictures into one dataset", [(["file"], {"metavar": "FILE.zip"}), ("project", {}), (["-d", "--dataset"], {"required": True, "metavar": "DATASET"}), (["--idempotency-key"], {"default": "", "metavar": "KEY"}), (["--chunk-mb"], {"type": int, "default": 0, "metavar": "MB"}), (["--parallel"], {"type": int, "default": 1, "metavar": "N"})], "write", "python trainox_cli.py import images pics.zip -p helmets -d train --parallel 3"),
    ("runs", "cancel-try", cmd_cancel_try, "cancel a 'Try this model' request", [(["request_id"], {"metavar": "ID"})], "run", "python trainox_cli.py runs cancel-try 9"),
    ("medical", "export-coco", cmd_medical_export_coco, "the labels as COCO JSON (research use only)", [("project", {}), (["--split"], {"default": ""}), (["-o", "--out"], {"default": "", "metavar": "FILE", "help": "optional output JSON file path; omit to print COCO JSON"})], "read", "python trainox_cli.py medical export-coco -p ct-liver -o labels.json"),
    ("medical", "import-coco", cmd_medical_import_coco, "labels from a COCO JSON file", [(["file"], {"metavar": "FILE"}), ("project", {}), (["--mode"], {"default": "merge", "choices": ["merge", "replace"]})], "write", "python trainox_cli.py medical import-coco labels.json -p ct-liver"),
    ("medical", "presign", cmd_medical_presign, "a presigned PUT for a large medical file", [("project", {}), (["--kind"], {"default": "dicom"}), (["--filename"], {"required": True}), (["--size-bytes"], {"required": True, "type": int})], "write", "python trainox_cli.py medical presign -p ct-liver --filename scan.zip --size-bytes 900000000"),
    ("split", "state", cmd_split_state, "the current automatic split", [("project", {})], "read", "python trainox_cli.py split state -p helmets"),
    ("version", "compare", cmd_version_compare, "two dataset versions side by side (accepts '9', '#9', 'v1', or 'latest')", [(["version_id"], {"metavar": "VERSION", "help": "first version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest'"}), ("project", {}), (["--with"], {"dest": "other", "required": True, "metavar": "VERSION", "help": "second version reference: database ID ('10' or '#10'), sequence number ('v2'), or 'latest'"})], "read", "python trainox_cli.py version compare 3 -p helmets --with 2"),
]
# the artifacts noun did not exist before V102
V102_NEW_NOUNS = {"storage": "Metered storage settings", "source": "somewhere your pictures already live (a bucket, a PACS), connected read-only: browse it, import from it, ask what is new", "video": "labelling a clip: the same object through its frames, and the export that carries which box is which", "worker": "run the GPU worker on your own machine: its tokens, and why it will not start", "search": "find pictures by meaning: like this one, like a description, or look-alikes", "pack": "the reproducibility pack of a trained model", "datasheet": "the datasheet of a dataset version", "masks": "masks of a volume: propagate one slice's mask to the next ones", "artifacts": "trained-model files: a download link, the upload limits", "readers": "several people label the SAME pictures blind; the disagreement becomes a report, the resolution becomes gold"}
# a bare group command lists (the V100 T9 rule): `readers -p NAME` = `readers sets -p NAME`
V102_BARE = {"readers": ("sets", cmd_readers_sets), "source": ("list", cmd_source_list)}


def _register_v102_verbs(p: argparse.ArgumentParser) -> None:
    subs = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    for noun, help_text in V102_NEW_NOUNS.items():
        if noun not in subs.choices:
            sp = subs.add_parser(noun, help=help_text)
            if noun in V102_BARE:
                # the bare group command lists: `readers -p NAME` works without a verb (V100 T9 rule).
                # -p here must NOT be required: with a verb, -p binds to the VERB parser and a required
                # noun-level -p would refuse `readers show 3 -p mri` (found by the command tests).
                verb_name, bare_fn = V102_BARE[noun]
                sp.add_argument("-p", "--project", default="", metavar="NAME",
                                help="project name (or id) — required for the bare listing")
                add_common(sp)
                sp.set_defaults(run=bare_fn, verb=verb_name)
            sp.add_subparsers(dest="verb", metavar="VERB")
    for noun, verb, fn, help_text, specs, scope, example in V102_VERBS:
        sp = subs.choices[noun]
        action = next((a for a in sp._actions if isinstance(a, argparse._SubParsersAction)), None)
        if action is None:
            # a plain noun (status, usage, runs, predict, cancel): verbs are optional, the bare command still works
            action = sp.add_subparsers(dest="verb", metavar="VERB")
        c = action.add_parser(verb, help=help_text)
        for flags, kw in specs:
            if flags == "project":
                add_project(c)
            else:
                c.add_argument(*flags, **kw)
        add_common(c)
        c.set_defaults(run=fn, verb=verb)
        COMMAND_META[f"{noun} {verb}"] = (scope, example)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="trainox_cli.py",
        description="Train, label and download Trainox models from a terminal.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="store_true",
                   help="print the library version and exit")
    p.add_argument("--debug", action="store_true",
                   help="show what the server actually sent, for when an "
                        "error message is not enough")
    subs = p.add_subparsers(dest="command", metavar="COMMAND")

    s = subs.add_parser("login", help="save your API key")
    s.add_argument("--key", default="", help="paste it here instead of being asked")
    s.add_argument("--base-url", default="", metavar="URL")
    s.add_argument("--json", action="store_true", default=False, help="print the result as JSON")
    s.set_defaults(run=cmd_login)

    s = subs.add_parser("logout", help="forget the saved key")
    s.add_argument("--json", action="store_true", default=False, help="print the result as JSON")
    s.set_defaults(run=cmd_logout)

    s = subs.add_parser("whoami", help="who the key belongs to")
    add_common(s)
    s.set_defaults(run=cmd_whoami)

    # V102 P3.3 — follow any job; is everything in place
    s = subs.add_parser("wait", help="follow a job to the end, one line per step (exit 0 / 3 failed / 4 cancelled)")
    s.add_argument("job", type=int, metavar="JOB", help="the job id")
    add_common(s)
    s.set_defaults(run=cmd_wait)

    s = subs.add_parser("doctor", help="check python, config, server, version, clock and key; exit 0 when all is well")
    add_common(s)
    s.set_defaults(run=cmd_doctor)

    s = subs.add_parser("projects", help="list your projects")
    add_common(s)
    s.set_defaults(run=cmd_projects)

    # ---- project <verb> -------------------------------------------------
    # A group rather than four flat commands, because the four belong
    # together and one of them is destructive: `project --help` puts archive
    # and delete on the same page, where the difference between them can be
    # read in one go. `projects` (plural, the list) keeps working untouched.
    proj = subs.add_parser(
        "project", help="create, archive, restore a project",
        description="Make and manage projects.\n\n"
                    "archive  removes it from the list. REVERSIBLE.\n"
                    "delete   destroys it for good. Not available to API "
                    "keys — see `project delete --help`.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    pv = proj.add_subparsers(dest="verb", metavar="VERB")
    # With no verb, argparse would set run=None and fall through to a
    # traceback. Print the group's help and exit 2, which is what a shell
    # expects from a usage error.
    proj.set_defaults(run=lambda a: (proj.print_help(), BAD_USAGE)[1])

    c = pv.add_parser("create", help="make a new project")
    c.add_argument("name", metavar="NAME",
                   help='the project name. Quote it if it has spaces: '
                        '"Chest X-ray study"')
    c.add_argument("-d", "--description", default="", metavar="TEXT")
    c.add_argument("--task-type", default=Trainox.TASK_DETECTION,
                   choices=(Trainox.TASK_DETECTION, Trainox.TASK_SEGMENTATION,
                            Trainox.TASK_CLASSIFICATION),
                   help="default object_detection, same as the web app")
    c.add_argument("-y", "--yes", action="store_true",
                   help="do not ask if the name is already taken")
    add_common(c)
    c.set_defaults(run=cmd_project_create)

    c = pv.add_parser("archive",
                      help="remove a project from the list (REVERSIBLE)")
    add_project(c)
    c.add_argument("-y", "--yes", action="store_true")
    add_common(c)
    c.set_defaults(run=cmd_project_archive)

    c = pv.add_parser("restore", help="bring an archived project back")
    add_project(c)
    add_common(c)
    c.set_defaults(run=cmd_project_restore)

    c = pv.add_parser("archived", help="list archived projects")
    add_common(c)
    c.set_defaults(run=cmd_project_archived)

    c = pv.add_parser(
        "delete", help="permanent deletion (NOT available to API keys)",
        description="Permanently destroy a project.\n\n"
                    "No API key can do this, at any scope: purge is the only "
                    "operation in\nthis API that nobody can undo. This "
                    "command explains that and stops.\n\n"
                    "You almost certainly want `project archive`, which is "
                    "reversible.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    add_project(c)
    c.add_argument("-y", "--yes", action="store_true",
                   help="has no effect: there is nothing here to confirm")
    add_common(c)
    c.set_defaults(run=cmd_project_delete)

    # v96 — the kind of pictures (general | dermatology | …): PATCH modality.
    c = pv.add_parser("modality", help="change the kind of pictures (a medical modality makes it research use only)")
    c.add_argument("modality")
    c.add_argument("-p", "--project", required=True)
    add_common(c)
    c.set_defaults(run=cmd_project_modality)

    s = subs.add_parser("models",
                        help="list your trained models, with their names")
    # -p is optional here and required everywhere else, so add_project cannot
    # be reused: without it this lists the whole account, which is the only
    # way to see a model's name without first knowing its project.
    s.add_argument("-p", "--project", default="", metavar="NAME",
                   help="only this project's models (name or id). Leave it "
                        "out to list every model you have, each with the "
                        "project it was trained in")
    add_common(s)
    s.set_defaults(run=cmd_models)
    # V102 P9 — `models` is a GROUP as well as a command: the bare form still lists, and each verb is its own row
    # in the command table, which is what gives it an MCP tool, a generated test and a documented scope. V101 F5's
    # `models compare` and V101 F13's `models zoo` were positional choices before and so were invisible to all
    # three; they are real verbs now, with the same words at the prompt.
    mv = s.add_subparsers(dest="verb", metavar="VERB")
    c = mv.add_parser("compare", help="put 2–5 models side by side (ranked only when comparable)")
    c.add_argument("refs", nargs="*", metavar="MODEL", help="model ids or names (2–5)")
    c.add_argument("-p", "--project", default="", metavar="NAME", help="the project (name or id)")
    c.add_argument("--csv", action="store_true", help="print the comparison as CSV")
    add_common(c)
    c.set_defaults(run=cmd_models, verb="compare")
    c = mv.add_parser("zoo", help="the built-in models auto-label / auto-segmentation can use")
    c.add_argument("-p", "--project", default="", metavar="NAME", help="the project (name or id)")
    add_common(c)
    c.set_defaults(run=cmd_models, verb="zoo")

    s = subs.add_parser("train", help="train a model  (SPENDS CREDITS)")
    add_project(s)
    s.add_argument("-m", "--model", default=DEFAULT_VARIANT,
                   choices=MODEL_TIER_CHOICES,
                   help="size tier: fast | balanced | accurate (aliases: n/s/m/l/x; "
                        "default fast). Not used with --from")
    s.add_argument("--from", dest="fine_tune", default="", metavar="MODEL",
                   help="continue training one of YOUR models instead of "
                        "starting fresh: a name, an id, or 'latest'. Its "
                        "size and task are taken from that model")
    # V102.14.22 — the fine-tune check, for a person and for a script.
    s.add_argument("--check", action="store_true",
                   help="with --from: print what you should know before continuing from that model "
                        "and exit WITHOUT starting. 0 = nothing to say, 2 = warnings to read, "
                        "1 = a blocking problem")
    s.add_argument("--ack", default="", metavar="CODE[,CODE]",
                   help="with --from: the warning codes you have read (FT_CLASS_ADDED, "
                        "FT_FEWER_PICTURES, …). A blocking problem can never be acknowledged")
    s.add_argument("-e", "--epochs", type=int, default=None, metavar="N",
                   help="passes over the data, 1-300 (default: 50 fresh, 15 with --from)")
    s.add_argument("--imgsz", type=int, default=None, metavar="PX",
                   help="image size (default: parent's trained size with --from, else task default 640/256/128)")
    s.add_argument("--lr0", type=float, default=None, metavar="LR",
                   help="optional initial learning rate in [1e-6, 0.05] (omit for the task's cold-start or fine-tune default)")
    s.add_argument("--task", default="detect",
                   choices=["detect", "segment", "segmentation-medical", "classification"],
                   help="boxes (D-FINE) · outlines (Mask R-CNN v2) · medical volumes (UNet2D / ResNet34-UNet, RUO) · "
                        "one label per picture (MobileNetV3 / ConvNeXt); incompatible tasks return 409 task_mismatch "
                        "(default detect)")
    s.add_argument("--arch", default="",
                   choices=["", "dfine_nano", "dfine_small", "dfine_large",
                            "maskrcnn_mobilenet_v3_large_fpn_v2", "maskrcnn_resnet50_fpn_v2",
                            "mobilenet_v3_large", "convnext_tiny", "scratch_cnn",
                            "unet2d", "unet_scratch", "resnet34_unet"],
                   help="optional explicit architecture override (e.g. mobilenet_v3_large, convnext_tiny, scratch_cnn, unet2d, resnet34_unet)")
    s.add_argument("-o", "--out", default="", metavar="PATH",
                   help="folder or .safetensors path to save the weights when it "
                        "finishes, e.g. ./models")
    s.add_argument("--version", dest="dataset_version", default="", metavar="V",
                   help="train on this dataset version (3, v3, #41 or latest); default: the current pictures, "
                        "frozen as a version automatically")
    s.add_argument("--patience", type=int, default=None, metavar="N",
                   help="stop when the validation score has not improved for N epochs (0-300, default 30; 0 = never "
                        "stop early). Prevents wasted time and overfitting")
    s.add_argument("--augment", default="", choices=["", "none", "light", "standard", "strong", "custom"],
                   help="train-time augmentation preset (default standard; light for a medical project)")
    s.add_argument("--augment-custom", default="", metavar="JSON",
                   help="with --augment custom: the trainer settings, e.g. '{\"fliplr\": 0.5, \"scale\": 0.3}'")
    s.add_argument("--allow-flips", action="store_true", help="medical projects: allow left-right / up-down flips")
    s.add_argument("--allow-anatomical-flips", dest="allow_anatomical_flips", action="store_true",
                   help="medical projects: explicit anatomical consent to enable horizontal/vertical flips (off by default including Custom)")
    s.add_argument("--preprocess", default="", metavar="OPTS",
                   help="e.g. resize=fit,grayscale,auto_contrast=luminance (applied to training AND to predictions "
                        "of the model); auto_contrast = off | channel | luminance (brightness only, keeps colours; "
                        "preprocessing version 3); a bare auto_contrast = channel, as before")
    s.add_argument("--include-rejected", dest="include_rejected", action="store_true",
                   help="also use the pictures of series marked Rejected, for THIS run only "
                        "(V102.14.8; the decision is recorded on the job and on the version)")
    add_spend(s)
    add_common(s)
    s.set_defaults(run=cmd_train)

    for name, fn, what in (("autolabel", cmd_autolabel, "boxes"),
                           ("autoseg", cmd_autoseg, "outlines")):
        s = subs.add_parser(name, help=f"have a model draw {what} (refused with 409 task_mismatch on classification projects)  "
                                       "(SPENDS CREDITS)")
        add_project(s)
        s.add_argument("-t", "--threshold", type=float, default=0.35,
                       metavar="0-1",
                       help="keep predictions this confident or better "
                            "(default 0.35)")
        s.add_argument("--include-rejected", dest="include_rejected", action="store_true",
                       help="also label the pictures of series marked Rejected, for THIS run only "
                            "(V102.14.8; the decision is recorded on the job)")
        # V102 P2 — the plan of a description before spending, and the detector's own thresholds
        s.add_argument("--plan-only", action="store_true",
                       help="print what the description will do (objects, rules by position, unsupported "
                            "words) and stop — no job, no credits")
        s.add_argument("--text-threshold", type=float, default=None, metavar="0-1",
                       help="advanced: the open-vocabulary detector's text threshold (default unchanged)")
        s.add_argument("--box-threshold", type=float, default=None, metavar="0-1",
                       help="advanced: the open-vocabulary detector's box threshold (default unchanged)")
        # No default: when nobody says which, the question is asked rather
        # than answered on their behalf. A run over the wrong set costs money.
        s.add_argument("--scope", default="", choices=["unlabeled", "all"],
                       help="which images to run on. Omit and you are asked")
        # v89 -- WHICH SPLITS, next to WHICH IMAGES because they compose:
        # --scope unlabeled --split train is "images in train with no labels
        # yet". Repeatable, and omitting it means every split, which is what
        # this command has always done.
        #
        # Defined once inside the loop that builds both subcommands, so
        # autolabel and autoseg cannot end up with different flags -- which is
        # exactly how `dataset_id` came to exist on one and not the other.
        s.add_argument("--split", dest="splits", action="append", default=[],
                       metavar="NAME", choices=["train", "val", "test"],
                       help="run on this split only. Repeat for more "
                            "(--split train --split val). Omit for all of "
                            "them. val and test can be auto-labelled, but "
                            "their suggestions must be approved one image at "
                            "a time -- see `rule held-out`")
        s.add_argument("-m", "--model", default="", metavar="NAME",
                       help="one of YOUR trained models, by name or id, or "
                            "'latest'. See the `models` command")
        s.add_argument("--model-key", default="", metavar="KEY",
                       help="advanced: a raw zoo key, or "
                            "trained:artifact:<id>")
        s.add_argument("--prompt", default="", metavar="TEXT",
                       help="required by the prompt-driven models")
        add_spend(s)
        add_common(s)
        s.set_defaults(run=fn)

    s = subs.add_parser("approve",
                        help="turn confident suggestions into real labels")
    add_project(s)
    s.add_argument("--above", type=float, default=0.8, metavar="0-1",
                   help="approve suggestions at least this confident "
                        "(default 0.8)")
    s.add_argument("--kind", default="label",
                   choices=["label", "segment"],
                   help="boxes from autolabel, or outlines from autoseg "
                        "(default label)")
    s.add_argument("--mode", default="merge", choices=["merge", "replace"],
                   help="keep the labels already on an image, or drop them "
                        "first (default merge)")
    s.add_argument("-y", "--yes", action="store_true")
    add_common(s)
    s.set_defaults(run=cmd_approve)

    s = subs.add_parser("download", help="save a trained model to disk")
    s.add_argument("-p", "--project", default="", metavar="NAME",
                   help="take the newest model of this project")
    s.add_argument("-m", "--model", default="", metavar="NAME",
                   help="which model of that project (name, id, or "
                        "'latest'). Needs -p. See the `models` command")
    s.add_argument("--model-id", type=int, default=0, metavar="ID",
                   help="take this exact model by id, without naming a "
                        "project (see the `models` command)")
    s.add_argument("-o", "--out", default=".", metavar="PATH",
                   help="folder or file path (default: . — preserves the server's .safetensors filename)")
    add_common(s)
    s.set_defaults(run=cmd_download)

    s = subs.add_parser("predict",
                        help="run one of your models over an image, a dataset, a video or a folder (SPENDS CREDITS) — pass one of --image, --folder, --zip, --video, --dataset, or --all-images")
    add_project(s)
    # v94 — ONE command, two lanes, told apart by the source. `-i PHOTO` is
    # the instant single-picture try (no credits). Everything else is a
    # batch job that holds credits and writes three files. Extending predict
    # rather than adding predict-batch keeps "predict over X" one verb; the
    # cost line and the confirmation are what make the two lanes impossible
    # to confuse.
    src = s.add_mutually_exclusive_group()
    src.add_argument("-i", "--image", metavar="PATH",
                     help="ONE picture, answered in seconds, no credits (max 12 MB)")
    src.add_argument("--dataset", metavar="NAME|ID",
                     help="every image in one of the project's datasets (SPENDS CREDITS)")
    src.add_argument("--all-images", action="store_true",
                     help="every image in the project (SPENDS CREDITS)")
    src.add_argument("--zip", metavar="PATH",
                     help="a .zip of images from your disk (SPENDS CREDITS)")
    src.add_argument("--folder", metavar="PATH",
                     help="a folder of images from your disk, zipped here first "
                          "(SPENDS CREDITS)")
    src.add_argument("--video", metavar="PATH",
                     help="a video from your disk: annotated mp4 + counts per "
                          "second + JSON per frame (SPENDS CREDITS; a frame "
                          "costs what an image costs)")
    s.add_argument("--every", type=int, default=1, metavar="N",
                   help="video lane: predict every Nth frame (default 1 = all; "
                        "30 is about one a second). The annotated video keeps "
                        "the original clock.")
    s.add_argument("-m", "--model", default="latest", metavar="NAME",
                   help="which of your trained models (name, id, or "
                        "'latest'). Default: latest")
    s.add_argument("-c", "--conf", type=float, default=0.25, metavar="0-1",
                   help="keep detections this confident or better "
                        "(default 0.25)")
    s.add_argument("--iou", type=float, default=0.45, metavar="0-1",
                   help="batch lane: overlap above which two boxes are one "
                        "detection (default 0.45)")
    s.add_argument("--imgsz", type=int, default=640, metavar="PX",
                   help="batch lane: inference size, one of 320 640 960 1280 "
                        "(default 640)")
    s.add_argument("--classes", default="", metavar="A,B",
                   help="batch lane: only these class names (default: every "
                        "class the model knows)")
    s.add_argument("--outputs", default="json,zip,csv", metavar="LIST",
                   help="batch lane: which files to make — json, zip, csv "
                        "(default: all three). For --video, zip means the "
                        "annotated mp4 and csv the per-second counts.")
    s.add_argument("--heatmaps", action="store_true",
                   help="batch lane, stills only: also write one 'where was "
                        "the model looking' overlay per picture (heatmaps.zip)."
                        " Indicative, not proof; costs one extra model pass "
                        "per picture (V102 P8)")
    s.add_argument("--max-credits", type=int, default=0, metavar="N",
                   help="batch lane: refuse before starting if the hold would "
                        "be above N")
    s.add_argument("--run-again", action="store_true",
                   help="batch lane: predict even if the same input, model and "
                        "settings already ran and its files still exist (pays again)")
    s.add_argument("-o", "--out", default=".", metavar="PATH",
                   help="folder for the files this writes (default: this folder)")
    s.add_argument("--show", type=int, default=20, metavar="N",
                   help="how many detections to print (default 20)")
    add_spend(s)
    add_common(s)
    s.set_defaults(run=cmd_predict)

    s = subs.add_parser("detect",
                        help="the PUBLIC API: one picture through POST /detect/ "
                             "(1 credit/call effective minimum vs nominal per-image rate; SPENDS CREDITS; API key only); "
                             "--info: live effective single-call cost & limits")
    s.add_argument("-p", "--project", default="", metavar="NAME",
                   help="project name (or id); needed except with --info")
    src = s.add_mutually_exclusive_group(required=True)
    src.add_argument("--info", action="store_true",
                     help="live effective single-call cost vs nominal per-picture rate, rate limit, size cap, and retention; spends nothing")
    src.add_argument("-i", "--image", metavar="PATH", help="a picture on your disk")
    src.add_argument("--image-url", metavar="URL", help="a PUBLIC http(s) link to a picture")
    s.add_argument("-m", "--model", default="", metavar="NAME",
                   help="which trained model (name, id or 'latest'). Default: the "
                        "project default model, else its newest")
    s.add_argument("-c", "--conf", type=float, default=0.25, metavar="0-1",
                   help="keep detections this confident or better (default 0.25)")
    s.add_argument("--imgsz", type=int, default=None, metavar="PX",
                   help="inference image size (default: the selected model's trained resolution)")
    s.add_argument("--classes", default="", metavar="A,B", help="only these class names")
    s.add_argument("--annotated", action="store_true",
                   help="also produce the picture with boxes drawn (annotated zip)")
    s.add_argument("-o", "--out", default=".", metavar="PATH",
                   help="folder for the files this writes (default: this folder)")
    add_spend(s)
    add_common(s)
    s.set_defaults(run=cmd_detect)

    s = subs.add_parser("runs",
                        help="your predict runs (newest first) and where their files are")
    s.add_argument("-p", "--project", default="", metavar="NAME|ID",
                   help="only this project (name, id or unique part of a name)")
    s.add_argument("-m", "--model", default="", metavar="NAME",
                   help="only runs of this model (needs -p; name, id or 'latest')")
    s.add_argument("-n", "--limit", type=int, default=20, metavar="N",
                   help="how many to list (default 20, max 200)")
    add_common(s)
    s.set_defaults(run=cmd_runs)

    s = subs.add_parser("results",
                        help="summary + the three files of a finished predict job")
    s.add_argument("job", type=int, metavar="JOB", help="the predict job id")
    s.add_argument("-o", "--out", default="", metavar="PATH",
                   help="download the files into this folder (default: print "
                        "the summary only)")
    add_common(s)
    s.set_defaults(run=cmd_results)

    s = subs.add_parser(
        "upload", help="send a folder of images (and labels) to a project",
        description="Upload a dataset folder.\n\n"
                    "The layout is DETECTED — you do not say whether you have "
                    "labels.\nIf the folder holds YOLO .txt files next to the "
                    "images (in any of the\nusual nestings), the annotations "
                    "are imported with the images. If it\nholds only "
                    "pictures, the pictures are imported.\n\n"
                    "Splits come from the folder names: images/train/…, "
                    "train/images/…,\nvalid/…, test/…. Use --split to send "
                    "just one of them.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    s.add_argument("folder", metavar="FOLDER",
                   help="the dataset folder. Quote it if it has spaces.")
    add_project(s)
    s.add_argument("--split", default="", choices=("train", "val", "test"),
                   help="send only this split (default: all of them)")
    s.add_argument("--create", action="store_true",
                   help="create a new non-numeric project if it does not exist")
    s.add_argument("-y", "--yes", action="store_true",
                   help="do not ask before uploading")
    s.add_argument("--no-wait", action="store_true",
                   help="queue the import and exit")
    s.add_argument("--chunk-mb", type=int, default=0, metavar="MB",
                   help="part size in MB (1-90; default: the server's, 64)")
    s.add_argument("--parallel", type=int, default=1, metavar="N",
                   help="send N parts at once (default 1; 3 is a good choice "
                        "on a fast link)")
    add_common(s)
    s.set_defaults(run=cmd_upload)

    s = subs.add_parser("export",
                        help="build a dataset archive and download it")
    add_project(s)
    s.add_argument("-o", "--out", default=".", metavar="DIR",
                   help="folder (or a .zip filename) to save into")
    s.add_argument("--format", default="yolo", metavar="FMT",
                   choices=list(Trainox.EXPORT_FORMATS),
                   help="one of: " + ", ".join(Trainox.EXPORT_FORMATS)
                        + "  (default yolo)")
    s.add_argument("--version", dest="dataset_version", default="", metavar="V",
                   help="export exactly this dataset version (3, v3, #41 or latest) instead of the current rows")
    # --no-images rather than --images: the useful thing to type is the
    # unusual choice, and `include_images` defaults to true on the server.
    s.add_argument("--no-images", dest="images", action="store_false",
                   default=True,
                   help="labels only — much smaller, and enough to inspect "
                        "the annotations")
    s.add_argument("--boxes-as-polygons", action="store_true",
                   help="with --format yolo_seg: write each box as a "
                        "4-corner shape when the project has no real masks")
    s.add_argument("--include-rejected", dest="include_rejected", action="store_true",
                   help="also use the pictures of series marked Rejected, for THIS run only "
                        "(V102.14.8; the decision is recorded on the job and in the archive)")
    s.add_argument("--job", type=int, default=0, metavar="JOB_ID",
                   help="download an existing export job instead of starting a new one")
    s.add_argument("--wait", action="store_true",
                   help="wait for completion and download (default unless --no-wait is given)")
    s.add_argument("--no-wait", action="store_true",
                   help="queue it and exit instead of waiting")
    add_common(s)
    add_idem(s)
    s.set_defaults(run=cmd_export)

    s = subs.add_parser("backup",
                        help="copy a project to disk in YOLO layout")
    add_project(s)
    s.add_argument("-o", "--out", default=".", metavar="DIR")
    s.add_argument("--no-images", dest="images", action="store_false",
                   default=True, help="labels and class names only")
    add_common(s)
    s.set_defaults(run=cmd_backup)

    s = subs.add_parser("usage", help="where your credits went")
    s.add_argument("--days", type=int, default=30, metavar="N",
                   help="window for the breakdown (default 30)")
    s.add_argument("--ledger", action="store_true",
                   help="print the raw transaction rows instead")
    s.add_argument("--limit", type=int, default=20, metavar="N",
                   help="with --ledger, how many rows")
    add_common(s)
    s.set_defaults(run=cmd_usage)

    s = subs.add_parser("estimate",
                        help="what a training run would cost (free, spends nothing)")
    add_project(s)
    s.add_argument("-e", "--epochs", type=int, default=None, metavar="N",
                   help="passes over the data, 1-300 (default 50)")
    s.add_argument("-m", "--variant", default=DEFAULT_VARIANT, metavar="SIZE",
                   choices=MODEL_TIER_CHOICES,
                   help="model size tier fast|balanced|accurate (aliases: n/s/m/l/x; default fast)")
    s.add_argument("--task", default="detect",
                   choices=("detect", "segment", "segmentation-medical", "classification"),
                   help="must match the project's task/modality (incompatible tasks return 409 task_mismatch)")
    s.add_argument("--arch", default="",
                   choices=("", "dfine_nano", "dfine_small", "dfine_large",
                            "maskrcnn_mobilenet_v3_large_fpn_v2", "maskrcnn_resnet50_fpn_v2",
                            "mobilenet_v3_large", "convnext_tiny", "scratch_cnn",
                            "unet2d", "unet_scratch", "resnet34_unet"),
                   help="optional explicit architecture override")
    s.add_argument("--imgsz", type=int, default=None, metavar="PX",
                   help="image size (default: task default 640/256/128)")
    s.add_argument("--lr0", type=float, default=None, metavar="LR",
                   help="optional initial learning rate in [1e-6, 0.05] (omit for the task default)")
    add_common(s)
    s.set_defaults(run=cmd_estimate)

    # ---- v96 medical -----------------------------------------------------
    med = subs.add_parser("medical", help="medical imaging: terms, DICOM import, reports (research use only)")
    mv = med.add_subparsers(dest="group", metavar="VERB")
    med.set_defaults(run=lambda a: (med.print_help(), BAD_USAGE)[1])

    t = mv.add_parser("terms", help="show or accept the de-identification terms")
    t.add_argument("verb", choices=["show", "accept"], nargs="?", default="show")
    t.add_argument("-p", "--project", required=True)
    t.add_argument("-y", "--yes", action="store_true")
    add_common(t)
    t.set_defaults(run=cmd_medical_terms)

    im = mv.add_parser("import", help="import a DICOM zip or folder (de-identified on the server)")
    im.add_argument("--via-storage", action="store_true",
                    help="large files: upload the bytes to storage first (a presigned PUT), then import by key")
    im.add_argument("kind", choices=["dicom", "nifti", "video", "wsi"])
    im.add_argument("source", help="a .zip, a single file, or a folder (zipped here)")
    im.add_argument("-p", "--project", required=True)
    im.add_argument("--dataset", default="", help="dataset name, id or split (default: train)")
    im.add_argument("--window", default="", help="CT preset: lung | bone | soft_tissue | brain | auto (default: the file's)")
    im.add_argument("--windows", default="", help="several windows at once, comma list → one picture per window of the same slice (CT)")
    im.add_argument("--axis", default="", help="nifti: axial (default) | coronal | sagittal")
    im.add_argument("--labels", default="", help="nifti: a label volume (segmentation mask) beside the image volume")
    im.add_argument("--class-map", default="", dest="class_map", help='nifti: JSON file {"1": "liver", "2": "tumour"} naming the label values')
    im.add_argument("--stride-s", type=float, default=None, dest="stride_s", help="video: keep one frame every N seconds (default 1.0)")
    im.add_argument("--every-n", type=int, default=None, dest="every_n", help="video: keep every Nth frame instead of a time stride")
    im.add_argument("--max-frames", type=int, default=None, dest="max_frames", help="video: stop after this many kept frames (server cap applies)")
    im.add_argument("--auto-release", action="store_true", help="release without the report step")
    im.add_argument("--wait", action="store_true", help="watch until it ends; exit 0 done, 2 partial, 3 failed, 4 cancelled")
    im.add_argument("-y", "--yes", action="store_true", help="accept the terms without asking")
    add_common(im)
    add_idem(im)
    im.set_defaults(run=cmd_medical_import)

    ims = mv.add_parser("imports", help="list | show | cancel | release | report  (put the ID right after the verb: imports show 12 -p NAME)")
    ims.add_argument("verb", choices=["list", "show", "cancel", "release", "report"])
    ims.add_argument("id", type=int, nargs="?", default=0)
    ims.add_argument("-p", "--project", required=True)
    ims.add_argument("--status", default="", help="filter the list: queued,running,done,partial,failed,cancelled")
    ims.add_argument("--include-flagged", action="store_true", help="release pictures flagged for burned-in text too")
    ims.add_argument("-o", "--out", default="", help="report: save the JSON here")
    add_common(ims)
    ims.set_defaults(run=cmd_medical_imports)

    se = subs.add_parser("series", help="series of a medical project: list | show | rename | delete, and (V102 P4) "
                                        "view | planes | plane | crosshair | measure | finding | review")
    sev = se.add_subparsers(dest="verb", metavar="VERB")
    for verb, text in (("list", "every series of this project"),
                       ("show", "one series: its geometry, window and pictures in order"),
                       ("rename", "give a series another label"),
                       ("delete", "purge a series and its pictures (irreversible)")):
        c = sev.add_parser(verb, help=text)
        if verb != "list":
            c.add_argument("id", type=int, nargs="?", default=0, metavar="ID")
        c.add_argument("-p", "--project", required=True)
        if verb == "rename":
            c.add_argument("--label", default="", help="the new label")
        if verb == "delete":
            c.add_argument("-y", "--yes", action="store_true")
        add_common(c)
        c.set_defaults(run=cmd_series, verb=verb, label="", yes=False, id=0)

    ev = subs.add_parser("eval", help="the held-out evaluation report of a model (json | --csv | --cite)")
    ev.add_argument("verb", choices=["report"], nargs="?", default="report")
    ev.add_argument("-m", "--model", required=True, help="a model id, or a name inside -p")
    ev.add_argument("-p", "--project", default="")
    ev.add_argument("--csv", action="store_true")
    ev.add_argument("--cite", action="store_true")
    ev.add_argument("-o", "--out", default="")
    add_common(ev)
    ev.set_defaults(run=cmd_eval)

    s = subs.add_parser("status", help="what is running")
    s.add_argument("-p", "--project", default="", metavar="NAME")
    s.add_argument("--job", type=int, default=0, metavar="ID",
                   help="one job instead of the list")
    s.add_argument("-f", "--follow", action="store_true",
                   help="with --job, watch it to the end")
    s.add_argument("--limit", type=int, default=20, metavar="N")
    # The library has taken these two since v76; nothing passed them, so the
    # only way to find one failed training run among forty jobs was to read.
    s.add_argument("--status", default="", metavar="STATE",
                   help="queued | running | succeeded | failed | canceled, "
                        "or 'active' for anything not finished")
    s.add_argument("--kind", default="", metavar="KIND",
                   help="train | auto_label | auto_segment | export_dataset | "
                        "import_dataset")
    add_common(s)
    s.set_defaults(run=cmd_status)

    s = subs.add_parser("cancel", help="stop a running job")
    s.add_argument("job_id", help="a job id or medical-<n>")
    s.add_argument("-y", "--yes", action="store_true")
    add_common(s)
    s.set_defaults(run=cmd_cancel)

    # V100 T3 — one door for every kind of import (dataset zip, images zip, medical).
    imp = subs.add_parser("import", help="imports of any kind: status ID [--watch]  (ID = a job id, or medical-<n>)")
    iv = imp.add_subparsers(dest="verb")
    s = iv.add_parser("status", help="where an import stands: progress, queue position, ETA, next actions. "
                                    "Example: import status medical-12 --watch")
    s.add_argument("id", help="a job id (dataset / images zip import) or medical-<n> (a medical import)")
    s.add_argument("--watch", action="store_true", help="follow it to the end (exit 0 done, 3 failed / canceled)")
    add_common(s)  # --json comes with add_common since V100 T9
    add_idem(s)
    s.set_defaults(run=cmd_import)
    s = iv.add_parser("discard", help="throw away the kept archive of a stopped zip import")
    s.add_argument("id", help="the import job id")
    add_common(s)
    add_idem(s)
    s.set_defaults(run=cmd_import)
    imp.set_defaults(run=cmd_import, verb="")

    # ---- V100 T9 — parity with the pages ---------------------------------
    # project show / scope
    c = pv.add_parser("show", help="one project's counts, model and modality")
    add_project(c)
    add_common(c)
    c.set_defaults(run=cmd_project_show)
    c = pv.add_parser("scope", help="how many pictures a run would touch, before starting it")
    add_project(c)
    c.add_argument("--kind", default="auto_label", choices=("auto_label", "auto_segment", "train", "predict"))
    c.add_argument("--scope", default="unlabeled", help="unlabeled (default) | all | …")
    c.add_argument("--splits", default="", help="comma list: train,val,test")
    add_common(c)
    c.set_defaults(run=cmd_project_scope)
    # models: parity flags
    s = subs.choices["models"]
    s.add_argument("--activate", metavar="ID", default=None,
                   help="alias for `models set-default`: make this trained model the project default for Auto-Label, Auto-Seg, and /detect/ (needs -p); 'none' clears it")
    s.add_argument("--upload", metavar="FILE", default=None,
                   help="alias for `models upload`: upload your own permissive .safetensors weights as a model of the project (needs -p)")
    # runs: delete a predict input
    subs.choices["runs"].add_argument("--delete-input", metavar="ID", default=None,
                                      help="delete one uploaded predict input before it expires")

    # datasets
    ds = subs.add_parser("datasets", help="the datasets of a project; create / clear one",
                         description="Datasets of a project.\n\n  datasets -p NAME\n  datasets create -p NAME DATASET [--split train]\n  datasets clear -p NAME DATASET -y",
                         formatter_class=argparse.RawDescriptionHelpFormatter)
    ds.add_argument("-p", "--project", default="", metavar="NAME", help="the project (name or id)")
    add_common(ds)
    ds.set_defaults(run=cmd_datasets, verb="")
    dv = ds.add_subparsers(dest="verb", metavar="VERB")
    c = dv.add_parser("create", help="make a dataset")
    add_project(c)
    c.add_argument("name", metavar="DATASET")
    c.add_argument("--split", default="", choices=("", "train", "val", "test"), help="which split its pictures belong to")
    add_common(c)
    c.set_defaults(run=cmd_datasets)
    c = dv.add_parser("clear", help="remove every picture from a dataset (REVERSIBLE through the archive)")
    add_project(c)
    c.add_argument("dataset", metavar="DATASET", help="name or id")
    c.add_argument("-y", "--yes", action="store_true")
    add_common(c)
    c.set_defaults(run=cmd_datasets)

    # classes
    cl = subs.add_parser("classes", help="the classes of a project; add / rename / delete",
                         description="Classes of a project.\n\n  classes -p NAME\n  classes add -p NAME CLASS [--color #22c55e]\n  classes rename ID NEW_NAME\n  classes delete ID [ID …] -y",
                         formatter_class=argparse.RawDescriptionHelpFormatter)
    cl.add_argument("-p", "--project", default="", metavar="NAME", help="the project (name or id)")
    add_common(cl)
    cl.set_defaults(run=cmd_classes, verb="")
    cv = cl.add_subparsers(dest="verb", metavar="VERB")
    c = cv.add_parser("add", help="add a class")
    add_project(c)
    c.add_argument("name", metavar="CLASS")
    c.add_argument("--color", default="", metavar="#RRGGBB")
    add_common(c)
    c.set_defaults(run=cmd_classes)
    c = cv.add_parser("rename", help="rename a class (and/or recolour it)")
    c.add_argument("class_id", metavar="ID", type=int)
    c.add_argument("name", metavar="NEW_NAME")
    c.add_argument("--color", default="", metavar="#RRGGBB")
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_classes)
    c = cv.add_parser("delete", help="delete classes AND their labels")
    c.add_argument("class_ids", metavar="ID", nargs="+")
    c.add_argument("-y", "--yes", action="store_true")
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_classes)

    # images
    im = subs.add_parser("images", help="list pictures (a saved list, boxes / masks); delete, move, restore them (upload is `upload`)",
                         description="Pictures.\n\n  images -p NAME [-d DATASET] [-n 50] [--filter TOKEN] [--has boxes|masks|both|neither|empty]\n  images counts -p NAME [-d DATASET] [--filter TOKEN]\n  images filter-show TOKEN\n  images filter-create -p NAME (--ids 1,2 | --status needs_review | --series ID) [-d DATASET]\n  images delete ID [ID …] -y [--confirm-heldout]\n  images move ID [ID …] -p NAME --to DATASET [--confirm]\n  images restore ID [ID …]\n  images archived -p NAME",
                         formatter_class=argparse.RawDescriptionHelpFormatter)
    im.add_argument("-p", "--project", default="", metavar="NAME", help="the project (name or id)")
    im.add_argument("-d", "--dataset", default="", metavar="DATASET", help="only this dataset (name or id)")
    im.add_argument("-n", "--limit", type=int, default=50, metavar="N")
    im.add_argument("--filter", default="", metavar="TOKEN", help="a saved list (a health finding's filter_token): only its pictures, in its order")
    im.add_argument("--has", default="", choices=["", "boxes", "masks", "both", "neither", "empty"], metavar="KIND",
                    help="boxes | masks | both | neither | empty (declared empty)")
    add_common(im)
    im.set_defaults(run=cmd_images, verb="")
    ivv = im.add_subparsers(dest="verb", metavar="VERB")
    c = ivv.add_parser("counts", help="how many pictures have boxes / masks / both / neither / are declared empty")
    add_project(c)
    c.add_argument("-d", "--dataset", default="", metavar="DATASET")
    c.add_argument("--filter", default="", metavar="TOKEN")
    add_common(c)
    c.set_defaults(run=cmd_images)
    c = ivv.add_parser("filter-show", help="what a saved-list token stands for (pictures, splits, expiry, out of date?)")
    c.add_argument("token", metavar="TOKEN")
    add_common(c)
    c.set_defaults(run=cmd_images)
    c = ivv.add_parser("filter-create", help="mint a saved list from ids, a review status or a series")
    add_project(c)
    c.add_argument("--ids", default="", metavar="ID,ID", help="picture ids, in the order to walk them")
    c.add_argument("--status", default="", metavar="STATUS", help="needs_review | approved | rejected | labeled | unlabeled")
    c.add_argument("--series", default="", metavar="ID", help="a series id (slice order)")
    c.add_argument("-d", "--dataset", default="", metavar="DATASET", help="scope the list to one dataset")
    c.add_argument("--label", default="", metavar="TEXT")
    add_common(c)
    c.set_defaults(run=cmd_images)
    c = ivv.add_parser("delete", help="delete pictures and their labels (val/test need --confirm-heldout)")
    c.add_argument("image_ids", metavar="ID", nargs="+")
    c.add_argument("-y", "--yes", action="store_true")
    c.add_argument("--confirm-heldout", action="store_true", help="yes, even a val / test picture")
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_images)
    c = ivv.add_parser("move", help="move pictures to another dataset of the project")
    c.add_argument("image_ids", metavar="ID", nargs="+")
    add_project(c)
    c.add_argument("--to", required=True, metavar="DATASET", help="the target dataset (name or id)")
    c.add_argument("--confirm", action="store_true", help="yes, even across a held-out split")
    add_common(c)
    c.set_defaults(run=cmd_images)
    c = ivv.add_parser("upload", help="upload single pictures into a dataset (a whole folder: `upload`)")
    c.add_argument("files", metavar="FILE", nargs="+")
    add_project(c)
    c.add_argument("-d", "--dataset", required=True, metavar="DATASET", help="name or id")
    add_common(c)
    c.set_defaults(run=cmd_images)
    c = ivv.add_parser("restore", help="bring archived pictures back")
    c.add_argument("image_ids", metavar="ID", nargs="+")
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_images)
    c = ivv.add_parser("archived", help="the archived pictures of a project")
    add_project(c)
    c.add_argument("-n", "--limit", type=int, default=50, metavar="N")
    add_common(c)
    c.set_defaults(run=cmd_images)

    # labels
    lb = subs.add_parser("labels", help="the labels of a picture; add a box / polygon by coordinates; set-class; delete",
                         description="Labels, by coordinates (0–1 of the picture).\n\n  labels list IMAGE_ID\n  labels add-box IMAGE_ID --class CLASS_ID --xywh 0.5 0.5 0.2 0.3\n  labels add-polygon IMAGE_ID --class CLASS_ID --points \"0.1,0.1 0.5,0.1 0.5,0.6\"\n  labels update LABEL_ID [--class CLASS_ID] [--xywh …]\n  labels set-class --to CLASS_ID [--from CLASS_ID] [-p NAME -d DATASET | --images IDS | --ids IDS]\n  labels delete LABEL_ID [LABEL_ID …]\n\nDrawing by hand is the studio's job: `label open IMAGE_ID` prints its page.",
                         formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common(lb)
    lb.set_defaults(run=lambda a, _g=lb: (_g.print_help(), BAD_USAGE)[1], verb="")
    lv = lb.add_subparsers(dest="verb", metavar="VERB")
    c = lv.add_parser("list", help="the labels of one picture")
    c.add_argument("image_id", metavar="IMAGE_ID", type=int)
    add_common(c)
    c.set_defaults(run=cmd_labels)
    c = lv.add_parser("add-box", help="a bounding box by coordinates")
    c.add_argument("image_id", metavar="IMAGE_ID", type=int)
    c.add_argument("--class", dest="class_id", required=True, metavar="CLASS_ID")
    c.add_argument("--xywh", required=True, nargs="+", metavar="N", help="x_center y_center width height, each 0–1")
    add_common(c)
    c.set_defaults(run=cmd_labels)
    c = lv.add_parser("add-polygon", help="a mask outline by coordinates")
    c.add_argument("image_id", metavar="IMAGE_ID", type=int)
    c.add_argument("--class", dest="class_id", required=True, metavar="CLASS_ID")
    c.add_argument("--points", required=True, metavar='"x,y x,y …"', help="at least three x,y pairs, each 0–1")
    add_common(c)
    c.set_defaults(run=cmd_labels)
    c = lv.add_parser("update", help="change a label's class and/or box")
    c.add_argument("label_id", metavar="LABEL_ID", type=int)
    c.add_argument("--class", dest="class_id", default="", metavar="CLASS_ID")
    c.add_argument("--xywh", default="", nargs="*", metavar="N")
    add_common(c)
    c.set_defaults(run=cmd_labels)
    c = lv.add_parser("set-class", help="change the class of many labels at once")
    c.add_argument("--to", required=True, metavar="CLASS_ID")
    c.add_argument("--from", dest="from_class", default="", metavar="CLASS_ID")
    c.add_argument("-p", "--project", default="", metavar="NAME")
    c.add_argument("-d", "--dataset", default="", metavar="DATASET")
    c.add_argument("--images", nargs="*", default=[], metavar="IMAGE_ID")
    c.add_argument("--ids", nargs="*", default=[], metavar="LABEL_ID")
    add_common(c)
    c.set_defaults(run=cmd_labels)
    c = lv.add_parser("delete", help="delete labels")
    c.add_argument("label_ids", metavar="LABEL_ID", nargs="+")
    add_common(c)
    c.set_defaults(run=cmd_labels)

    # label open — the studio link
    g_lbl = subs.add_parser("label", help="open: print the boxes studio page of one picture (the part that needs a browser)")
    add_common(g_lbl)
    gv_lbl = g_lbl.add_subparsers(dest="verb", metavar="VERB")
    g_lbl.set_defaults(run=lambda a, _g=g_lbl: (_g.print_help(), BAD_USAGE)[1])
    c = gv_lbl.add_parser("open", help="print (and with --open, open) the boxes studio URL for a picture")
    c.add_argument("image_id", metavar="IMAGE_ID", type=int)
    c.add_argument("--open", action="store_true", help="also open it in the default browser")
    c.add_argument("--app-url", default="", metavar="URL", help="the web app's origin when it is not this server (TRAINOX_APP_URL)")
    add_common(c)
    c.set_defaults(run=cmd_studio, studio="label")

    # seg — Smart Select (SAM 2.1) interactive segmentation + studio link (G2.8 P2-06)
    g_seg = subs.add_parser("seg", help="Smart Select (SAM 2.1) interactive masks: preview, status, refine, assign, discard, open")
    add_common(g_seg)
    gv_seg = g_seg.add_subparsers(dest="verb", metavar="VERB")
    g_seg.set_defaults(run=lambda a, _g=g_seg: (_g.print_help(), BAD_USAGE)[1])

    c = gv_seg.add_parser("open", help="print (and with --open, open) the masks studio URL for a picture")
    c.add_argument("image_id", metavar="IMAGE_ID", type=int)
    c.add_argument("--open", action="store_true", help="also open it in the default browser")
    c.add_argument("--app-url", default="", metavar="URL", help="the web app's origin when it is not this server (TRAINOX_APP_URL)")
    add_common(c)
    c.set_defaults(run=cmd_studio, studio="seg")

    c = gv_seg.add_parser("preview", help="run a SAM 2.1 Smart Select draft preview on one image (never writes Label rows)")
    c.add_argument("image_id", metavar="IMAGE_ID", type=int, help="target picture id")
    c.add_argument("-p", "--project", default="", metavar="PROJECT", help="optional project guard (name or id)")
    c.add_argument("-d", "--dataset", default="", metavar="DATASET", help="optional dataset guard (name or id)")
    c.add_argument("--point", action="append", default=[], metavar="X,Y[:pos|neg]",
                   help="normalized [0..1] click point; repeat for multiple points (default positive)")
    c.add_argument("--box", default="", metavar="X1,Y1,X2,Y2", help="normalized [0..1] box prompt")
    c.add_argument("--model", default="sam2.1_hiera_small", metavar="MODEL_KEY",
                   help="Smart Select model key (default sam2.1_hiera_small)")
    c.add_argument("--wait", action="store_true", help="wait for the mask result (default unless --no-wait is given)")
    c.add_argument("--no-wait", action="store_true", help="return immediately after queueing the draft request")
    c.add_argument("--timeout", type=float, default=45.0, metavar="SECONDS", help="wait timeout in seconds (default 45)")
    add_common(c)
    add_idem(c)
    c.set_defaults(run=cmd_seg_preview)

    c = gv_seg.add_parser("status", help="read status, polygons, bbox, cleanup diagnostics, and provenance of a Smart Select request")
    c.add_argument("request_id", metavar="REQUEST_ID", type=int, help="Smart Select request id")
    c.add_argument("-p", "--project", default="", metavar="PROJECT", help="optional project guard (name or id)")
    c.add_argument("-d", "--dataset", default="", metavar="DATASET", help="optional dataset guard (name or id)")
    c.add_argument("--image-id", type=int, default=None, metavar="IMAGE_ID", help="optional image guard")
    c.add_argument("--wait", action="store_true", help="poll until the request reaches a terminal status")
    c.add_argument("--timeout", type=float, default=45.0, metavar="SECONDS", help="wait timeout in seconds (default 45)")
    add_common(c)
    c.set_defaults(run=cmd_seg_status)

    c = gv_seg.add_parser("refine", help="refine an existing Smart Select draft with additional positive/negative points or a box")
    c.add_argument("request_id", metavar="REQUEST_ID", type=int, help="previous Smart Select request id")
    c.add_argument("-p", "--project", default="", metavar="PROJECT", help="optional project guard (name or id)")
    c.add_argument("-d", "--dataset", default="", metavar="DATASET", help="optional dataset guard (name or id)")
    c.add_argument("--image-id", type=int, default=None, metavar="IMAGE_ID", help="optional image guard")
    c.add_argument("--point", action="append", default=[], metavar="X,Y[:pos|neg]",
                   help="normalized [0..1] refinement click (e.g. 0.4,0.5:neg); repeat for multiple points")
    c.add_argument("--box", default="", metavar="X1,Y1,X2,Y2", help="updated normalized [0..1] box prompt")
    c.add_argument("--replace-points", action="store_true", help="replace prior prompt points instead of appending")
    c.add_argument("--wait", action="store_true", help="wait for the refined mask result (default unless --no-wait is given)")
    c.add_argument("--no-wait", action="store_true", help="return immediately after queueing the refinement")
    c.add_argument("--timeout", type=float, default=45.0, metavar="SECONDS", help="wait timeout in seconds (default 45)")
    add_common(c)
    add_idem(c)
    c.set_defaults(run=cmd_seg_refine)

    c = gv_seg.add_parser("assign", help="commit a succeeded Smart Select draft to ground-truth Label rows (never auto-approves)")
    c.add_argument("request_id", metavar="REQUEST_ID", type=int, help="succeeded Smart Select request id")
    c.add_argument("--class", dest="cls", required=True, metavar="CLASS", help="target class id or class name")
    c.add_argument("-p", "--project", default="", metavar="PROJECT", help="optional project guard (name or id)")
    c.add_argument("-d", "--dataset", default="", metavar="DATASET", help="optional dataset guard (name or id)")
    c.add_argument("--image-id", type=int, default=None, metavar="IMAGE_ID", help="optional image guard")
    c.add_argument("--create-class", action="store_true", help="create the class in the project if it does not exist")
    c.add_argument("--labels-version", type=int, default=None, metavar="V",
                   help="optional optimistic concurrency guard (X-Labels-Version)")
    add_common(c)
    add_idem(c)
    c.set_defaults(run=cmd_seg_assign)

    c = gv_seg.add_parser("discard", help="cancel an active Smart Select request or discard an uncommitted draft")
    c.add_argument("request_id", metavar="REQUEST_ID", type=int, help="Smart Select request id to cancel or discard")
    c.add_argument("-p", "--project", default="", metavar="PROJECT", help="optional project guard (name or id)")
    c.add_argument("-d", "--dataset", default="", metavar="DATASET", help="optional dataset guard (name or id)")
    c.add_argument("--image-id", type=int, default=None, metavar="IMAGE_ID", help="optional image guard")
    add_common(c)
    c.set_defaults(run=cmd_seg_discard)

    # review
    rv_p = subs.add_parser("review", help="the auto-label / auto-seg review queue: counts; approve / reject pictures; edit a suggestion",
                           description="Review what a model suggested.\n\n  review -p NAME [--kind label|seg]\n  review approve IMAGE_ID [IMAGE_ID …] [--kind seg] [--mode merge|replace]\n  review reject IMAGE_ID [IMAGE_ID …] [--kind seg]\n  review edit SUGGESTION_ID [--class CLASS_ID] [--xywh …] [--kind seg]\n\n`approve` (the older command) approves above a confidence in bulk.",
                           formatter_class=argparse.RawDescriptionHelpFormatter)
    rv_p.add_argument("-p", "--project", default="", metavar="NAME", help="the project (name or id)")
    rv_p.add_argument("--kind", default="label", choices=("label", "seg"))
    add_common(rv_p)
    rv_p.set_defaults(run=cmd_review, verb="")
    rvv = rv_p.add_subparsers(dest="verb", metavar="VERB")
    c = rvv.add_parser("approve", help="turn every pending suggestion of these pictures into labels")
    c.add_argument("image_ids", metavar="IMAGE_ID", nargs="+")
    c.add_argument("--kind", default="label", choices=("label", "seg"))
    c.add_argument("--mode", default="merge", choices=("merge", "replace"))
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_review)
    c = rvv.add_parser("reject", help="throw away the pending suggestions of these pictures")
    c.add_argument("image_ids", metavar="IMAGE_ID", nargs="+")
    c.add_argument("--kind", default="label", choices=("label", "seg"))
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_review)
    # V101 F11 — the label-status workflow (approve / reject above are the model-suggestion review of v82)
    c = rvv.add_parser("list", help="pictures by label status (needs_review by default) and 'N of M reviewed'")
    c.add_argument("--status", default="needs_review",
                   choices=("needs_review", "approved", "rejected", "labeled", "unlabeled"))
    c.add_argument("--limit", type=int, default=50)
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_review_status)
    c = rvv.add_parser("mark", help="set the label status of pictures: --as needs_review|approved|rejected|labeled")
    c.add_argument("image_ids", metavar="IMAGE_ID", nargs="*", help="picture ids (or a comma list)")
    c.add_argument("--as", dest="as_status", required=True, choices=("needs_review", "approved", "rejected", "labeled"))
    c.add_argument("--comment", default="", help="one line; required with --as rejected")
    c.add_argument("--series", type=int, default=0, help="every slice of this series instead of ids")
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_review_status)
    c = rvv.add_parser("history", help="who changed a picture's label status, when, from → to, with the comment")
    c.add_argument("image_id", metavar="IMAGE_ID", type=int)
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_review_status)
    c = rvv.add_parser("edit", help="change a pending suggestion's class and/or box before approving")
    c.add_argument("suggestion_id", metavar="SUGGESTION_ID", type=int)
    c.add_argument("--class", dest="class_id", default="", metavar="CLASS_ID")
    c.add_argument("--xywh", default="", nargs="*", metavar="N")
    c.add_argument("--kind", default="label", choices=("label", "seg"))
    c.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    add_common(c)
    c.set_defaults(run=cmd_review)

    # archive (bulk restore; `project restore` does one project)
    ar = subs.add_parser("archive", help="bring archived projects or pictures back",
                         description="Restore from the archive.\n\n  archive restore-projects ID [ID …]\n  archive restore-images ID [ID …]\n\nDeleting forever is not available to API keys (see `project delete --help`).",
                         formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common(ar)
    ar.set_defaults(run=cmd_archive, verb="", ids=[])
    av = ar.add_subparsers(dest="verb", metavar="VERB")
    for verb_name, what in (("restore-projects", "projects"), ("restore-images", "pictures")):
        c = av.add_parser(verb_name, help=f"bring archived {what} back")
        c.add_argument("ids", metavar="ID", nargs="+")
        add_common(c)
        c.set_defaults(run=cmd_archive)

    # V101 F1 — dataset health check
    hl = subs.add_parser("health", help="dataset health check: show | refresh  (exit 2 when a HIGH finding exists)")
    hv = hl.add_subparsers(dest="verb")
    for verb, text in (("show", "the latest report (never computes)"), ("refresh", "compute the report again (free)")):
        c = hv.add_parser(verb, help=text)
        add_project(c)
        c.add_argument("-d", "--dataset", default="", metavar="DATASET", help="one dataset (name or id) instead of the project")
        if verb == "refresh":
            c.add_argument("--no-wait", action="store_true", help="do not wait for a large report to finish")
        add_common(c)
        c.set_defaults(run=cmd_health)

    # V101 F2 — automatic split
    sp = subs.add_parser("split", help="automatic train / valid / test split: preview | apply | undo")
    sv = sp.add_subparsers(dest="verb")
    for verb, text in (("preview", "show the plan (counts, class table, warnings); changes nothing"),
                       ("apply", "apply the plan (moves rows only; undo within the window)"),
                       ("undo", "undo the latest automatic split")):
        c = sv.add_parser(verb, help=text)
        add_project(c)
        if verb != "undo":
            c.add_argument("--ratio", default="70/20/10", help="train/valid/test percentages (default 70/20/10)")
            c.add_argument("--seed", type=int, default=None, help="default: the project id (stored with the split)")
            c.add_argument("--include-negatives", action="store_true", help="also split pictures marked as empty")
            c.add_argument("--keep-test", action="store_true", help="keep the existing test split frozen; split the rest")
        if verb == "apply":
            c.add_argument("--confirm-replace-test", action="store_true", help="allow changing a non-empty test split")
            c.add_argument("-y", "--yes", action="store_true")
        if verb == "undo":
            # dest is NOT "run": every command parser keeps its function under args.run (set_defaults below)
            c.add_argument("--run", dest="split_run", type=int, default=None, metavar="ID", help="a split run id (default: the latest)")
        add_common(c)
        c.set_defaults(run=cmd_split)

    # V101 F3 — dataset versions
    vp = subs.add_parser("version", help="dataset versions: list | create | show | export")
    vv = vp.add_subparsers(dest="verb")
    for verb, text in (("list", "the project's versions, newest first"),
                       ("create", "freeze the current labeled pictures and labels as a new version"),
                       ("show", "one version: split table, classes, missing pictures, difference from the previous"),
                       ("export", "export exactly one version (byte-reproducible archive)")):
        c = vv.add_parser(verb, help=text)
        add_project(c)
        if verb == "create":
            c.add_argument("--name", default="")
            c.add_argument("--note", default="")
            c.add_argument("--include-rejected", dest="include_rejected", action="store_true",
                           help="freeze the pictures of series marked Rejected into this version too "
                                "(V102.14.8; recorded on the version)")
        if verb in ("show", "export"):
            c.add_argument("version_ref", nargs="?", default="latest", metavar="VERSION",
                           help="dataset version reference: database ID ('9' or '#9'), sequence number ('v1'), or 'latest' (default)")
        if verb == "export":
            c.add_argument("--format", default="yolo", choices=list(Trainox.EXPORT_FORMATS))
            c.add_argument("--no-images", action="store_true")
            c.add_argument("--no-wait", action="store_true")
            c.add_argument("-o", "--out", default=".", metavar="DIR")
        add_common(c)
        add_idem(c)
        c.set_defaults(run=cmd_version)
    vp.set_defaults(run=cmd_version, verb="")

    # V101 F4 — augmentation preview
    ag = subs.add_parser("augment", help="augmentation: preview (example pictures of a preset, saved as PNG)")
    av = ag.add_subparsers(dest="verb")
    c = av.add_parser("preview", help="up to six pictures with a preset applied and their boxes moved with them")
    add_project(c)
    c.add_argument("--images", required=True, metavar="IDS", help="one to six picture ids, e.g. 501,502")
    c.add_argument("--augment", default="standard", choices=["none", "light", "standard", "strong", "custom"])
    c.add_argument("--augment-custom", default="", metavar="JSON")
    c.add_argument("--allow-flips", action="store_true")
    c.add_argument("--allow-anatomical-flips", dest="allow_anatomical_flips", action="store_true",
                   help="medical projects: explicit anatomical consent for horizontal/vertical flips")
    c.add_argument("--seed", type=int, default=0)
    c.add_argument("-o", "--out", default=".", metavar="DIR", help="folder for the PNG files")
    add_common(c)
    c.set_defaults(run=cmd_augment)

    # V101 F6 — active learning
    ac = subs.add_parser("active", help="active learning: next (label these next) | mistakes | show  (SPENDS CREDITS)")
    acv = ac.add_subparsers(dest="verb")
    for verb, text in (("next", "rank the unlabeled pictures the model is least sure about"),
                       ("mistakes", "list where your labels and a confident model disagree (valid + test by default)")):
        c = acv.add_parser(verb, help=text)
        add_project(c)
        c.add_argument("-m", "--model", required=True, metavar="MODEL", help="a trained model (name, id or latest)")
        c.add_argument("--limit", type=int, default=50, help="how many to list (1-500, default 50)")
        if verb == "mistakes":
            c.add_argument("--splits", default="", help="comma list of train, val, test (default val,test)")
        else:
            c.set_defaults(splits="")
        c.add_argument("--wait", action="store_true", help="wait for the prediction and print the list")
        c.add_argument("-y", "--yes", action="store_true")
        add_common(c)
        add_idem(c)
        c.set_defaults(run=cmd_active)
    c = acv.add_parser("show", help="one check: its state and, when done, the ranked list")
    add_project(c)
    c.add_argument("run_id", type=int, metavar="RUN", help="the check id")
    c.add_argument("--wait", action="store_true")
    add_common(c)
    add_idem(c)
    c.set_defaults(run=cmd_active)
    c = acv.add_parser("dismiss", help="keep my label: hide one suggestion of a check (labels are not touched)")
    add_project(c)
    c.add_argument("run_id", type=int, metavar="RUN", help="the check id")
    c.add_argument("--image", type=int, required=True, help="the picture id of the suggestion")
    c.add_argument("--kind", required=True, help="the suggestion's kind as `active show` prints it")
    c.add_argument("--label", type=int, default=None, help="the label id, when the suggestion names one")
    add_common(c)
    add_idem(c)
    c.set_defaults(run=cmd_active)

    ob = subs.add_parser("onboarding", help="project- & task-scoped getting-started checklist: show [--project P] [--task T] [--hide | --show]")
    obv = ob.add_subparsers(dest="verb")
    c = obv.add_parser("show", help="each step done or not, scoped to a project and task")
    c.add_argument("-p", "--project", default=None, help="project name or id to scope progress to")
    c.add_argument("--task", choices=["detect", "segment", "classify", "segmentation-medical"], default=None,
                   help="task to check readiness for (inferred from the project when omitted)")
    c.add_argument("--hide", action="store_true", help="hide the checklist in the app (write key)")
    c.add_argument("--show", action="store_true", help="show it in the app again (write key)")
    add_common(c)
    c.set_defaults(run=cmd_onboarding)
    ob.add_argument("-p", "--project", default=None, help="project name or id to scope progress to")
    ob.add_argument("--task", choices=["detect", "segment", "classify", "segmentation-medical"], default=None,
                    help="task to check readiness for (inferred from the project when omitted)")
    add_common(ob)
    ob.set_defaults(run=cmd_onboarding, verb="show", hide=False, show=False)
    sp = subs.add_parser("sample", help="sample projects: create [--kind shapes|classes|slices] (synthetic, labeled, "
                                        "split, ready to train; no credits)")
    spv = sp.add_subparsers(dest="verb")
    c = spv.add_parser("create", help="draw a sample project from a fixed seed (no photos, nothing downloaded) — a "
                                      "background job with steps; --wait follows it")
    c.add_argument("--kind", choices=("shapes", "classes", "slices"), default="",
                   help="which sample: shapes = boxes and outlines, classes = one label per picture, "
                        "slices = medical volumes (research use only). Default: shapes")
    c.add_argument("--medical", action="store_true", help="the older spelling of --kind slices")
    c.add_argument("--wait", action="store_true", help="follow the job and print every step until the project exists")
    add_common(c)
    add_idem(c)
    c.set_defaults(run=cmd_sample)
    c = subs.add_parser("catalog", help="public datasets you can try (license, source, which importer)")
    add_common(c)
    c.set_defaults(run=cmd_catalog)

    nt = subs.add_parser("notifications", help="the bell: list | read | prefs (which events are e-mailed)")
    ntv = nt.add_subparsers(dest="verb")
    c = ntv.add_parser("list", help="newest first; * = unread")
    c.add_argument("--unread", action="store_true", help="only the unread ones")
    c.add_argument("--limit", type=int, default=50, help="how many (1-200, default 50)")
    add_common(c)
    c.set_defaults(run=cmd_notifications)
    c = ntv.add_parser("read", help="mark notifications read (ids, or --all)")
    c.add_argument("ids", nargs="*", type=int, help="notification ids from `notifications list`")
    c.add_argument("--all", action="store_true", help="mark every notification read")
    add_common(c)
    c.set_defaults(run=cmd_notifications)
    c = ntv.add_parser("prefs", help="show the per-event e-mail switches, or change them (write key)")
    c.add_argument("--on", action="append", metavar="EVENT", help="e-mail this event (repeatable)")
    c.add_argument("--off", action="append", metavar="EVENT", help="stop e-mailing this event (repeatable)")
    add_common(c)
    c.set_defaults(run=cmd_notifications)
    add_common(nt)
    nt.set_defaults(run=cmd_notifications, verb="list", unread=False, limit=50)

    # V101 F12 — several people in one project
    mb = subs.add_parser("members", help="people in a project: list | invite | role | remove | leave | transfer | "
                                         "sharing | audit")
    mbv = mb.add_subparsers(dest="verb")
    c = mbv.add_parser("list", help="who is in the project, in which role; open invitations (owner / admin)")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("invite", help="invite an address as admin / editor / viewer (owner / admin)")
    c.add_argument("email", help="the address to invite")
    c.add_argument("--role", default="", choices=("", "admin", "editor", "viewer"),
                   help="default editor (viewer in a medical project); admin: the owner only, with --confirm-admin")
    c.add_argument("--confirm-admin", dest="confirm_admin", action="store_true",
                   help="you read `roles`: an admin deletes pictures, starts runs, manages editors and viewers")
    c.add_argument("--spend", action="store_true", help="owner only: they may start paid runs billed to you")
    c.add_argument("--monthly-cap", dest="monthly_cap", type=int, default=None, metavar="N",
                   help="owner only, with --spend: at most N credits a calendar month (default: no limit)")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("role", help="change a member's role (never the owner; not your own; admin: the owner only; needs `trainox login`, not an API key — V120)")
    c.add_argument("user_id", type=int, metavar="USER_ID", help="from `members list`")
    c.add_argument("--role", required=True, choices=("admin", "editor", "viewer"))
    c.add_argument("--confirm-admin", dest="confirm_admin", action="store_true",
                   help="making someone admin: you read `roles` first")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("spending", help="owner only: may this member start paid runs billed to you, and a monthly limit (needs `trainox login`, not an API key — V120)")
    c.add_argument("user_id", type=int, metavar="USER_ID", help="from `members list`")
    c.add_argument("--on", dest="on", action="store_const", const=True, default=None, help="allow spending")
    c.add_argument("--off", dest="on", action="store_const", const=False, help="stop spending")
    c.add_argument("--monthly-cap", dest="monthly_cap", type=int, default=None, metavar="N",
                   help="credits per calendar month (0 = no limit)")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("remove", help="remove a member (effective on their next request)")
    c.add_argument("user_id", type=int, metavar="USER_ID", help="from `members list`")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("leave", help="leave a project you are a member of")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("transfer", help="offer ownership to an admin (it moves when they accept; needs `trainox login`, not an API key — V120)")
    c.add_argument("--to", type=int, required=True, metavar="USER_ID", help="an admin's user id")
    c.add_argument("-y", "--yes", action="store_true", help="confirm the hand-over")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("sharing", help="show or set: viewers may export (spending is per person: members spending)")
    c.add_argument("--viewer-can-export", dest="viewer_can_export", choices=["on", "off"],
                   default=None, metavar="on|off")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    c = mbv.add_parser("audit", help="the project's activity log (same as `audit list`)")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_members)
    add_common(mb)
    mb.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    mb.set_defaults(run=cmd_members, verb="list")

    au = subs.add_parser("audit", help="a project's activity log: list | trace (owner / admin: everyone's)")
    auv = au.add_subparsers(dest="verb")
    c = auv.add_parser("list", help="who did what, newest first")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    c.add_argument("--actor", type=int, default=None, metavar="USER_ID", help="one person (ids: members list)")
    c.add_argument("--group", default=None, choices=("member", "data", "jobs", "models", "settings", "refused"))
    c.add_argument("--from", dest="since", default=None, metavar="YYYY-MM-DD")
    c.add_argument("--to", dest="until", default=None, metavar="YYYY-MM-DD")
    c.add_argument("--before", type=int, default=None, metavar="EVENT_ID", help="older page")
    c.add_argument("--limit", type=int, default=None, help="rows per page (≤ 200)")
    add_common(c)
    c.set_defaults(run=cmd_audit)
    c = auv.add_parser("trace", help="the chain of grants behind one event (owner / admin)")
    c.add_argument("event_id", type=int, metavar="EVENT_ID", help="from `audit list`")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_audit)
    add_common(au)
    au.add_argument("-p", "--project", default="", help=argparse.SUPPRESS)
    au.set_defaults(run=cmd_audit, verb="list", actor=None, group=None, since=None, until=None, before=None, limit=None)

    # V101.2 H1 — the allowance a member can see; spending requests
    al = subs.add_parser("allowance", help="what the project owner allows you: show -p NAME")
    alv = al.add_subparsers(dest="verb")
    c = alv.add_parser("show", help="your spending switch, monthly limit, used and remaining this month (from the ledger)")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_allowance)
    add_common(al)
    al.set_defaults(run=cmd_allowance, verb="show")
    spd = subs.add_parser("spending", help="spending requests: request [--cap N] | requests | approve ID [--cap N] | decline ID | withdraw ID")
    spv = spd.add_subparsers(dest="verb")
    c = spv.add_parser("request", help="ask the owner for spending access, or (--cap N) a higher monthly limit")
    c.add_argument("--cap", type=int, default=None, metavar="N", help="ask for this many credits per month")
    c.add_argument("--message", default="", help="a sentence for the owner")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_spending)
    c = spv.add_parser("requests", help="list the requests (the owner / admins: all; a member: own)")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_spending)
    for verb, h in (("approve", "owner only: switch spending on for the asker (--cap N: the monthly limit, 0 = none; needs `trainox login`, not an API key — V120)"),
                    ("decline", "owner only: decline with --note"), ("withdraw", "take back your own open request")):
        c = spv.add_parser(verb, help=h)
        c.add_argument("request_id", type=int, metavar="REQUEST_ID", help="from `spending requests`")
        if verb == "approve":
            c.add_argument("--cap", type=int, default=None, metavar="N", help="credits per month (default: the asked-for one; 0 = none)")
        if verb in ("approve", "decline"):
            c.add_argument("--note", default="", help="a sentence the member reads")
        c.add_argument("-p", "--project", required=True, help="project name or id")
        add_common(c)
        c.set_defaults(run=cmd_spending)
    ro = subs.add_parser("roles", help="what owner / admin / editor / viewer may do, in plain words")
    add_common(ro)
    ro.set_defaults(run=cmd_roles)

    iv = subs.add_parser("invites", help="invitations to you: list | show | accept | decline; revoke one you sent")
    ivv = iv.add_subparsers(dest="verb")
    c = ivv.add_parser("list", help="open invitations sent to your address")
    add_common(c)
    c.set_defaults(run=cmd_invites)
    c = ivv.add_parser("show", help="what accepting means (project, role, medical terms)")
    c.add_argument("token", metavar="INVITE", help="an invite id from `invites list`, or the link / token")
    add_common(c)
    c.set_defaults(run=cmd_invites)
    c = ivv.add_parser("decline", help="say no to an invitation (its link stops working)")
    c.add_argument("token", metavar="INVITE", help="an invite id from `invites list`, or the link / token")
    add_common(c)
    c.set_defaults(run=cmd_invites)
    c = ivv.add_parser("accept", help="accept it while signed in as the invited address")
    c.add_argument("token", metavar="INVITE", help="an invite id from `invites list`, or the link / token")
    c.add_argument("--accept-terms", dest="accept_terms", action="store_true",
                   help="a medical project: accept its research-use-only terms for yourself")
    add_common(c)
    c.set_defaults(run=cmd_invites)
    c = ivv.add_parser("revoke", help="revoke an invitation you sent (owner / admin)")
    c.add_argument("invite_id", type=int, metavar="INVITE_ID", help="from `members list`")
    c.add_argument("-p", "--project", required=True, help="project name or id")
    add_common(c)
    c.set_defaults(run=cmd_invites)
    add_common(iv)
    iv.set_defaults(run=cmd_invites, verb="list")

    acc = subs.add_parser("account", help="your profile: show | update | avatar | export (download my data)")
    accv = acc.add_subparsers(dest="verb")
    c = accv.add_parser("show", help="the profile: name, company, role, use case, timezone, picture")
    add_common(c)
    c.set_defaults(run=cmd_account)
    c = accv.add_parser("update", help="change name / company / role / use case / timezone (too long is refused)")
    c.add_argument("--name", default=None, help="display name (2-80 characters)")
    c.add_argument("--company", default=None)
    c.add_argument("--role", default=None)
    c.add_argument("--use-case", dest="use_case", default=None)
    c.add_argument("--timezone", default=None, help="an IANA name such as Europe/Berlin; empty = server default")
    add_common(c)
    c.set_defaults(run=cmd_account)
    c = accv.add_parser("avatar", help="upload a profile picture (still PNG / JPEG / WebP) or --remove it")
    c.add_argument("file", nargs="?", default="", help="the picture file")
    c.add_argument("--remove", action="store_true", help="remove the uploaded picture")
    add_common(c)
    c.set_defaults(run=cmd_account)
    c = accv.add_parser("export", help="download my data: one JSON of metadata (no pictures, keys or wallet addresses)")
    c.add_argument("-o", "--out", default="", help="save the JSON here when it is ready")
    c.add_argument("--no-wait", action="store_true", help="start it and return at once")
    add_common(c)
    c.set_defaults(run=cmd_account)
    add_common(acc)
    acc.set_defaults(run=cmd_account, verb="show")

    _register_v102_verbs(p)   # V102 P3 — every key-reachable route has a verb (R-PARITY)
    _apply_command_meta(p)    # after the V102 verbs, so their scope: / example: lines exist too
    return p


def _server_cli_version(base_url: str) -> str:
    """The CLI version the server ships (from the public health probe), "" when unreachable or unknown."""
    try:
        return str(Trainox(api_key="tx_live_none", base_url=base_url).health(timeout=3).get("cli_version") or "")
    except Exception:  # noqa: BLE001 — a version line must never fail a command
        return ""


def _clock_skew_seconds(server_iso) -> Optional[float]:
    """This machine's clock minus the server's, from the probe's ISO time; None when it cannot be read."""
    if not server_iso:
        return None
    try:
        t = datetime.fromisoformat(str(server_iso).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return time.time() - t.timestamp()
    except (TypeError, ValueError):
        return None


def cmd_wait(args) -> int:
    """V102 P3.3 — `wait JOB`: follow any job to the end, one line per step; exit 0 / 3 failed / 4 cancelled."""
    return watch(client(args), int(args.job), "Job")


def cmd_doctor(args) -> int:
    """V102 P3.3 — `doctor`: is everything in place to work from here (python, config, server, version, clock, key)."""
    import platform

    import trainox as _lib

    checks = []
    rc = OK

    def add(name, ok, detail, fix=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail, "fix": fix})

    def fail(code):
        nonlocal rc
        if rc == OK:
            rc = code

    base = get_base_url(args)
    add("python", sys.version_info >= (3, 9), f"{platform.python_version()} ({sys.executable})",
        "" if sys.version_info >= (3, 9) else "Trainox needs Python 3.9 or newer.")
    if sys.version_info < (3, 9):
        fail(FAILED)
    add("config", True, f"{CONFIG_FILE} ({'present' if os.path.exists(CONFIG_FILE) else 'absent'}) · server {base}")
    key = (
        (getattr(args, "key", "") or "").strip()
        or os.environ.get("TRAINOX_API_KEY", "").strip()
        or str(read_config().get("api_key", "") or "").strip()
    )
    auth_state = "ok" if key else "no_key"
    tx = Trainox(api_key=key or "tx_live_none", base_url=base)
    h = None
    try:
        h = tx.health()
        if not h.get("ok") or int(h.get("status") or 0) != 200:
            first = note_unreachable()
            add("server", False, f"unhealthy (HTTP {h.get('status')}) {_since_text(first)} · {base}",
                "Check the server status and --base-url; retry in a minute.")
            fail(UNREACHABLE)
            h = None
        else:
            add("server", True, f"reachable ({h['latency_ms']} ms) · {base}")
    except TrainoxError:
        first = note_unreachable()
        add("server", False, f"unreachable {_since_text(first)} · {base}",
            "Check the connection and --base-url; retry in a minute. Jobs already running are not cancelled.")
        fail(UNREACHABLE)
    if h is not None:
        note_reachable()
        srv = str(h.get("cli_version") or "")
        if srv and srv != _lib.__version__:
            add("version", False, f"this CLI is {_lib.__version__}, the server ships {srv}",
                f"Download the current pair (trainox.py + trainox_cli.py) from {base.replace('/api/v1', '')}/guide/cli/")
            fail(FAILED)
        else:
            add("version", True, f"library {_lib.__version__}" + (f" = server {srv}" if srv else " (the server did not say)"))
        skew = _clock_skew_seconds(h.get("time"))
        if skew is None:
            add("clock", True, "not checked (the server sent no time)")
        elif abs(skew) > 300:
            add("clock", False, f"this machine is {abs(skew):.0f} s {'ahead of' if skew > 0 else 'behind'} the server",
                "Set the clock (NTP): signed links and tokens depend on it.")
            fail(FAILED)
        else:
            add("clock", True, f"within {abs(skew):.0f} s of the server")
        if key:
            try:
                me = tx.whoami()
                add("key", True, f"{me.key_name} ({me.key_masked}) · scope {me.scope} · {me.credits_available} credits available")
            except TrainoxError as exc:
                auth_state = str(exc.code or "bad_key")
                add("key", False, exc.message, exc.hint or "python trainox_cli.py login")
                fail(exit_for(exc))
        else:
            add("key", False, "No Trainox API key is configured.",
                "Set TRAINOX_API_KEY or run: python trainox_cli.py login")
            fail(FAILED)
    elif not key:
        add("key", False, "No Trainox API key is configured.",
            "Set TRAINOX_API_KEY or run: python trainox_cli.py login")
        fail(FAILED)
    code_s = ""
    msg_s = ""
    hint_s = ""
    next_act = ""
    if rc == UNREACHABLE:
        code_s = "unreachable"
        msg_s = f"Could not reach the Trainox server at {base}."
        hint_s = "Verify network connectivity and --base-url / TRAINOX_BASE_URL, then retry."
        next_act = "Verify network connectivity and TRAINOX_BASE_URL, then retry `trainox doctor`."
    elif auth_state == "no_key":
        code_s = "no_key"
        msg_s = "No Trainox API key is configured."
        hint_s = "Set TRAINOX_API_KEY or run `trainox login`."
        next_act = "Set TRAINOX_API_KEY or run `trainox login`."
    elif rc != OK:
        first_bad = next((c for c in checks if not c["ok"]), {})
        code_s = auth_state if auth_state not in ("ok", "") else "doctor_check_failed"
        msg_s = str(first_bad.get("detail") or "One or more doctor checks failed.")
        hint_s = str(first_bad.get("fix") or "Review the failed check above and follow its fix hint.")
        next_act = hint_s
    payload = {"ok": rc == OK, "exit": rc, "auth": auth_state, "next_action": next_act, "checks": checks}
    if rc != OK:
        payload.update({"code": code_s, "message": msg_s, "hint": hint_s})
    if emit_json(args, payload):
        return rc
    for c in checks:
        row(c["check"], ("ok    " if c["ok"] else "FAIL  ") + c["detail"])
        if not c["ok"] and c["fix"]:
            say(f"      -> {c['fix']}")
    say()
    say("Everything is in place." if rc == OK else f"Something needs attention (exit {rc}).")
    return rc


def main(argv=None) -> int:
    global DEBUG, JSON_MODE
    _make_console_safe()
    parser = build_parser()
    args = parser.parse_args(argv)
    DEBUG = bool(getattr(args, "debug", False))
    JSON_MODE = bool(getattr(args, "json", False))

    if getattr(args, "version", False):
        import trainox
        say(f"trainox library {trainox.__version__}")
        # V102 P3.3 — version skew: the server says which CLI it ships (3 s, silent when it cannot be reached)
        base = get_base_url(args)
        srv = _server_cli_version(base)
        if srv and srv != trainox.__version__:
            say(f"server:          ships {srv} — download the current pair from {base.replace('/api/v1', '')}/guide/cli/")
        elif srv:
            say(f"server:          ships {srv} (same)")
        return OK
    if not getattr(args, "run", None):
        parser.print_help()
        return BAD_USAGE

    # `download` needs one of the two ways of naming a model. argparse cannot
    # express "either of these", so it is checked here rather than letting the
    # command fail later with a confusing message about an empty name.
    if args.run is cmd_download and not args.project and not args.model_id:
        # -m names a model WITHIN a project, so it cannot stand on its own.
        # Saying so beats the generic message: the fix is to add -p, not to
        # go looking for an id.
        if args.model:
            warn("-m names a model inside a project, so it needs -p too: "
                 f"download -p NAME -m {args.model!r}. "
                 "To download by id alone, use --model-id ID.")
        else:
            warn("Say which model: --project NAME for the newest one, "
                 "-p NAME -m NAME for a particular one, "
                 "or --model-id ID for a specific one.")
        return BAD_USAGE

    try:
        rc = args.run(args)
        if rc != UNREACHABLE:
            note_reachable()  # V100 T8 — a command that ran means the server answered
        return rc
    except TrainoxError as exc:
        return show_error(exc, getattr(args, "project", ""))
    except KeyboardInterrupt:
        say("\nStopped.")
        return FAILED
    except SystemExit:
        raise
    except BrokenPipeError:
        # `trainox_cli.py models -p x | head -3` closes the pipe as soon as it
        # has three lines. That is normal, and reporting it as "a bug in this
        # tool" would be a lie about the most ordinary thing at a terminal.
        try:
            sys.stdout.close()
        except Exception:  # noqa: BLE001
            pass
        return OK
    except Exception as exc:  # noqa: BLE001 — see show_crash
        return show_crash(exc)


if __name__ == "__main__":
    sys.exit(main())
