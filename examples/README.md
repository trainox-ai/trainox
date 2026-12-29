# Examples

Five runnable scripts for the Trainox Python SDK (`trainox.py`). Each one:

- reads the key from `TRAINOX_API_KEY` and exits with a clear message when it is unset;
- talks to `https://trainox.ai/api/v1` (override with `TRAINOX_BASE_URL`);
- prints numbered progress (`[1/5] …`) and turns every `TrainoxError` into `error [code]: message` + `hint`;
- stops after the **free** price quote unless you pass `--yes`, so nothing spends credits by accident.

```bash
pipx install git+https://github.com/trainox-ai/trainox.git    # or: pip install requests, and run from a clone
export TRAINOX_API_KEY=tx_live_...                             # https://app.trainox.ai → Settings → API keys
python examples/01_whoami_and_health.py
```

| Script | What it does | Key scope | Spends credits |
|---|---|---|---|
| [`01_whoami_and_health.py`](01_whoami_and_health.py) | server health, SDK/server version, key scope, credit ceiling, balance | `read` | no |
| [`02_upload_and_train.py`](02_upload_and_train.py) | resumable folder upload → optional YOLO-format label import → quote → train permissive D-FINE → download `.safetensors` (`-o .`) | `run` | with `--yes` |
| [`03_active_learning_auto_label.py`](03_active_learning_auto_label.py) | natural-language search → "label next" ranking → auto-label with your model → approve above a confidence line | `run` | with `--yes` |
| [`04_detect_api.py`](04_detect_api.py) | the public detect API: one picture (file or URL) → job → detections and result files | `run` | yes (flat, per image) |
| [`05_medical_dicom_nifti.py`](05_medical_dicom_nifti.py) | DICOM / NIfTI import with server-side de-identification, report, release — **research use only** | `write` | with `--yes` |

Every method these scripts call is documented at https://trainox.ai/guide/python/ (and in [`../docs/python.md`](../docs/python.md)).
The same steps as CLI commands are in [`../AGENT.md`](../AGENT.md); as MCP tools in [`../trainox_mcp/README.md`](../trainox_mcp/README.md).
