"""Live progress of the video analysis that is running now (for the upload page's bar).

The analysis runs in a worker thread while the API keeps answering, so the page can poll
``GET /api/v1/pipeline/progress`` once a second and show real progress and time left.
"""

from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_state: dict = {"active": False}


def start(filename: str) -> None:
    with _lock:
        _state.clear()
        _state.update(active=True, filename=filename, stage="preparing", done=0, total=0,
                      started=time.time(), stage_started=time.time())


def stage(name: str, total: int = 0) -> None:
    with _lock:
        if not _state.get("active"):
            return
        _state.update(stage=name, done=0, total=int(total), stage_started=time.time())


def step(done: int) -> None:
    with _lock:
        if _state.get("active"):
            _state["done"] = int(done)


def finish() -> None:
    with _lock:
        _state["active"] = False
        _state["stage"] = "done"


def snapshot() -> dict:
    with _lock:
        s = dict(_state)
    if not s.get("active"):
        return {"active": False}
    now = time.time()
    elapsed = now - s.get("started", now)
    done, total = s.get("done", 0), s.get("total", 0)
    eta = None
    if total > 0 and done >= 3:
        per = (now - s.get("stage_started", now)) / done
        eta = round(per * (total - done) + 2.0, 1)  # + a little for scoring and the video file
    return {
        "active": True,
        "filename": s.get("filename"),
        "stage": s.get("stage"),
        "done": done,
        "total": total,
        "percent": round(100.0 * done / total, 1) if total else None,
        "elapsed_s": round(elapsed, 1),
        "eta_s": eta,
    }
