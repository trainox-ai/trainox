# Integrity changelog

Transparent methodology fixes, backward-compatibility labeling for pre-V131C records, and Research Use Only boundaries.

Research Use Only (RUO): Trainox is a research software platform, not a medical device, and must not be used for primary clinical diagnosis or treatment decisions. This public changelog records scientific and medical integrity fixes shipped in V131C so researchers, reviewers, and automated agents can inspect exactly what changed, which tasks are affected, and how older records are labeled (`TRAINOX_INTEGRITY_V2=on`).

## V131C — Scientific & Medical Integrity Sprint A (2026-12-26)

| Item | Fix | Tasks affected | Previous behavior | New behavior (V131C) |
|---|---|---|---|---|
| I-1 | Validation-locked thresholds | detect, segment, classification, segmentation-medical | Operating thresholds could previously be chosen on the test split. | F1-optimal per-class thresholds are fitted strictly on `val`, locked into `trainox.manifest.json` (`threshold_source=val_locked`), and applied unchanged to held-out `test` evaluation. |
| I-2 | Unified curves & stratified/full evaluation | detect, segment, classification | Evaluation truncated test sets alphabetically at 500 images (`sorted[:500]`), potentially dropping tail classes or later groups. | Unified unsmoothed `metrics_curves` across worker and backend; full test evaluation up to `TRAINOX_EVAL_MAX_IMAGES` (currently 2000), switching to deterministic seeded class- and series-stratified sampling above the cap with full `curves_meta` provenance. |
| I-3 | Complete frozen targets in `DatasetVersion` | All 4 tasks | `schema_version=1` versions froze box/polygon `Label` rows only, omitting image-level classification labels, confirmed-empty negatives, and medical series geometry. | New versions write `schema_version=2` freezing boxes, masks, `frozen_class_id`, `confirmed_empty` images (`confirmed_empty_count`), and series/slice geometry (`series_id`, `slice_order`, `series_meta`) into immutable rows and hashes. |
| I-4 | Real 2.5D neighbor slices at inference | segmentation-medical (2.5D 3ch & 5ch) | Inference previously duplicated the center slice instead of supplying ordered series neighbors. | Inference buffers slices per `series_id`, orders by `slice_order`, and builds real 3-channel `(z-1,z,z+1)` and 5-channel `(z-2..z+2)` stacks strictly within each series (edge-clamped inside the same series, zero cross-series bleed). Ungrouped uploads honestly record `neighbor_context=single_slice_fallback`. |
| I-5 | Real 4x4 `Series.affine` in predicted NIfTI masks | segmentation-medical (volumetric) | Predicted `volume_masks.zip` NIfTI files previously wrote hardcoded identity `np.eye(4)` affines. | Validated stored 4x4 `Series.affine` matrices and voxel zooms are propagated into `VolumeSink` (`affine_source=series_affine`); identity fallback (`identity_fallback`) is used and labeled only when no valid affine was stored at import. |
| I-6 | Medical anatomical flip policy | All medical projects (`modality != general` or `segmentation-medical`) | Custom augmentation presets on medical projects could silently apply horizontal/vertical flips that break anatomical laterality. | Flips stay OFF by default across all medical tasks — including the `Custom` preset — unless explicit anatomical consent (`allow_anatomical_flips=true`) is sent. Enforced on both backend and worker and recorded in `trainox.manifest.json` and reproducibility packs. |
| I-7a | Close silent medical validation fallback | Medical projects & `segmentation-medical` | If validation series disappeared or were rejected, fallback logic could split slices image-wise across train/val. | Silent slice-wise validation fallback is removed. Training refuses cleanly before spending credits with HTTP 409 `medical_val_series_missing`. |
| I-7b | 16-bit safe ingest (`p0.5-p99.5` windowing) | All tasks (16-bit PNG & TIFF ingest) | Pillow `.convert("RGB")` / `.convert("L")` clipped 16-bit pixel intensities above 255 to pure white. | 16-bit PNG and TIFF uploads are windowed deterministically via `p0.5-p99.5` percentiles to `[0, 255]` (flat-image safe, zero NaN) with `source_bit_depth` and `ingest_windowing` recorded in `Image.meta`. Standard 8-bit JPEG/PNG/WebP uploads remain byte-unchanged. |
| I-8 | Pinned export runtimes & public changelog | All trainable tasks & ONNX exports | Export sidecars and reproducibility packs did not consistently record complete pinned software runtime versions. | Software-only `runtime_versions` (`python`, `torch`, `torchvision`, `transformers`, `safetensors`, `onnx`, `onnxruntime`) are pinned in worker requirements and emitted in `.safetensors`, `trainox-export-sidecar/2` (`sidecar.json`), and `pack.json`. |

## Transparent handling of pre-V131C models and `schema_version=1` versions

- Pre-V131C `DatasetVersion` rows (`schema_version=1`) are never silently rewritten and never given fake v2 immutability guarantees. Every version list, detail view, evaluation report, and reproducibility pack explicitly labels them `legacy_exploratory: true` (`Pre-V131C schema`).
- Pre-V131C `ModelArtifact` rows whose stored metrics predate validation-locked thresholds continue to render cleanly across Evaluation, Compare, Curves, and Reproducibility Packs, labeled truthfully as `threshold_source: legacy_unrecorded` rather than fabricating validation-locked provenance.
- Existing pre-V131C `curves_meta` records without `sampling_mode` or `sampling_seed` render cleanly with their originally recorded image count and capped flag.
- All active models remain 100% permissive (`Apache-2.0`, `BSD-3-Clause`, `MIT`) — see [Models & licenses](https://trainox.ai/guide/models-and-licenses/) ([Markdown](https://trainox.ai/guide/models-and-licenses.md)) and the machine-readable [/api/v1/models/capabilities/](https://trainox.ai/api/v1/models/capabilities/) JSON for the full SPDX license and provenance table.

## Verifying provenance via API, CLI, and Reproducibility Packs

```
# Inspect locked thresholds and evaluation coverage
trainox eval -p myproject latest
# Inspect dataset version schema_version, legacy_exploratory, and confirmed_empty_count
trainox version show -p myproject v1
# Train a medical project with explicit anatomical flip consent (off by default)
trainox train -p my-med-project --allow-anatomical-flips --yes
# Verify a reproducibility pack (pack.json + methods.md + runtime_versions)
trainox pack show <model_id>
```
