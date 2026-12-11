# Bundled sample clips

These back the sample buttons on the Video Upload page. They are copied into
`data/uploads/samples/` the first time a button is clicked.

| File | What it is | Expected result |
|---|---|---|
| `real_world_crowd.mp4` | 20 s of real street footage (768x576, 10 fps), first 20 s of OpenCV's `samples/data/vtest.avi` (Apache-2.0, OpenCV project) | 3 people at the start, about 6 for most of the clip, 8 at the busiest moment (about 15 s); 9 different people pass through, and each keeps one ID (#1 to #9) for the whole clip. Normal band, no alerts |
| `calm_corridor.mp4` | 20 s of a quiet indoor corridor (768x432, 12 fps), first 20 s of Intel's `people-detection.mp4` from github.com/intel-iot-devkit/sample-videos (CC BY 4.0, Intel Corporation) | 0-2 people, Normal band, no alerts |
| `synthetic_crowd.mp4` | drawn test shapes, used only when the pipeline is run with no video at all | not a real crowd; ignore its count |

These are small, calm scenes: the only real footage with a clear licence that could be bundled. For real dense-crowd demos use your own
clips (Pexels, Kaggle CroHD/HAJJv2); 4K and 60 fps uploads are analysed as a 720p, 15 fps copy.
