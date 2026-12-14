#!/usr/bin/env python3
"""Import a DICOM study or a NIfTI volume into a medical project — RESEARCH USE ONLY (RUO).

    export TRAINOX_API_KEY=tx_live_...          # scope: write
    python examples/05_medical_dicom_nifti.py "CT study" ./dicom_folder_or.zip --kind dicom
    python examples/05_medical_dicom_nifti.py "CT study" ./volume.nii.gz --kind nifti --axis axial --yes

RESEARCH USE ONLY. Trainox is not a medical device and makes no clinical claim; do not use it for diagnosis or
treatment decisions. Upload only data you are allowed to use for research.

What the server does with your files:
  * DICOM headers are de-identified automatically by WHITELIST — only the tags needed to show and order the
    pictures are kept; everything else (names, ids, dates, institutions, private tags) is dropped. The original
    file is deleted after conversion and the pictures are stored as lossless PNG.
  * NIfTI: only shape, voxel size, datatype, orientation and the window leave the header.
  * Converted pictures are HELD until you release them, so you can read the de-identification report first.

You still have to confirm that the files are de-identified and yours to use (`confirm_deidentified=True`, and the
project's terms once). Without --yes the script stops after the free estimate.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from trainox import Trainox, TrainoxError  # noqa: E402

BASE_URL = os.environ.get("TRAINOX_BASE_URL", "https://trainox.ai/api/v1")


def require_key() -> str:
    key = os.environ.get("TRAINOX_API_KEY", "").strip()
    if not key:
        sys.exit("TRAINOX_API_KEY is not set. Create a key at https://app.trainox.ai "
                 "(Settings -> API keys), then: export TRAINOX_API_KEY=tx_live_...")
    return key


def zip_folder(folder: str) -> str:
    """Zip a DICOM folder into a temporary archive (the import takes one file)."""
    handle, path = tempfile.mkstemp(suffix=".zip", prefix="trainox-dicom-")
    os.close(handle)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for base, _dirs, files in os.walk(folder):
            for name in files:
                full = os.path.join(base, name)
                archive.write(full, os.path.relpath(full, folder))
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", help="project name (created as a radiology project when it does not exist)")
    ap.add_argument("source", help="DICOM folder / .zip, or a .nii / .nii.gz file")
    ap.add_argument("--kind", choices=["dicom", "nifti"], default="dicom")
    ap.add_argument("--axis", default="", help="nifti only: axial (default) | coronal | sagittal")
    ap.add_argument("--yes", action="store_true",
                    help="I confirm the files are de-identified and mine to use; start the import")
    args = ap.parse_args()

    tx = Trainox(api_key=require_key(), base_url=BASE_URL)
    print("RESEARCH USE ONLY — not for diagnosis or treatment.")

    project = tx.find_project(args.project) or tx.create_project(args.project)
    pid = project["id"]
    if (project.get("modality") or "general") == "general":
        project = tx.set_modality(pid, "radiology")
    print(f"[1/6] project #{pid} '{args.project}' modality={project.get('modality')}")

    config = tx.medical_config()
    if not (config.get("imports") or {}).get(args.kind, {}).get("available"):
        print(f"      the {args.kind} import is not available on this server")
        return 1

    source, temporary = os.path.expanduser(args.source), None
    if os.path.isdir(source):
        source = temporary = zip_folder(source)
    try:
        size = os.path.getsize(source)
        est = tx.medical_estimate(pid, kind=args.kind, size_bytes=size)
        credits = est.get("credits") or {}
        print(f"[2/6] estimate: ~{est.get('images_to_create')} pictures, {credits.get('hold')} credits held "
              f"(available {credits.get('available')})")
        for cap in est.get("caps_hit") or []:
            print(f"      cap {cap.get('cap')}: {cap.get('effect')}")

        consent = config.get("consent") or {}
        print(f"[3/6] terms {consent.get('text_version')}: {consent.get('statement')}")
        if not args.yes:
            print("      dry run: pass --yes to confirm the statement above and start the import")
            return 0
        if not tx.medical_terms(pid).get("confirmed"):
            tx.medical_terms_accept(pid)

        print(f"[4/6] uploading {args.kind} ({size / 1e6:.1f} MB); headers are de-identified on the server")
        imp = tx.medical_import(pid, source, kind=args.kind, axis=args.axis, confirm_deidentified=True)
        imp = tx.wait_for_medical_import(
            pid, imp.id,
            on_progress=lambda m: print(f"      {m.status:<9} {m.percent:>3}%  {m.progress.get('stage', '')}", flush=True))
        print(f"      import #{imp.id} {imp.status}: {imp.staged_count} picture(s) waiting, "
              f"{imp.flagged_count} flagged for burned-in text")
        if not imp.has_pictures:
            print(f"      {imp.error_code}: {imp.error_message}")
            return imp.exit_code

        report = tx.medical_import_report(pid, imp.id)
        print(f"[5/6] de-identification report: profile {report.get('profile')} v{report.get('version')} · "
              f"seen {report.get('seen')} / converted {report.get('converted')} / rejected {report.get('rejected')}")
        dropped = report.get("dropped_tags_by_group") or {}
        print("      dropped header tags: " + (", ".join(f"{group} {count}" for group, count in dropped.items()) or "none"))

        release = tx.release_medical_import(pid, imp.id).get("release") or {}
        if release.get("already_released"):
            print(f"[6/6] import #{imp.id} was already released")
        else:
            print(f"[6/6] released {release.get('released', 0)} picture(s) into the dataset; "
                  f"{release.get('held_back_flagged', 0)} flagged picture(s) held back")
        for series in imp.series[:8]:
            print(f"      series #{series['id']} {series.get('modality') or series.get('kind')} "
                  f"x{series.get('frame_count') or series.get('source_count')}")
        return imp.exit_code
    finally:
        if temporary and os.path.exists(temporary):
            os.remove(temporary)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TrainoxError as exc:
        print(f"error [{exc.code or exc.status}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        sys.exit(1)
