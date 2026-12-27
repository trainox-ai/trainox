# Models & licenses

100% permissive code and weights (Apache-2.0, BSD-3-Clause, MIT) — generated directly from the live rights registry.

Every active model, trainer, inference engine, and base checkpoint on Trainox uses strictly permissive open-source licenses: Apache-2.0, BSD-3-Clause, or MIT only. There is zero AGPL-3.0 or GPL code or weight dependency in any active training or inference lane, zero Ultralytics, zero Objects365-pretrained checkpoints, zero SAM 3, and zero CC-BY-NC medical weights (no MedSAM 2). The table below is generated directly from the live rights registry (rights revision 2026-12-18.1; machine-readable JSON at [/api/v1/models/capabilities/](https://trainox.ai/api/v1/models/capabilities/)).

## All 7 AI capabilities — models, licenses, and provenance

| Capability | Model family & tier | SPDX license | Pretraining provenance | Deployment & scope |
|---|---|---|---|---|
| Object detection (`detect`) | Trainox Detect · Fast (D-FINE-Nano) [fast] | Apache-2.0 | ImageNet-1k + COCO-2017 (zero Objects365) | Trainable · .safetensors + ONNX · phone_pwa (<10 MB) |
| Object detection (`detect`) | Trainox Detect · Balanced (D-FINE-Small) [balanced] | Apache-2.0 | ImageNet-1k + COCO-2017 (zero Objects365) | Trainable · .safetensors + ONNX · desktop/server ONNX |
| Object detection (`detect`) | Trainox Detect · Accurate (D-FINE-Large) [accurate] | Apache-2.0 | ImageNet-1k + COCO-2017 (zero Objects365) | Trainable · .safetensors + ONNX · desktop/server ONNX |
| Instance segmentation (`segment`) | Trainox Segment · Fast (Mask R-CNN MobileNetV3-Large-FPNv2) [fast] | BSD-3-Clause | ImageNet-1k backbone (zero Objects365) | Trainable · .safetensors + ONNX · desktop/server ONNX |
| Instance segmentation (`segment`) | Trainox Segment · Balanced (Mask R-CNN ResNet50-FPNv2) [balanced] | BSD-3-Clause | ImageNet-1k + COCO-2017 (zero Objects365) | Trainable · .safetensors + ONNX · desktop/server ONNX |
| Instance segmentation (`segment`) | Trainox Segment · Accurate (Mask R-CNN ResNet50-FPNv2 Multi-Scale) [accurate] | BSD-3-Clause | ImageNet-1k + COCO-2017 (zero Objects365) | Trainable · .safetensors + ONNX · desktop/server ONNX |
| Image classification (`classification`) | Trainox Classify · Fast (MobileNetV3-Large) [fast] | BSD-3-Clause | ImageNet-1k | Trainable · .safetensors + ONNX · phone_pwa (<10 MB) |
| Image classification (`classification`) | Trainox Classify · Balanced (ConvNeXt-Tiny) [balanced] | BSD-3-Clause | ImageNet-1k | Trainable · .safetensors + ONNX · desktop/server ONNX |
| Image classification (`classification`) | Trainox Classify · Baseline (Scratch 4-Block CNN) [baseline] | MIT | None (zero external pretraining; user data only) | Trainable · .safetensors + ONNX · desktop/server ONNX |
| Medical segmentation (`segmentation-medical`, RUO) | Trainox MedSeg · Fast (UNet2D Scratch, RUO) [fast] | MIT | None (zero external pretraining; user data only) | Trainable · .safetensors + ONNX · desktop/server ONNX · RUO only |
| Medical segmentation (`segmentation-medical`, RUO) | Trainox MedSeg · Balanced (ResNet34-UNet, RUO) [balanced] | BSD-3-Clause | ImageNet-1k encoder (zero CC-BY-NC medical weights) | Trainable · .safetensors + ONNX · desktop/server ONNX · RUO only |
| Smart Select & mask propagation (`interactive_segment`) | SAM 2.1 Hiera Small (Interactive Smart Select) [fast] | Apache-2.0 | Meta SA-V + SA-1B | Server-side only (never redistributed) |
| Smart Select & mask propagation (`interactive_segment`) | SAM 2.1 Hiera Base+ (Auto-Seg Stage 2 & Propagation) [balanced] | Apache-2.0 | Meta SA-V + SA-1B | Server-side only (never redistributed) |
| Open-vocab auto-label (`open_vocab_detect`) | OWLv2 Base Patch16 Ensemble (Open-Vocab Auto-Label) [balanced] | Apache-2.0 | Google WebLI (zero Objects365) | Server-side only (never redistributed) |
| Open-vocab auto-label (`open_vocab_detect`) | OWLv2 Large Patch14 Ensemble (High-Recall Auto-Label) [accurate] | Apache-2.0 | Google WebLI (zero Objects365) | Server-side only (never redistributed) |
| Semantic search (`semantic_search` / Find) | OpenAI CLIP ViT-B/32 (Semantic Search & Embeddings) [balanced] | MIT | OpenAI WIT | Server-side only (never redistributed) |

## Honest architecture & tier guidance (measured benchmarks)

- Object detection (`detect`): D-FINE (`-coco` checkpoints only, Apache-2.0, zero Objects365). NMS-free ONNX export (opset 17, 0 GridSample ops). `fast` (D-FINE-Nano) is phone-eligible (`phone_pwa`).
- Instance segmentation (`segment`): Torchvision Mask R-CNN v2 (BSD-3-Clause, single-pass polygon extraction). `balanced` (ResNet50-FPNv2, ~175 MB) is the default tier with higher accuracy and lower latency on standard GPUs; `fast` (MobileNetV3-Large-FPNv2, ~94 MB) offers a lighter-weight memory and storage footprint. Desktop/server ONNX export only (`phone_eligible=false`).
- Image classification (`classification`): `fast` (MobileNetV3-Large, BSD-3-Clause, default) is phone-eligible and exports a compact FP16 `phone_pwa` ONNX file (8.47 MB < 10 MB with 1.0000 Top-1 agreement against FP32; dynamic INT8 dropped Top-1 agreement to 0.8611 and is not default). `balanced` (ConvNeXt-Tiny, BSD-3-Clause) provides highest small-dataset accuracy for desktop/server ONNX. `scratch_cnn` (MIT) is kept as a zero-external-pretraining baseline.
- Medical segmentation (`segmentation-medical`, Research Use Only): `fast` (UNet2D, MIT, zero external pretraining) remains the default tier after our honest 2D/2.5D A/B promotion gate. `balanced` (ResNet34-UNet, BSD-3-Clause ImageNet-1k encoder with deterministic 1/3/5-channel `conv1` adaptation) achieved +0.1372 Dice and -13.51 mm HD95 improvement in 2.5D multi-slice mode (and +0.0504 Dice with +2.48 mm HD95 in 2D single-slice mode), so it is exposed explicitly and recommended for 2.5D multi-slice series. All medical models are strictly Research Use Only (RUO), never for primary clinical diagnosis, and never phone-eligible.
- Server-side-only assistants: SAM 2.1 (Apache-2.0, SA-1B + SA-V) for Smart Select and mask propagation, OWLv2 (Apache-2.0, WebLI, zero Objects365) for open-vocabulary Auto-Label, and OpenAI CLIP ViT-B/32 (MIT) for semantic Find. These run strictly on Trainox servers and are never redistributed.

## Weight format (.safetensors), ONNX profiles, and attribution

- Zero-pickle `.safetensors` (`trainox-safetensors/1`): all four trainable tasks persist weights as self-contained `.safetensors` files with an embedded JSON manifest and zero `torch.load` pickle deserialization.
- ONNX export profiles across all 4 tasks: `standard_onnx` (default desktop/server ONNX opset 17 across detect, segment, classification, and medical RUO) and `phone_pwa` (<10 MB compact ONNX available strictly on `D-FINE-Nano` and `MobileNetV3-Large`; refused with 409 `export_profile_not_eligible` on non-eligible or medical models).
- Commercial attribution duties: Trainox claims no ownership and charges no royalties on your trained models. Every export ships `sidecar.json` (`trainox-export-sidecar/2`), `LICENSE_NOTICE.txt`, and verbatim `THIRD_PARTY_LICENSES.txt` (Apache-2.0, BSD-3-Clause, MIT). Retain those notice files alongside redistributed model binaries to satisfy upstream permissive attribution terms. Inspect any model's rights via `GET /api/v1/trained-models/<id>/rights/` or `trainox models rights <id>`.
- Dataset layouts retained: YOLO `.txt` (`class cx cy w h` + `data.yaml`) and COCO JSON import/export remain fully supported — file layouts have no license.

## Video decoding (PyAV / FFmpeg) policy

Server-side video frame sampling on hosted Trainox uses PyAV/FFmpeg internally as a hosted SaaS service (GPLv2+ has no network/SaaS distribution trigger). Zero PyAV or FFmpeg binaries are ever bundled inside user dataset exports, model weights, or ONNX bundles. Any future distributed worker container image must compile `av` from source (`pip install --no-binary av av`) against LGPL-only FFmpeg (`--disable-gpl`).

## Legacy .pt checkpoint sunset (90-day read-only window)

Pre-cutover legacy Ultralytics `.pt` checkpoints are permanently read-only (`legacy_readonly=true`) and cannot be executed, fine-tuned, or exported (HTTP 409 `legacy_ultralytics_retired`, zero credits charged). They remain downloadable and inspectable via `GET /api/v1/trained-models/<id>/rights/` during the 90-day sunset window so you can archive your weights and retrain on the permissive `.safetensors` engine. Legacy `.pt` artifacts are never labeled permissive or cleared for commercial embedding.

## Scientific & medical integrity changelog

Evaluation methodology fixes, validation-locked thresholds, complete dataset-version freezing, 2.5D series-isolated inference, NIfTI affine preservation, medical flip policy, 16-bit percentile windowing, and runtime version pinning are documented transparently on the public [Integrity Changelog](https://trainox.ai/guide/integrity-changelog/) ([Markdown](https://trainox.ai/guide/integrity-changelog.md)).
