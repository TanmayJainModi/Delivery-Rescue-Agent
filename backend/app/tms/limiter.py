"""Keeps us under the TMS limit of 30 requests a minute per key.

The count lives in memory, so run the app as ONE process. If that ever changes,
the client still obeys the TMS's own "slow down" (429) replies.
"""
import hashlib
import heapq
import itertools
import threading
import time
from collections import deque
from enum import IntEnum


class Priority(IntEnum):
    LIVE = 0        # a customer is waiting for a reply
    BACKGROUND = 1  # routine syncing


class RateLimiter:
    def __init__(self, limit: int = 28, background_limit: int = 20, window: float = 61.0):
        # A little under 30 per 60s, because requests can bunch up on the way there.
        # Background work stops at background_limit so live chats always have room.
        self._caps = {Priority.LIVE: limit, Priority.BACKGROUND: background_limit}
        self._window = window
        self._sent: deque[float] = deque(maxlen=limit)
        self._paused_until = 0.0
        self._waiting: list[tuple[Priority, int]] = []
        self._order = itertools.count()
        self._cond = threading.Condition()

    def acquire(self, priority: Priority) -> None:
        """Wait for a turn. Live requests go ahead of background ones."""
        with self._cond:
            ticket = (priority, next(self._order))
            heapq.heappush(self._waiting, ticket)
            try:
                while True:
                    if self._waiting[0] != ticket:
                        self._cond.wait()
                        continue
                    delay = self._delay(self._caps[priority])
                    if delay <= 0:
                        self._sent.append(time.monotonic())
                        return
                    self._cond.wait(delay)
            finally:
                self._waiting.remove(ticket)
                heapq.heapify(self._waiting)
                self._cond.notify_all()

    def pause(self, seconds: float) -> None:
        """Stop all requests for a while, because the TMS asked us to."""
        with self._cond:
            self._paused_until = max(self._paused_until, time.monotonic() + seconds)

    def _delay(self, cap: int) -> float:
        now = time.monotonic()
        delay = self._paused_until - now
        if len(self._sent) >= cap:
            delay = max(delay, self._sent[-cap] + self._window - now)
        return delay


def account_id(api_key: str) -> str:
    """A stable label for a key that is safe to store, unlike the key itself."""
    return hashlib.sha256(api_key.encode()).hexdigest()[:16]


_limiters: dict[str, RateLimiter] = {}
_limiters_lock = threading.Lock()


def limiter_for(api_key: str) -> RateLimiter:
    """Everyone using the same key shares one limiter."""
    with _limiters_lock:
        return _limiters.setdefault(account_id(api_key), RateLimiter())
