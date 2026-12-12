# Bundled sample clips

These back the sample buttons on the Video Upload page. They are copied into
`data/uploads/samples/` the first time a button is clicked.

| File | What it is | Expected result |
|---|---|---|
| `real_world_crowd.mp4` | 20 s of real street footage (768x576, 10 fps), first 20 s of OpenCV's `samples/data/vtest.avi` (Apache-2.0, OpenCV project) | 3 people at the start, about 6 for most of the clip, 8 at the busiest moment (about 15 s); 9 different people pass through, and each keeps one ID (#1 to #9) for the whole clip. Normal band, no alerts |
| `calm_corridor.mp4` | 20 s of a quiet indoor corridor (768x432, 12 fps), first 20 s of Intel's `people-detection.mp4` from github.com/intel-iot-devkit/sample-videos (CC BY 4.0, Intel Corporation) | 0-2 people, Normal band, no alerts |
| `crowded_square.mp4` | 20 s of a busy pedestrian square (1280x720, 30 fps, fixed camera), sequence MOT17-02 (SDP frames) of the MOT17 benchmark, motchallenge.net, licensed CC BY-NC-SA 3.0 (non-commercial, attribution, share-alike). Re-encoded to H.264. Cite: Milan et al., "MOT16: A Benchmark for Multi-Object Tracking", arXiv:1603.00831 | Official labels: 32 to 48 people per frame (median 44) **including people almost completely hidden**; people at least a quarter visible: 11 to 26 per frame (median 21); 74 different people in total, 65 of them ever at least a quarter visible. CrowdPulse switches to the density count here (yolov8n sees only ~15 of ~23 visible people) and shows about 13 to 31 per frame (average ~20), mean error about 3 people against the visible count. Takes ~35 s on a 4-core CPU (density map on a few keyframes, count interpolated between them). Many people stand still or are hidden for long stretches, so the "Unique IDs" number (~25) is lower than the true number of distinct people: IDs are only given to people the detector sees clearly |
| `synthetic_crowd.mp4` | drawn test shapes, used only when the pipeline is run with no video at all | not a real crowd; ignore its count |

`real_world_crowd.mp4` and `calm_corridor.mp4` are small, calm scenes; `crowded_square.mp4` is the step up to ~20 people. For real dense-crowd demos use your own
clips (Pexels, Kaggle CroHD/HAJJv2); 4K and 60 fps uploads are analysed as a 720p, 15 fps copy.
