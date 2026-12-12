# Demo datasets and pre-presentation check

Three public **video** datasets, chosen so the demo shows (1) counting accuracy with real
numbers on dense crowds, (2) the religious-gathering story, and (3) a clean CCTV baseline.

| # | Dataset (Kaggle) | Clips to show | Why | Ground truth |
|---|---|---|---|---|
| 1 | [CroHD / Head Tracking 21](https://www.kaggle.com/datasets/hoangxuanviet/crohd-head-tracking-21) | **HT21-02** stadium entrance at night (~220 people/frame, gate surge), **HT21-03** dense crossing (~260/frame), **HT21-01** indoor station (~50/frame) | Real dense crowds filmed from above, like a temple gate or ghat. Every head in every frame is labelled, so accuracy can be shown as numbers. Only the train sequences (01-04) have public labels. | `gt/gt.txt` (MOT format) |
| 2 | [HAJJv2](https://www.kaggle.com/datasets/tarikalafif/hajjv2-dataset) | **Tawaf** and **Jamarat** clips (densest), one **Arafat** clip (calmer, for contrast) | Real Hajj footage: the religious-gathering scenario itself. Shows early warnings, "Pause entry" first, multilingual announcements. | Abnormal-behaviour frame labels only (no head counts) |
| 3 | [Mall](https://www.kaggle.com/datasets/chaozhuang/mall-dataset) | The 2,000-frame sequence (stitch to video) | Ordinary CCTV angle and resolution, 13-53 people: shows the sparse path (person boxes, tracking, speed) is accurate too. | Count per frame (`mall_gt.mat`) |

Backup if one of the above is unavailable: [Abnormal High-density Crowds](https://www.kaggle.com/datasets/angelchi56/abnormal-highdensity-crowds) (original CC BY 4.0 on IEEE DataPort).

Check the licence on each Kaggle page before presenting. CroHD comes from MOTChallenge (normally non-commercial research use).

## Judges' own videos

Nothing is tuned to these three datasets. For any new clip the pipeline:

1. probes 3 frames with both the density-map counter and the person detector;
2. uses the **density map** if the crowd is very dense or the detector sees under 70% of the people (occlusion), otherwise **person detection + tracking**;
3. shows a **Count confidence** (high / medium / low) and why that mode was chosen;
4. warns if the accurate models are not installed, nothing was detected, or the clip is sampled sparsely.

## Pre-presentation checklist (run on the presenting laptop)

1. `git pull`, then in `backend`: `pip install -r requirements.txt -r requirements-ml.txt`
   (YOLO + PyTorch; without them counts on dense crowds are far too low and the page says so).
2. Start the backend once with internet so the DM-Count weights (~86 MB) download into `backend/models/`.
3. Put the datasets in one folder, e.g.
   ```
   demo_data/crohd/HT21-01/{img1,gt}   demo_data/crohd/HT21-02/...   demo_data/crohd/HT21-03/...
   demo_data/mall/frames + mall_gt.mat
   demo_data/hajj/*.mp4
   ```
4. Run `python scripts/demo_check.py --root demo_data`. Every CroHD and Mall clip should say **PASS**
   (average error within 15%). The table is saved to `backend/data/reports/demo_check.md`.
5. Make upload-ready videos from frame folders:
   `python scripts/evaluate_crowd_dataset.py --frames demo_data/crohd/HT21-02/img1 --make-video HT21-02.mp4`
6. Upload HT21-02, one Tawaf clip and the Mall video on the Video Upload page once before the demo
   (first run is slower while models load). Check: Count confidence chip, Risk page alerts,
   "Do now" deadlines, announcement text.
7. If any clip shows **CHECK**, send the `demo_check.md` table so thresholds can be tuned before the day.
