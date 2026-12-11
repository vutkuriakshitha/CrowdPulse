"""One ID per person: crossings, occlusions, and gap-free labels."""

import numpy as np

from app.ai.perception.detector import Detection
from app.ai.perception.tracker import CentroidTracker

W, H = 640, 360


def _person(frame, x, y, top, legs, w=30, h=80):
    frame[y + int(0.1 * h): y + int(0.45 * h), x: x + w] = top
    frame[y + int(0.45 * h): y + h, x: x + w] = legs
    return Detection(bbox=[x, y, x + w, y + h], confidence=0.8)


RED, BLUE, GREEN, GREY = (40, 40, 200), (200, 60, 30), (40, 160, 40), (90, 90, 90)


def test_two_people_crossing_keep_their_ids():
    tr = CentroidTracker(sample_dt=0.3)
    ids_a, ids_b = [], []
    for k in range(16):
        frame = np.full((H, W, 3), 200, np.uint8)
        xa, xb = 100 + 25 * k, 500 - 25 * k  # walk towards each other and pass
        da = _person(frame, xa, 150, RED, GREY)
        db = _person(frame, xb, 158, BLUE, GREEN)
        tr.update([da, db], frame=frame)
        if xa == xb:
            continue  # the moment they overlap exactly; x cannot tell them apart
        by_x = {round(t.bbox[0]): t.track_id for t in tr.tracks.values() if t.confirmed and t.time_since_update == 0}
        if xa in by_x:
            ids_a.append(by_x[xa])
        if xb in by_x:
            ids_b.append(by_x[xb])
    assert len(set(ids_a)) == 1 and len(set(ids_b)) == 1
    assert ids_a[0] != ids_b[0]
    assert tr.total_people == 2


def test_person_hidden_for_a_while_gets_the_same_id_back():
    tr = CentroidTracker(sample_dt=0.3, max_lost=3, reid_window=40)
    seen = []
    for k in range(30):
        frame = np.full((H, W, 3), 200, np.uint8)
        x = 60 + 15 * k
        dets = [] if 8 <= k < 20 else [_person(frame, x, 150, RED, BLUE)]  # behind a pillar
        for t in tr.update(dets, frame=frame):
            seen.append(t.track_id)
    assert set(seen) == {1}
    assert tr.total_people == 1


def test_labels_have_no_gaps_even_with_one_frame_noise():
    tr = CentroidTracker(sample_dt=0.3)
    labels = set()
    for k in range(12):
        frame = np.full((H, W, 3), 200, np.uint8)
        dets = [_person(frame, 100 + 10 * k, 150, RED, GREY), _person(frame, 400, 100 + 5 * k, BLUE, GREEN)]
        if k % 3 == 1:  # a one-frame false positive somewhere else
            dets.append(_person(frame, 300 + 40 * (k % 2), 250, GREEN, GREEN))
        shown = {t.track_id for t in tr.update(dets, frame=frame)}
        if k >= 2:  # the first samples accept every box unseen; see test below
            labels |= shown
    assert labels == {1, 2}
    assert tr.total_people == 2


def test_noise_in_the_first_sample_does_not_inflate_the_total():
    tr = CentroidTracker(sample_dt=0.3)
    for k in range(10):
        frame = np.full((H, W, 3), 200, np.uint8)
        dets = [_person(frame, 100 + 10 * k, 150, RED, GREY)]
        if k == 0:
            dets.append(_person(frame, 400, 100, GREEN, GREEN))  # flicker on the first frame
        tr.update(dets, frame=frame)
    assert tr.total_people == 1
