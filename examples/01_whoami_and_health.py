#!/usr/bin/env python3
"""Is the server up, is my key alive, and what may it do?  (Costs nothing.)

    export TRAINOX_API_KEY=tx_live_...
    python examples/01_whoami_and_health.py

Run this first whenever a script starts getting 401/403 answers: it checks the
server, the key, the key's scope (read / write / run), its credit ceiling and
the account balance. Any key scope is enough.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from trainox import Trainox, TrainoxError, __version__  # noqa: E402

BASE_URL = os.environ.get("TRAINOX_BASE_URL", "https://trainox.ai/api/v1")


def require_key() -> str:
    key = os.environ.get("TRAINOX_API_KEY", "").strip()
    if not key:
        sys.exit("TRAINOX_API_KEY is not set. Create a key at https://app.trainox.ai "
                 "(Settings -> API keys), then: export TRAINOX_API_KEY=tx_live_...")
    return key


def main() -> int:
    tx = Trainox(api_key=require_key(), base_url=BASE_URL)

    print(f"[1/3] server health  {BASE_URL}")
    health = tx.health()
    print(f"      ok={health['ok']}  latency={health['latency_ms']} ms  "
          f"server CLI={health.get('cli_version') or '?'}  this SDK={__version__}")
    if health.get("cli_version") and health["cli_version"] != __version__:
        print("      note: the server ships a newer SDK — pip install -U git+https://github.com/trainox-ai/trainox.git")

    print("[2/3] who am I")
    me = tx.whoami()
    print(f"      account  {me.email or me.username}")
    print(f"      key      {me.key_name} ({me.key_masked})  scope={me.scope}"
          + (f"  expires={me.expires_at}" if me.expires_at else ""))
    for name, allowed, what in (("read", me.can_read, "look at projects, images, labels, jobs, prices"),
                                ("write", me.can_write, "create and change data, upload images"),
                                ("run", me.can_run, "start training / auto-label / predict (spends credits)")):
        print(f"      [{'x' if allowed else ' '}] {name:<5} {what}")
    if me.key_limit:
        print(f"      credit ceiling: {me.key_spent} / {me.key_limit} spent by this key")
    else:
        print("      credit ceiling: none (this key may spend the whole balance)")

    print("[3/3] balance")
    print(f"      credits  {me.credits_available} available, {me.credits_held} held by running jobs")
    print(f"      images   {me.images_used} / {me.image_limit or 'unlimited'}   storage {me.storage_gb:.2f} GB")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TrainoxError as exc:
        print(f"error [{exc.code or exc.status}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        sys.exit(1)
