# Trainox guide

Trainox is a tool for building computer-vision datasets and training 100% permissive models on them. You upload images. You label them with boxes, outlines, or picture-level classes. A model pre-labels the rest for you, and you approve or reject its work. Then you split the data and train D-FINE (Apache-2.0), Mask R-CNN v2 (BSD-3-Clause), MobileNetV3-Large / ConvNeXt-Tiny (BSD-3-Clause), or medical UNet2D / ResNet34-UNet (Research Use Only) on a GPU, without writing a training script. The .safetensors weights and pure ONNX exports are yours to download. Everything is also available over a REST API, CLI, Python SDK, and MCP server.

## Quick start: from images to a trained model

Six steps. Each one is a page in the app, in this order:

- Create a project. A project holds your classes, your datasets and your trained models. Make one project per problem, not one per dataset.
- Create a dataset and upload images. Drag a folder in, or upload a .zip. If the zip is in YOLO format (images, labels and a data.yaml), the annotations come in with it.
- Label some images. Draw boxes in Label studio. Draw outlines in Seg studio. A few hundred is usually enough to start.
- Let a model label the rest. Auto-label predicts boxes. Auto-segment predicts outlines. Everything it produces waits in a review queue until you approve it.
- Split into train, validation and test. The split decides what your accuracy number means. It is worth doing on purpose.
- Train. Pick a model size and start the run. Watch it in Activity. When it finishes, download the weights.

## Projects, datasets and classes

A project holds everything: the class list, the datasets, the trained models. Classes are defined once per project. Every dataset inside it uses the same classes, so you can train on several datasets at once.

A dataset is a group of images inside a project. Most people make one dataset per source. One for the first batch of photos. One for what a colleague sent. One for a public dataset they downloaded. You can move images between datasets any time.

Splits belong to the images, not to the datasets. So you can keep files organised by where they came from, and separately decide which images the model learns from and which it is tested on.

## Uploading images

Three ways in, all on the dataset page:

- Individual images. Drag them in or use the file picker. Good for a handful.
- A .zip of images. One upload, imported in the background. You can close the tab. The import keeps running and shows up in Activity.
- A YOLO-format .zip. Images, a labels folder and a data.yaml. The annotations and class names come in with the images, so an existing dataset arrives ready to train on.

Images are converted to WebP when stored, and the long edge is capped. A thumbnail is made at the same time. A 7 MB phone photo usually ends up a few hundred kilobytes, with no visible difference at the sizes a detector trains at.

## Labelling: boxes and outlines

Label studio is for bounding boxes. Pick a class, drag on the image, and the box is saved. Arrow keys move between images. B stops drawing. Esc leaves drawing mode. You can label hundreds of images without reaching for the mouse to navigate.

Seg studio is for segmentation masks: outlines instead of rectangles. Use it when the shape matters. That means anything that is not roughly rectangular, anything that overlaps, and anything you need an area from.

The two studios are separate on purpose. A box model and an outline model are different models, trained on different labels. Mixing the two editors is how you end up with a dataset that is half of each.

## Auto-labelling and Auto-segmentation

Labelling by hand is the expensive part. After the first few hundred images it is mostly unnecessary. Trainox has two automatic lanes:

- Auto-label predicts bounding boxes. It can use an open-vocabulary model, where you describe the object in words. Or it can use a model you trained earlier in this project.
- Auto-segment predicts outlines. A trained Mask R-CNN v2 model extracts polygons in a single pass; with a detection or open-vocabulary model (D-FINE or OWLv2) it finds boxes first, then SAM 2.1 turns each box into an outline.

Nothing automatic goes straight into your dataset. It lands in a review queue and waits for you to approve or reject it. That is not caution for its own sake. A pre-label nobody looked at is a label you cannot trust, and a model trained on it will be wrong in exactly the way you did not check.

Running a lane again on the same images replaces the old suggestions. Anything still unreviewed was paid for and is then thrown away, so the app warns you first.

## Train, validation and test splits

Three splits, three different jobs:

- train — what the model learns from.
- validation — checked after every epoch. It picks which checkpoint is kept. The model does not learn from it, but it does affect the result.
- test — held back completely and scored once, at the end. This is the number that means something, because nothing in the run was chosen using it.

With no test split you still get a score. But it is a validation score, and validation helped pick the checkpoint. It will read higher than the model deserves.

One rule when splitting by hand: keep related images on the same side. Frames from one video. Several photos of one object. Scans of one patient. If near-duplicates land in both train and test, the test score is measuring memory, and it will not hold up on new data.

## Training a model

Training runs on a GPU worker. Progress shows up in Activity. You pick the task (boxes, outlines, image classes, or medical slices) and a permissive model tier. Everything else has a sensible default.

Model tier is the main trade-off. Bigger is not automatically better:

- fast and balanced — quick to train, compact .safetensors and ONNX files (fast D-FINE-Nano and MobileNetV3-Large are phone/edge eligible). Start here. Legacy CLI aliases n / s map to these tiers.
- accurate — more capacity, slower, more GPU memory (legacy CLI aliases m / l / x map cleanly to permissive tiers). Worth it when you have a lot of data and smaller tiers have stopped improving.

If a run is interrupted — a power cut, a driver fault, a worker restart — it resumes from its last checkpoint instead of starting over.

You can also continue training from one of your own earlier models instead of the stock weights. That is usually the fastest way to improve a model after adding new images.

## Your trained models

Every finished run gives you a model to keep. The Models page lists them grouped by project, with the best one in each group marked.

A model is named after its project, when it finished, and what it scored:

```
dogs-2026-09-04_12-13_mAP50-87
```

That name is fixed when the model is trained and never changes. Not if you rename the project, and not if you delete it. So a file you downloaded three months ago still matches what the app calls it.

From the Models page you can download the .safetensors weights, export to ONNX (with pure onnxruntime snippets and license attribution), run the model on one image to see how it behaves, or make it the project's active model so the automatic lanes use it by default.

Trained weights outlive their project. Archive or delete a project and its models stay. Training costs GPU time, and unlike images, a run cannot be re-done for free.

## Deploy & Predict: running a model on new pictures and videos

Trying a model on one picture is free and instant. Deploy &amp; Predict is for the rest: a whole dataset, a whole project, a zip of pictures you have not uploaded as training data, or a video. It runs on the GPU as a job, so it costs credits, and it hands back files you can keep.

Open it from the Deploy &amp; Predict tab on the Models page, the Predict with this model button on any model card, or the Predict card on the project page. The form asks three things, in this order:

- Which model. Any model you trained on this project.
- What to run it on. A dataset, the whole project, an upload (a .zip of pictures, or one picture), or a video (mp4, mov, mkv, webm…). For a video you also pick which frames to visit — every frame, or every 2nd, 5th, 10th or 30th. Every 30th frame is about one a second on ordinary footage.
- How strict. The confidence floor, the overlap above which two boxes count as one detection, the image size, and optionally which classes to keep.

The estimate is on the screen before the start button is, and the button says what it will do: Predict 51 images, Predict 720 frames. The estimate is a hold. The charge is the GPU time the run really took, and whatever was held and not used comes back.

What you get back. Three files. For pictures: a JSON with every detection, the pictures with the boxes drawn on them as a zip, and a CSV with the count per picture and class. For a video: the same JSON with one entry per visited frame and its time, the video with the boxes drawn on it (it keeps the original clock, whichever frames you visited), and a CSV with one row per second. That CSV holds the largest count seen in any one frame of that second, not the sum, so a car that stays in view for a second is one car, not thirty.

The results page shows the totals, the count per class, what the run cost, the annotated pictures (or the video, playing in the page) and the three downloads. Output files are kept for a limited number of days and then removed; the results page says when, and running the prediction again makes new ones.

Finding a run again. Every prediction has Open results and Download in its row under Activity and in its Details window, and each model on the Models page lists the runs made with it. A download link is made when you click it, so a page left open never hands out a dead one.

The same file twice. If you upload a file that was already predicted with the same model and settings, and its results are still kept, the form says so and offers to open them. Running it again is a separate button that says what it costs.

If the GPU machine loses power in the middle of a video, the run carries on from the last finished half-minute when that machine comes back, and every frame is delivered once. A run that cannot finish releases its hold and charges nothing.

From a program, GET /api/v1/predict-runs/ lists your runs, and the same run is two requests — GET /api/v1/projects/&lt;id&gt;/infer/estimate/ and POST /api/v1/projects/&lt;id&gt;/infer/start/, then GET /api/v1/jobs/&lt;job&gt;/results/ — and there is a simpler door for one picture at a time: POST /api/v1/detect/, API keys only, at a flat price per image. Both are in the API reference (/guide/api/), which is generated from the server's own routing table.

## Reading the accuracy numbers

The headline number is mAP50. It stands for mean average precision at an intersection-over-union threshold of 0.50. In plain words: across all your classes, how often does the model find the object and put the box roughly in the right place? A box counts as correct when it overlaps the true one by at least half.

It runs from 0 to 1. What counts as good depends on the problem. 0.95 is ordinary for large, clear, well-lit objects. It is excellent for small objects in cluttered scenes. The only useful comparison is against your own earlier runs on the same data. That is why the Models page groups by project and never ranks across projects.

mAP50-95 is the strict version, averaged over overlap thresholds from 0.50 to 0.95. It is always lower and it punishes sloppy boxes. Watch it if the exact boundary matters to you.

## The REST API

Everything the interface does goes through a REST API. So the same things work from a script: creating projects, uploading images, reading and writing annotations, starting jobs, exporting datasets.

Requests carry a bearer token:

```
Authorization: Bearer &lt;your token&gt;
```

The usual reason to use it is keeping a dataset in step with something else — a capture rig, a nightly job, a pipeline you already have — rather than replacing the interface.

## The command line

trainox_cli.py drives the same API from a terminal. It is two files that sit next to each other — trainox_cli.py and the library it imports, trainox.py — and it needs nothing but Python.

Signing in. The key is asked for once and remembered in ~/.trainox/config.json (on Windows, C:\Users\you\.trainox\config.json). Every later command reads it from there.

```
python trainox_cli.py login --base-url https://trainox.ai/api/v1 python trainox_cli.py whoami python trainox_cli.py doctor # python, config, server, version, clock, key — exit 0 when all is well python trainox_cli.py storage # check storage usage, allowance and paid-storage status python trainox_cli.py wait 812 # follow any job to the end, one line per step python trainox_cli.py logout
```

Install the full SDK, CLI and MCP server from PyPI (pipx install trainox-mcp, pip install trainox-mcp, or zero-install uvx trainox-mcp --toolset essential; Python 3.10+) or from https://github.com/trainox-ai/trainox (https://github.com/trainox-ai/trainox) (Git fallback: pipx install git+https://github.com/trainox-ai/trainox.git), or download the two standalone files directly with curl -O https://trainox.ai/cli/trainox.py and curl -O https://trainox.ai/cli/trainox_cli.py. An agent can use the same commands as MCP tools by pointing the client at trainox-mcp — the tools, their arguments, their errors and their exit codes are generated from the same table as the commands (the MCP page has the configuration snippets, and ten tested recipes are on the recipes page).

For a paper, V102 P6 adds two: python trainox_cli.py pack show 66 (and pack download / pack verify) gathers the dataset version, its hashes, the split fingerprint, the training configuration, the metrics, a Methods paragraph and a BibTeX entry into one byte-stable document, and python trainox_cli.py datasheet show 41 -p NAME --markdown describes the data itself (the source and licence fields are the owner's to type with datasheet set; what is not typed prints as "not stated").

A volume has its own verbs since V102 P4: python trainox_cli.py series view 7 -p study prints its geometry and its three planes, series plane saves one cut as a PNG, series measure gives area and volume in millimetres (or says they are not available), python trainox_cli.py masks propagate carries one drawn mask along the slices as a job that costs nothing, and export --format nifti-masks|dicom-seg writes the masks as volumes.

Since V102 P11 you can look for a picture by describing it, and find the ones you uploaded twice: python trainox_cli.py search status -p NAME says how many pictures have a vector, search embed computes the missing ones as a job that costs nothing, search text -p NAME "a person on a ladder" and search like 3112 rank them, and search duplicates / search diverse group the look-alikes and pick a spread. The vectors are computed on a worker from your own pictures and never leave your account.

Pictures that already live in a bucket or a PACS come in without re-uploading (V102 P10): python trainox_cli.py source add connects an S3-compatible bucket or a DICOMweb server read-only (the secret is sealed at rest and never shown again), source browse lists what it holds, source import fetches a selection and hands it to the same importer an upload goes through — DICOM is de-identified exactly as always — and source recheck answers what is new since the last look. Every address is checked against private and metadata ranges before every use, and redirects are never followed.

Several people can read the same pictures blind (V102 P5): python trainox_cli.py readers create -p NAME --name "study 1" --dataset train --reader 12 --reader 15 deals one picture set to independent readers, readers mark records a blind answer, readers report computes the agreement (Cohen's and Fleiss' kappa, box F1, mask Dice) once the set is closed, and readers adjudicate turns a disagreement into the gold label. The bare readers -p NAME lists the sets.

A clip is labelled frame by frame since V102 P13: python trainox_cli.py video import brings one in (any project, not only a medical one), video draw puts a box on one frame, video fill carries it across the frames between two of yours, video tracks lists what is tracked and what is worth checking, video export writes per-frame YOLO plus a tracks.json, and video predicted reads a prediction over a clip as objects rather than as a pile of boxes.

You can also run the GPU work on your own machine (V102 P12): python trainox_cli.py worker token-create "the machine under my desk" mints a token that belongs to your account and is shown once, worker tokens lists them with when each was last seen, worker token-revoke ends one, and worker doctor says why a worker is not connecting. Install the worker itself with pip install "trainox-worker[gpu]"; a job of yours then runs on your hardware and the queue never offers it anybody else's work.

Medical imaging has its own verbs — python trainox_cli.py medical …, python trainox_cli.py series …, python trainox_cli.py eval report — described in the medical section (#medical).

The address of the API lives in one variable, BASE_URL, at the top of trainox_cli.py. The copy you download points at https://trainox.ai/api/v1, so it works for a real account out of the box. Against a local server pass --base-url http://localhost:8000/api/v1 once to login (it is remembered along with the key), or set TRAINOX_BASE_URL in the environment.

Finding things. Neither switch needs an id you had to look up: -p takes a project name, an id, or a unique part of a name, and -m takes a model name, an id, or latest.

```
python trainox_cli.py projects python trainox_cli.py models python trainox_cli.py models -p helmets python trainox_cli.py artifacts download-url 66 # a signed link to a trained model's weights
```

Training. On train, -m is the permissive model tier — fast, balanced, or accurate (legacy aliases n, s, m, l, x are also accepted) — not a model name.

```
python trainox_cli.py train -p helmets -m fast -e 50 python trainox_cli.py estimate -p helmets -m fast -e 50 # costs nothing
```

Fine-tuning continues one of your own models with --from. The tier and the task come from the model you are continuing — a fast checkpoint carries on as fast, and a detector carries on detecting — so -m is refused rather than quietly ignored, because the two could contradict the file being loaded.

```
python trainox_cli.py train -p helmets --from latest -e 20
```

Pre-labelling. autolabel draws boxes, autoseg draws outlines. Both write suggestions, not labels: nothing touches your dataset until it is approved. --model takes one of your own trained models by name, --threshold is the confidence floor (default 0.35), and --scope is unlabeled or all — leave it out and you are asked.

```
python trainox_cli.py autolabel -p helmets --model latest --threshold 0.4 --scope unlabeled python trainox_cli.py autoseg -p helmets --model latest --threshold 0.5 --scope all
```

Approving. Approval is per image, not per box: the server takes an image and turns all of its pending suggestions into labels in one go, recording who approved it. --above rejects the weaker suggestions on each image first and then approves the images that still have something left — an image with nothing above the line is left completely alone. --kind picks which queue, because autolabel and autoseg fill two different ones.

```
python trainox_cli.py approve -p helmets --kind label --above 0.8 python trainox_cli.py approve -p helmets --kind segment --above 0.8
```

val and test cannot be bulk-approved, and this is not a setting. Your val split picks which checkpoint you keep and your test split is the exam the model sits afterwards. Both only mean something if a person looked at the labels. Approving them in bulk means accepting boxes a model wrote that nobody checked, and then measuring that same model against them — the score comes out high and means nothing. The server refuses it; there is no flag that turns it off. Approve those two splits one image at a time in the app.

Downloading weights. -o takes a folder (such as ., which preserves the server's .safetensors filename) or an explicit file path, and a Windows drive path is fine.

```
python trainox_cli.py download -p helmets -o . python trainox_cli.py download -p helmets -m latest -o D:\models\helmets.safetensors python trainox_cli.py download --model-id 42 -o ./weights
```

Trying a model on one picture. predict sends a local image, gets coordinates back, and draws them on a copy on your machine — the server returns numbers, not a rendered picture. When it finds something it writes &lt;name&gt;_predictions.json into -o, plus &lt;name&gt;_predicted.jpg when Pillow is installed. A run that finds nothing tells you so and writes no files.

```
python trainox_cli.py predict -p helmets -i photo.jpg -m latest -c 0.25 -o ./out
```

Predicting over many pictures, or a video. The same predict with a different source is a Deploy &amp; Predict (#deploy) job: it spends credits, prints the hold before it starts, and saves the three result files into -o. Give it exactly one of --dataset (a name, an id or a split), --all-images, --zip, --folder (zipped on your machine first) or --video. --every N visits every Nth frame of a video. --iou, --imgsz (320, 640, 960 or 1280), --classes a,b and --outputs json,zip,csv shape the run; --max-credits N refuses before anything starts if the hold would be above N.

```
python trainox_cli.py predict -p helmets --dataset test -o ./out python trainox_cli.py predict -p helmets --folder ./site-photos -o ./out -y python trainox_cli.py predict -p helmets --video gate.mp4 --every 5 -o ./out
```

The same input twice. If the same file (or dataset), the same model and the same settings already ran and its files are still kept, predict says which job it was and how to download it, and starts nothing. --run-again runs it anyway, and pays again.

Getting the files of a run again. runs lists your predictions, newest first, with what each counted and until when its files are kept (-p for one project, -m for one model). results prints the summary of one and downloads its files when you give it -o — useful after --no-wait.

```
python trainox_cli.py runs -p helmets python trainox_cli.py results 1234 python trainox_cli.py results 1234 -o ./out
```

The public detect endpoint. detect sends one picture, from your disk or a public link, through POST /api/v1/detect/ at its flat price per image. It uses the project's active model (or, without one, its newest) unless -m names another; --annotated also asks for the picture with the boxes drawn on it.

```
python trainox_cli.py detect -p helmets -i photo.jpg -o ./out python trainox_cli.py detect -p helmets --image-url https://example.com/gate.jpg
```

Before you train: is the dataset healthy? health refresh checks class balance, unlabeled pictures, broken or duplicate boxes, outlines, copies and pictures of one series in two splits; it is free and exits 2 when a serious problem is found (the run is never blocked by it).

```
python trainox_cli.py health refresh -p helmets # compute the report (free) python trainox_cli.py health show -p helmets --json # the last report; exit 2 = a HIGH finding
```

An automatic split. split preview shows a seeded train / valid / test plan that keeps a series or a copied picture in one split and balances classes; split apply applies exactly that plan and prints the test fingerprint; split undo takes it back for a week. Rows move, files do not.

```
python trainox_cli.py split preview -p helmets --ratio 70/20/10 --seed 7 python trainox_cli.py split apply -p helmets --ratio 70/20/10 --seed 7 -y python trainox_cli.py split undo -p helmets
```

Dataset versions. version create freezes the labeled pictures and their labels; train --version v3 trains on exactly that version and every model records the version it came from; version export builds the same archive byte for byte every time.

```
python trainox_cli.py version create -p helmets --name "after review" python trainox_cli.py version list -p helmets python trainox_cli.py version export -p helmets v3 --format coco -o ./out
```

Image preparation and early stopping. --augment picks a preset (none, light, standard, strong, custom), --preprocess prepares every picture the same way for training and prediction, and --patience says how many epochs without improvement end a run early. A finished run says why it ended — for example that it finished early at epoch 72 of 100 — and an early stop costs less.

```
python trainox_cli.py augment preview -p helmets --images 501,502 --augment light -o ./preview python trainox_cli.py train -p helmets -e 100 --patience 30 --augment light --preprocess resize=fit -y python trainox_cli.py status --job 1234 # "ended: Finished early at epoch 72 of 100 …"
```

Comparing models. models compare puts two to five models side by side and names the best one only when they were tested on the same pictures with the same classes; otherwise it says why they cannot be ranked.

```
python trainox_cli.py models compare 12 13 -p helmets python trainox_cli.py models compare 12 13 -p helmets --csv > comparison.csv
```

Active learning. active next runs a model over the unlabeled pictures and lists the ones it is least sure about — label those first; active mistakes lists where a confident model disagrees with your own labels. Both are billed as a prediction and change nothing by themselves.

```
python trainox_cli.py active next -p helmets -m latest --limit 50 -y --wait python trainox_cli.py active mistakes -p helmets -m latest -y --wait
```

Review. review list shows the pictures waiting for review and how far it is; review mark approves or rejects them (a rejection carries one line saying what to fix).

```
python trainox_cli.py review list -p helmets python trainox_cli.py review mark 501 502 -p helmets --as approved
```

Working together. members invites people to a project as admin, editor or viewer, changes roles and removes people; invites lists, accepts or declines the invitations sent to your address. Only the owner makes someone admin (after reading roles). Paid work a member starts is billed to the project owner, and only when the owner switched spending on for that person (members spending, with a monthly limit). audit is the project's activity log: who did what, and audit trace shows who gave that person their role. A member sees what the owner allows them with allowance show (the monthly limit, used and remaining this month, the reset date — never the owner's balance) and asks for more with spending request; the owner answers with spending approve or spending decline.

```
python trainox_cli.py roles python trainox_cli.py members invite ada@example.com --role editor -p helmets python trainox_cli.py members spending 42 --on --monthly-cap 200 -p helmets python trainox_cli.py allowance show -p helmets python trainox_cli.py spending request -p helmets --cap 500 python trainox_cli.py spending approve 7 -p helmets --cap 300 python trainox_cli.py members list -p helmets python trainox_cli.py invites accept 12 python trainox_cli.py audit list -p helmets --group data python trainox_cli.py audit trace 981 -p helmets
```

Getting started. onboarding show [--project P] [--task T] lists project- and task-scoped steps and blockers; sample create makes a labeled, split sample project drawn by Trainox (no photos); catalog lists public datasets and the importer for each.

```
python trainox_cli.py onboarding show --project helmets --task detect python trainox_cli.py sample create python trainox_cli.py catalog
```

Notifications. notifications lists what the bell shows (finished or failed training, ready results, low credits, storage warnings) and switches the e-mail of each event on or off.

```
python trainox_cli.py notifications list --unread python trainox_cli.py notifications prefs --on predict_finished
```

Your account. account shows and edits your profile, sets its picture and downloads your data (metadata only: no pictures, keys or wallet addresses). Changing the sign-in address and asking for the account to be deleted are done in Settings in the browser — an API key cannot do either.

```
python trainox_cli.py account show python trainox_cli.py account update --company "Synthetic Labs" --timezone Europe/Berlin python trainox_cli.py account export -o ./my-trainox-data.json
```

Watching and stopping work.

```
python trainox_cli.py status python trainox_cli.py status -p helmets -f # follow until it ends python trainox_cli.py cancel 1234 python trainox_cli.py import status medical-12 --watch # any import: progress, queue place, ETA python trainox_cli.py datasets -p helmets # datasets · classes · images · labels: the pages, scripted python trainox_cli.py classes add -p helmets helmet python trainox_cli.py images -p helmets -d batch-2 python trainox_cli.py labels add-box 501 --class 12 --xywh 0.5 0.5 0.2 0.3 python trainox_cli.py review approve 501 -p helmets # or review reject python trainox_cli.py archive restore-images 501 502 python trainox_cli.py label open 501 # the boxes studio page of one picture python trainox_cli.py seg open 501 # the masks studio page
```

Exit codes, for scripting: 0 success, 1 the command failed, 2 the command line was wrong (this is what -m with --from returns), 3 the job itself failed. Anything that spends credits asks first; pass -y in a script, and --no-wait to start a job and exit instead of watching it.

## Medical imaging: DICOM import, de-identification, series (research use only)

A project whose kind of pictures is a medical modality (dermatology, ophthalmology, endoscopy, dental, radiology, ultrasound, veterinary, other) is a medical project: every page carries the research-use-only line, uploads need your confirmation that the images are de-identified, and the medical import is open. Trainox is not a medical device, makes no clinical claim, stores no patient identifier and claims no regulatory clearance — /medical/ (/medical/) says what it does and does not do, /medical/data-processing/ (/medical/data-processing/) what is stored and for how long.

DICOM import. Zip the DICOM files (folders inside are fine, names do not matter — files are recognised by their bytes) and open Medical import on the project page, or send the zip to the API. The browser counts the files first and the server quotes what will be created before anything is uploaded. On the server every header goes through a whitelist (profile ps3.15-basic+trainox): only rows, columns, spacing, window, rescale, modality, a fixed body-part vocabulary, laterality, view, sex (M/F/O), an age band and slice geometry leave the file; every UID becomes a salted hash; names, IDs, dates, descriptions, private tags, overlays and sequences are dropped and counted. The pixels become a lossless 8-bit PNG (rescale and window applied; MONOCHROME1 inverted) with a thumbnail, and the original file is deleted — only the sha256 of its bytes is kept as provenance.

States. queued → running → done | partial | failed | cancelled. Partial means some files were rejected, each with a code (dicom_no_pixel_data, dicom_multiframe_use_video_import, dicom_encapsulated_unsupported, not_dicom, series_already_imported, …) and a masked name (file #3; your filenames never reach the server's records). A finished import holds its pictures until you read the de-identification report and press Release; they then land in the dataset in slice order, one Series per DICOM series. Pictures the burned-in-text check flagged stay back until you release them explicitly; when no text detector is installed the report says the check did not run.

API. GET /api/v1/medical/config/ first; then POST /api/v1/projects/&lt;id&gt;/medical/imports/estimate/, POST /api/v1/projects/&lt;id&gt;/medical/imports/ (multipart file, confirm_deidentified=true, an Idempotency-Key header), poll GET /api/v1/projects/&lt;id&gt;/medical/imports/&lt;iid&gt;/, read …/report/, then POST …/release/. Series: GET /api/v1/projects/&lt;id&gt;/series/. Every refusal is {detail, code, hint, next_action}; the reference's Medical section lists every route.

```
python trainox_cli.py project modality -p "Chest CT" radiology python trainox_cli.py medical terms accept -p "Chest CT" python trainox_cli.py medical import dicom -p "Chest CT" ./study_folder --window lung --wait python trainox_cli.py medical imports report 12 -p "Chest CT" python trainox_cli.py medical imports release 12 -p "Chest CT" python trainox_cli.py series list -p "Chest CT" python trainox_cli.py eval report -m 66 --cite
```

For a paper. Models → Evaluation shows every model's held-out numbers with the test-set fingerprint recorded when the run started (GET /api/v1/trained-models/&lt;id&gt;/evaluation/?as=json, report.v1; ?as=csv, ?as=citation). COCO exports carry the provenance block, and POST /api/v1/projects/&lt;id&gt;/import-coco/ puts a COCO document's annotations back onto the pictures, matched by the provenance hash.

The CLI zips a folder for you, reads the headers locally when pydicom is installed (so you see which tags will be dropped before anything leaves your machine), shows the estimate, asks for the attestation (or -y), uploads once, and with --wait watches the conversion and exits 0 done, 2 partial, 3 failed, 4 cancelled, 5 over a cap, 6 terms not accepted. eval report prints the held-out numbers of a model with the test-set fingerprint, as JSON, --csv or a --cite line.

## Credits, payment and storage

GPU work is metered in credits. Training, auto-labelling and auto-segmentation each cost according to the work they actually do. The app estimates the cost before a job starts, holds the credits while it runs, and settles up at the end. Cancel a run half way and you are charged for the half it did.

You top up with USDT, on the TRON or Ethereum network. There is no card and no bank transfer. Send the deposit, it is detected on-chain, and once its block is final it becomes credits in your account — usually within a few minutes. Any amount of USDT on the shown network is credited (there is no minimum and no maximum; an amount too small to make one credit is recorded but not credited). Send only USDT, on exactly the network shown: other tokens or networks are not credited. Deposits under 1 USDT are credited too, but we don't send an e-mail for them; every deposit is listed in the deposit history on the Credits page. This is deliberate: it works the same way from anywhere, without depending on whether international cards work where you are.

Institutions can pay by invoice. The Credits page has a request form (organisation, billing contact, address, tax id, purchase-order number, credits); a member of staff answers it and the credits land on the account. Nothing is charged by filing, and no card details are ever asked for.

Storage has a free allowance. Past it you can turn on metered storage and uploads go through again. Nothing is ever deleted for crossing a line. You are asked first.

## Frequently asked questions

What is Trainox? — Trainox is a tool for building computer-vision datasets and training detection, classification, and medical segmentation models on them. You upload images, label them with boxes or outlines, let a model pre-label the rest, split the data into train, validation and test, and train a permissive D-FINE (Apache-2.0) model. Then you download the .safetensors or ONNX weights. There is also a REST API for everything.

How many images do I need to label before training? — A few hundred per class is usually enough for a first useful model. The point of the first run is not accuracy. It is to get a model good enough to pre-label the rest, so the remaining thousands become review work instead of drawing work.

What is the difference between object detection and segmentation? — Detection puts a rectangle around each object. Segmentation traces its outline. Detection is cheaper to label, faster to train, and enough for counting, finding and cropping. Segmentation is what you need when the shape matters: measuring area, separating objects that overlap, or anything that is not roughly rectangular.

What is auto-labelling, and can I trust it? — Auto-labelling runs a model over your unlabelled images and suggests annotations. In Trainox those suggestions never enter the dataset on their own. They wait in a review queue until you approve or reject them. Treat it as a fast first pass that removes the drawing, not the judgement.

Do I need a GPU? — Not your own. Training runs on a GPU worker and you watch it from the browser. Labelling, uploading and reviewing need nothing but a browser.

What is mAP50? — Mean average precision at an IoU threshold of 0.50. It is the standard accuracy score for object detection. It asks how often the model finds the object and places the box so it overlaps the correct one by at least half, averaged over all classes. It runs from 0 to 1, and it only means something compared with other runs on the same dataset.

Why do I need a test split if I already have validation? — Validation is checked every epoch and decides which checkpoint is kept. So the run is partly tuned to it and its score reads high. The test split is scored once, at the end, and nothing in the run was chosen using it. That is what makes it an honest estimate of how the model behaves on data it has never seen.

Which model size tier should I choose? — Start with fast or balanced (D-FINE Nano / Small). They train quickly and produce compact files (fast is phone/edge eligible via NMS-free ONNX). Move up to accurate (D-FINE Large) only after smaller tiers stop improving with more data.

Can I import an existing YOLO dataset? — Yes. Upload a .zip with your images, the matching labels folder and a data.yaml. It is imported with the annotations and class names already attached.

What format are the trained weights? — A permissive .safetensors checkpoint (trainox-safetensors/1, zero pickle) plus optional NMS-free ONNX export (.onnx) with LICENSE_NOTICE.txt and sidecar.json. It is yours under Apache-2.0 / BSD-3-Clause / MIT: download it and run it anywhere without depending on Trainox.

How do I pay for GPU time? — You top up with USDT, on the TRON or Ethereum network. No card and no bank transfer. You send a deposit, it is detected on-chain, and it becomes credits — any amount on the shown network. Deposits under 1 USDT are credited too, without an e-mail; the deposit history on the Credits page lists every one. This works the same way from anywhere, whether or not international cards work where you are. An institution that pays by invoice or purchase order files a request on the Credits page; staff grants the credits once the invoice is settled.

How much does a training run cost? — It depends on how much work the run actually does, so the app shows an estimate before you start. Credits are held while the job runs and settled when it finishes. If you cancel half way, you pay for the half that ran.

What happens to my models if I delete a project? — They are kept. Trained weights outlive their project, because a training run costs GPU time and cannot be re-done for free the way images can be re-uploaded. They stay on the Models page under the name they were given when they were trained.

Can I train on more than one dataset at once? — Yes. Splits belong to the images, not to the datasets. A training run uses every image in the project marked as train, whichever dataset it lives in.

## Glossary

| term | meaning |
|---|---|
| Annotation | A label attached to an image: a bounding box or a segmentation mask, together with the class it belongs to. |
| Bounding box | A rectangle marking where an object is. Four numbers per object, and the cheapest useful annotation there is. |
| Class | One kind of thing you are detecting — “hardhat”, “gloves”, “ladder”. Defined per project. |
| Epoch | One complete pass over the training images. Training runs for many; accuracy usually climbs quickly at first and then flattens. |
| Ground truth | The labels you approved — what the model is measured against. Its quality is the ceiling on the model's. |
| IoU | Intersection over union: how much a predicted box overlaps the true one, from 0 to 1. The threshold in “mAP50”. |
| mAP50 | Mean average precision at IoU 0.50. The headline accuracy score for detection. |
| Mask | A traced outline of an object rather than a rectangle. The segmentation equivalent of a bounding box. |
| Pre-labelling | Letting a model propose annotations so you review rather than draw. Also called auto-labelling. |
| SAM 2.1 | An Apache-2.0 foundation segmentation model that turns a box or a point into an outline. Used by Smart Select, Auto-segment, and slice/video mask propagation. |
| Split | Which of train, validation or test an image belongs to. |
| Weights | The trained model file. A permissive .safetensors checkpoint or exported ONNX file you can download and run anywhere without copyleft obligations. |
| D-FINE | An Apache-2.0 real-time object detector trained in Fast, Balanced, and Accurate tiers with NMS-free ONNX export. |
