import threading
import time

from app.tms.limiter import Priority, RateLimiter, limiter_for


def test_never_exceeds_limit_in_any_window():
    limiter = RateLimiter(limit=5, background_limit=5, window=0.3)
    times = []

    def work():
        limiter.acquire(Priority.LIVE)
        times.append(time.monotonic())

    threads = [threading.Thread(target=work) for _ in range(15)]
    [t.start() for t in threads]
    [t.join(5) for t in threads]
    times.sort()
    assert len(times) == 15
    # 15 requests at 5 per 0.3s need at least two full waits
    assert times[-1] - times[0] >= 0.55


def test_background_leaves_room_for_live():
    limiter = RateLimiter(limit=3, background_limit=2, window=0.5)
    limiter.acquire(Priority.BACKGROUND)
    limiter.acquire(Priority.BACKGROUND)
    start = time.monotonic()
    limiter.acquire(Priority.LIVE)
    assert time.monotonic() - start < 0.2


def test_live_goes_ahead_of_waiting_background():
    limiter = RateLimiter(limit=1, background_limit=1, window=0.3)
    limiter.acquire(Priority.LIVE)
    order = []

    def work(priority):
        limiter.acquire(priority)
        order.append(priority)

    background = threading.Thread(target=work, args=(Priority.BACKGROUND,))
    background.start()
    time.sleep(0.05)
    live = threading.Thread(target=work, args=(Priority.LIVE,))
    live.start()
    background.join(5)
    live.join(5)
    assert order == [Priority.LIVE, Priority.BACKGROUND]


def test_same_key_shares_a_limiter():
    assert limiter_for("a") is limiter_for("a")
    assert limiter_for("a") is not limiter_for("b")
