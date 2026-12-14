#!/usr/bin/env python3
"""Active learning loop: pick what to label next, let your model pre-label, approve only the confident boxes.

    export TRAINOX_API_KEY=tx_live_...          # scope: run (the check and the auto-label spend credits)
    python examples/03_active_learning_auto_label.py "Helmet detector"
    python examples/03_active_learning_auto_label.py "Helmet detector" --find "a worker without a helmet" --yes

Steps
  1. resolve the project and its newest trained model
  2. (optional, free) natural-language search: images that look like --find
  3. "label next": the model ranks the images whose labels would teach it the most
  4. auto-label the unlabelled images with your own model -> SUGGESTIONS in a review queue
  5. approve, per image, only the suggestions at or above --approve-above; the rest wait for a human

Without --yes the script stops after the free estimates. Auto-label never writes labels directly: nothing becomes
a label until it is approved, and bulk approval is refused on the val/test splits on purpose.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from trainox import Trainox, TrainoxError  # noqa: E402

BASE_URL = os.environ.get("TRAINOX_BASE_URL", "https://trainox.ai/api/v1")


def require_key() -> str:
    key = os.environ.get("TRAINOX_API_KEY", "").strip()
    if not key:
        sys.exit("TRAINOX_API_KEY is not set. Create a key at https://app.trainox.ai "
                 "(Settings -> API keys), then: export TRAINOX_API_KEY=tx_live_...")
    return key


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", help="project name or id")
    ap.add_argument("--model", default="latest", help="trained model name or id (default: the newest)")
    ap.add_argument("--find", default="", help="describe images to find, e.g. 'a forklift at night'")
    ap.add_argument("--limit", type=int, default=50, help="how many images 'label next' should rank")
    ap.add_argument("--threshold", type=float, default=0.35, help="auto-label confidence threshold")
    ap.add_argument("--approve-above", type=float, default=0.85, help="approve suggestions at or above this")
    ap.add_argument("--yes", action="store_true", help="actually start the paid steps")
    args = ap.parse_args()

    tx = Trainox(api_key=require_key(), base_url=BASE_URL)

    project = tx.resolve_project(args.project)
    pid = project["id"]
    model = tx.latest_model(pid) if args.model == "latest" else tx.resolve_model(pid, args.model)
    print(f"[1/5] project #{pid} '{project['name']}', model #{model['id']} {model.get('display_name') or ''}")

    if args.find:
        print(f"[2/5] natural-language search: {args.find!r}")
        hits = tx.search_images(pid, text=args.find, limit=20)
        if hits.get("pending"):
            print(f"      first use of these words: job #{(hits.get('job') or {}).get('id')} is reading them; "
                  "run again in a few seconds for instant results")
        else:
            for h in (hits.get("results") or [])[:10]:
                print(f"      image {h['image_id']:<8} score {h['score']}")
    else:
        print("[2/5] no --find given; skipping search")

    print(f"[3/5] 'label next' estimate for {args.limit} images")
    est = tx.active_estimate(pid, model["id"], kind="next")
    cost = est.get("estimate") or {}
    print(f"      {est.get('pictures')} candidate images, about {cost.get('credits')} credits "
          f"({cost.get('hold_credits')} held; the unused part returns)")
    preview = tx.scope_preview(pid, kind="auto_label", scope="unlabeled",
                               pipeline=f"trained:artifact:{model['id']}")
    print(f"      auto-label would cover: {preview.get('summary') or preview}")
    if not args.yes:
        print("      dry run: pass --yes to run the check and the auto-label")
        return 0

    run = tx.active_start(pid, model["id"], kind="next", limit=args.limit)
    if run.get("deduplicated"):
        print("      the same check on the same data already exists — reusing it (nothing spent)")
    run = tx.active_wait(pid, run["id"])
    print(f"      check #{run.get('id')} {run.get('status')}")
    for i, item in enumerate((run.get("items") or [])[:10], 1):
        print(f"      {i:>2}. image {item['image_id']:<8} {item.get('reason', '')}")

    print(f"[4/5] auto-labelling unlabelled images with model #{model['id']} at threshold {args.threshold}")
    job = tx.auto_label(pid, threshold=args.threshold, scope="unlabeled",
                        pipeline=f"trained:artifact:{model['id']}")
    job = tx.wait_for(job.id, poll_seconds=10,
                      on_progress=lambda j: print(f"      {j.progress:>3}%  {j.message or j.status}", flush=True))
    if not job.ok:
        print(f"      job #{job.id} {job.status}: {job.error or job.message}")
        return 3
    queue = tx.review_queue(pid)
    print(f"      {queue.total} suggestions waiting; {len(queue.above(args.approve_above))} at or above "
          f"{args.approve_above}")

    print(f"[5/5] approving suggestions at or above {args.approve_above}")
    result = tx.approve_above(pid, args.approve_above)
    print(f"      approved={result.get('approved')} labels_created={result.get('labels_created')} "
          f"rejected_below_line={result.get('rejected')} skipped_heldout={result.get('skipped_heldout')} "
          f"left_for_a_human={result.get('untouched_images')}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TrainoxError as exc:
        print(f"error [{exc.code or exc.status}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        sys.exit(1)
