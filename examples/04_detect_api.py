#!/usr/bin/env python3
"""The public detect API: one picture in, boxes out, at a flat price per image.

    export TRAINOX_API_KEY=tx_live_...          # scope: run (API keys only)
    python examples/04_detect_api.py 42 ./photo.jpg
    python examples/04_detect_api.py 42 https://example.com/photo.jpg --model 31 --conf 0.4 --annotated

`42` is the id of a project that has a trained model (the project's active model is used unless --model is given).
Under the hood: POST /api/v1/detect/ -> 202 + job id, then GET /api/v1/jobs/<id>/results/ until 200.
Every call sends an Idempotency-Key, so a retried request never bills twice. Rate limit: 10 requests a minute per
key (the 11th answers 429 with Retry-After).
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
    ap.add_argument("project_id", type=int)
    ap.add_argument("picture", help="a local image path or a public https:// link")
    ap.add_argument("--model", type=int, default=0, help="trained model id (default: the project's active model)")
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--annotated", action="store_true", help="also produce the picture with boxes drawn")
    args = ap.parse_args()

    tx = Trainox(api_key=require_key(), base_url=BASE_URL)

    info = tx.detect_info()
    print(f"[1/3] detect pricing and limits: {info}")

    is_url = args.picture.startswith(("http://", "https://"))
    job = tx.detect(args.project_id, "" if is_url else args.picture, image_url=args.picture if is_url else "",
                    artifact_id=args.model, conf=args.conf, annotated=args.annotated)
    print(f"[2/3] job #{job.id} {job.status}")
    job = tx.wait_for(job.id, poll_seconds=3,
                      on_progress=lambda j: print(f"      {j.progress:>3}%  {j.message or j.status}", flush=True))
    if not job.ok:
        print(f"      job #{job.id} {job.status}: {job.error or job.message}")
        return 3

    print("[3/3] detections")
    found = tx.detections(job.id)
    for det in found.get("detections") or []:
        box = det.get("box") or {}
        print(f"      {det['class']:<20} {det['confidence']:.2f}  "
              f"x={box.get('x')} y={box.get('y')} w={box.get('w')} h={box.get('h')}")
    results = tx.predict_results(job.id)
    print(f"      {results.detections} detection(s) {results.per_class}")
    for out in results.outputs:
        print(f"      output {out.kind}: {out.filename} ({out.size_bytes} bytes) "
              f"{'link ready' if out.url else 'no link'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TrainoxError as exc:
        print(f"error [{exc.code or exc.status}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        sys.exit(1)
