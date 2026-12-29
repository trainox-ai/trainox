#!/usr/bin/env python3
"""Upload a folder of images (and optional YOLO labels), quote a training run, train, download the weights.

    export TRAINOX_API_KEY=tx_live_...          # scope: run (it uploads AND spends credits)
    python examples/02_upload_and_train.py ./images "Helmet detector"
    python examples/02_upload_and_train.py ./images "Helmet detector" --labels ./labels --epochs 50 --yes

Without --yes the script stops after the free price quote. Uploading is resumable: a small ledger
(.trainox-upload.json) beside your images remembers what was already sent, so running it again skips those
files. Training needs labelled images; label them in the web app, import YOLO labels with --labels, or let a
model pre-label them (see 03_active_learning_auto_label.py).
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
    ap.add_argument("folder", help="a folder of .jpg / .png images")
    ap.add_argument("project", help="project name (created when it does not exist)")
    ap.add_argument("--labels", default="", help="YOLO .txt folder, data.yaml or a CSV to import after the upload")
    ap.add_argument("--epochs", type=int, default=50)
    ap.add_argument("--variant", default="fast",
                    choices=["fast", "balanced", "accurate", "n", "s", "m", "l", "x"],
                    help="permissive D-FINE tier (fast = D-FINE-Nano, balanced = D-FINE-Small, accurate = D-FINE-Large)")
    ap.add_argument("--max-credits", type=int, default=0, help="refuse to start above this price (0 = no limit)")
    ap.add_argument("--out", default=".", help="folder (preserves server .safetensors filename) or explicit file path")
    ap.add_argument("--yes", action="store_true", help="actually start training (spends credits)")
    args = ap.parse_args()

    tx = Trainox(api_key=require_key(), base_url=BASE_URL)

    print(f"[1/5] uploading {args.folder} -> project '{args.project}' (dataset 'train')")
    up = tx.upload_folder(args.folder, args.project, dataset="train",
                          on_progress=lambda done, total: print(f"      {done}/{total} sent", flush=True))
    print(f"      uploaded={up.uploaded} skipped={up.skipped} too_big={up.too_big} failed={up.failed} "
          f"-> {up.total_in_project} images in project #{up.project_id}")
    if up.stopped_early:
        print(f"      stopped early: {up.stopped_early}")

    if args.labels:
        print(f"[2/5] importing labels from {args.labels}")
        imp = tx.import_labels(args.labels, up.project_id, images_folder=args.folder)
        print(f"      added={imp.added} (boxes={imp.boxes}, polygons={imp.polygons}) duplicates={imp.duplicates} "
              f"no_such_image={imp.no_such_image} classes_created={imp.classes_created}")
    else:
        print("[2/5] no --labels given; using the labels already in the project")

    print(f"[3/5] price quote: {args.epochs} epochs, permissive D-FINE tier '{args.variant}' (free)")
    est = tx.estimate(up.project_id, epochs=args.epochs, variant=args.variant, task="detect")
    print(f"      ready={est.ready}  credits={est.credits}  ~{est.gpu_minutes:.0f} GPU min  "
          f"labelled={est.images_labeled}/{est.images_total}  classes={est.classes}  "
          f"available={est.credits_available}")
    if not est.ready:
        print("      not ready: " + "; ".join(est.reasons))
        return 2
    if not est.can_afford:
        print("      not enough credits — top up at https://app.trainox.ai")
        return 5
    if not args.yes:
        print("      dry run: pass --yes to start training")
        return 0

    print("[4/5] training (this spends credits)")
    job = tx.train_and_wait(up.project_id, epochs=args.epochs, variant=args.variant, task="detect",
                            max_credits=args.max_credits,
                            on_progress=lambda j: print(f"      {j.progress:>3}%  {j.message or j.status}", flush=True))
    print(f"      job #{job.id} {job.status}")

    print(f"[5/5] downloading the weights to {args.out}")
    model = tx.latest_model(up.project_id)
    path = tx.download_model(model["id"], args.out)
    print(f"      saved {path}  (model #{model['id']} {model.get('display_name') or ''})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TrainoxError as exc:
        print(f"error [{exc.code or exc.status}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        sys.exit(1)
