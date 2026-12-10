"""In-memory login throttle (per username + client IP).

Single-process only, which matches how CrowdPulse runs (one uvicorn worker). Behind a
load balancer with several workers, move this to Redis.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque


class LoginThrottle:
    def __init__(self, max_failures: int, window_sec: int):
        self.max_failures = max_failures
        self.window_sec = window_sec
        self._fails: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._fails[key]
        while q and now - q[0] > self.window_sec:
            q.popleft()
        return q

    def retry_after(self, key: str) -> int:
        """Seconds until another attempt is allowed (0 = allowed now)."""
        now = time.monotonic()
        q = self._prune(key, now)
        if len(q) < self.max_failures:
            return 0
        return max(1, int(self.window_sec - (now - q[0])) + 1)

    def failed(self, key: str) -> None:
        self._fails[key].append(time.monotonic())

    def succeeded(self, key: str) -> None:
        self._fails.pop(key, None)

    def reset(self) -> None:
        self._fails.clear()
