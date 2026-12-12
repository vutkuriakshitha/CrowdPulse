"""Standing people in a dense crowd vs. fixed objects, part-boxes and weak blips."""

import numpy as np

from app.ai.perception.detector import Detection
from app.ai.perception.static_filter import suppress_static_detections
from app.ai.perception.tracker import CentroidTracker, _is_part_of

H, W = 360, 640


def _det(box, conf):
    return Detection(bbox=list(map(float, box)), confidence=conf)


def _frames(alive: bool, n=30, seed=0):
    """A grey frame with a textured 'object' at a fixed spot; if alive, its pixels move."""
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 255, (100, 40), dtype=np.uint8)
    out = []
    for k in range(n):
        f = np.full((H, W, 3), 120, np.uint8)
        tex = np.roll(base, k * 7, axis=0) if alive else base
        f[100:200, 300:340] = tex[..., None]
        out.append(f)
    return out


def _run(alive: bool):
    from app.ai.perception.static_filter import frame_patches
    frames = _frames(alive)
    dets = [[_det([300, 100, 340, 200], 0.4)] for _ in frames]
    patches = [frame_patches(f, d) for f, d in zip(frames, dets)]
    return suppress_static_detections(dets, patches=patches)


def test_frozen_pole_is_still_removed():
    _, removed = _run(alive=False)
    assert removed == 30


def test_person_standing_still_in_crowd_is_kept():
    # same spot, mediocre confidence (half hidden), but the pixels keep changing
    _, removed = _run(alive=True)
    assert removed == 0


def test_head_box_inside_body_box_is_a_part():
    body = [402, 183, 427, 238]
    head = [409, 171, 426, 202]
    assert _is_part_of(head, body)
    other_person = [420, 150, 450, 240]  # someone beside, as tall: not a part
    assert not _is_part_of(other_person, body)


def test_weak_blip_never_gets_an_id():
    tr = CentroidTracker(min_hits=2)
    for k in range(10):
        tr.update([_det([500, 300, 512, 320], 0.24), _det([100 + 5 * k, 100, 140 + 5 * k, 200], 0.8)])
    ids = {t.track_id for t in tr.tracks.values() if t.confirmed and t.track_id > 0}
    assert ids == {1}
