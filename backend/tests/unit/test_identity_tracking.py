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
        by_x = {round(t.bbox[0]): t.track_id for t in tr.tracks.values() if t.track_id > 0 and t.time_since_update == 0}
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
            if t.track_id > 0:  # the first sample is counted before it gets a number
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


def _walk(tr, frames, people):
    """people: list of (x, y, top, legs) per frame (list of lists). Returns labels shown per frame."""
    shown = []
    for spec in people:
        frame = np.full((H, W, 3), 200, np.uint8)
        dets = [_person(frame, x, y, top, legs) for x, y, top, legs in spec]
        shown.append(sorted(t.track_id for t in tr.update(dets, frame=frame) if t.track_id > 0))
    return shown


def test_id_is_never_given_to_a_different_person():
    # #1 walks out on the right; later a different-looking person walks in on the left.
    tr = CentroidTracker(sample_dt=0.3, max_lost=3, reid_window=10)
    seq = [[(400 + 40 * k, 150, RED, GREY)] for k in range(6)]  # leaves the frame
    seq += [[] for _ in range(3)]
    seq += [[(20 + 20 * k, 150, BLUE, GREEN)] for k in range(6)]
    shown = _walk(tr, None, seq)
    assert {i for s in shown[:6] for i in s} == {1}
    assert {i for s in shown[9:] for i in s} == {2}
    assert tr.total_people == 2


def test_lookalike_after_memory_expires_gets_a_new_number():
    # same clothes, but long after #1 left and was forgotten: a new person, so #2
    tr = CentroidTracker(sample_dt=0.3, max_lost=3, reid_window=5)
    seq = [[(400 + 40 * k, 150, RED, GREY)] for k in range(6)]
    seq += [[] for _ in range(20)]
    seq += [[(500 - 20 * k, 150, RED, GREY)] for k in range(6)]
    shown = _walk(tr, None, seq)
    assert {i for s in shown[-5:] for i in s} == {2}


def test_numbers_only_increase_with_many_comers_and_goers():
    tr = CentroidTracker(sample_dt=0.3, max_lost=2, reid_window=4)
    colours = [RED, BLUE, GREEN, (0, 200, 200), (200, 0, 200)]
    seq = []
    for p_i, c in enumerate(colours):  # five people, one after another, each crossing the frame
        seq += [[(30 + 60 * k, 100 + 30 * p_i, c, GREY)] for k in range(8)]
        seq += [[] for _ in range(6)]
    shown = _walk(tr, None, seq)
    first_seen = []
    for s in shown:
        for i in s:
            if i not in first_seen:
                first_seen.append(i)
    assert first_seen == [1, 2, 3, 4, 5]


def test_newcomer_at_the_exit_edge_is_not_given_the_leavers_id():
    # #1 (red top, grey trousers) walks out on the right. Two samples later a different
    # person (blue top, green trousers) walks in at the same edge: new number, #2.
    tr = CentroidTracker(sample_dt=0.3, max_lost=3, reid_window=30)
    seq = [[(450 + 40 * k, 150, RED, GREY)] for k in range(5)]  # last box touches the edge
    seq += [[], []]
    seq += [[(600 - 30 * k, 150, BLUE, GREEN)] for k in range(6)]
    shown = _walk(tr, None, seq)
    assert {i for s in shown[:5] for i in s} == {1}
    assert {i for s in shown[8:] for i in s} == {2}


def test_person_stepping_back_in_at_the_edge_keeps_their_id():
    tr = CentroidTracker(sample_dt=0.3, max_lost=3, reid_window=30)
    seq = [[(450 + 40 * k, 150, RED, GREY)] for k in range(5)]
    seq += [[], []]
    seq += [[(600 - 30 * k, 150, RED, GREY)] for k in range(6)]  # same person turns back
    shown = _walk(tr, None, seq)
    assert {i for s in shown for i in s} == {1}
