"""Checks our TMS code against the real sandbox, using a new throwaway account.

    python scripts/check_tms.py writes   # about 10 seconds
    python scripts/check_tms.py pages    # about 1 minute, because of the rate limit
    python scripts/check_tms.py collect  # about 1 minute: load all, then spot a new one
"""
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.collector import Collector  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import make_session_factory  # noqa: E402
from app.tms import Priority, TmsClient, TmsWriter  # noqa: E402


class LoseReplies(httpx.HTTPTransport):
    """Really sends each write, then throws away the first reply for each key."""

    def __init__(self):
        super().__init__()
        self.lost: set[str] = set()

    def handle_request(self, request):
        response = super().handle_request(request)
        key = request.headers.get("Idempotency-Key")
        if key and response.status_code == 200 and key not in self.lost:
            self.lost.add(key)
            response.close()
            raise httpx.ReadTimeout("reply lost on purpose", request=request)
        return response


def new_account() -> str:
    for _ in range(5):
        r = httpx.post(f"{settings.tms_base_url}/v1/sandbox/tenants",
                       json={"name": "ndr-rescue-check"}, timeout=20)
        if r.is_success:
            return r.json()["api_key"]
        time.sleep(1)
    r.raise_for_status()


def check_pages() -> None:
    start = time.monotonic()
    client = TmsClient(new_account(), settings.tms_base_url)
    # Nobody else uses this account, so read at full speed.
    ids = [e["ndr_id"] for page in client.iter_ndr_pages(priority=Priority.LIVE) for e in page]
    print(f"Read {len(ids)} failed deliveries, {len(set(ids))} unique, "
          f"in {time.monotonic() - start:.0f}s")
    assert len(ids) == len(set(ids)) == 2000


def check_collect() -> None:
    key = new_account()
    client = TmsClient(key, settings.tms_base_url)
    with tempfile.TemporaryDirectory() as folder:
        sessions = make_session_factory(f"sqlite:///{(Path(folder) / 'check.db').as_posix()}")
        collector = Collector(client, sessions)
        start = time.monotonic()
        loaded = collector.sync(Priority.LIVE)
        print(f"First load: {loaded} in {time.monotonic() - start:.0f}s")
        for _ in range(5):
            r = httpx.post(f"{settings.tms_base_url}/v1/sandbox/ndr", timeout=20,
                           headers={"Authorization": f"Bearer {key}"},
                           json={"reason_code": "ADDRESS_ISSUE", "language": "ta"})
            if r.is_success:
                break
        r.raise_for_status()
        start = time.monotonic()
        found = collector.sync(Priority.LIVE)
        print(f"After one new failure: {found} new, found in {time.monotonic() - start:.1f}s")
        again = collector.sync(Priority.LIVE)
        print(f"Checking again: {again} new")
        sessions.kw["bind"].dispose()
    assert (loaded, found, again) == (2000, 1, 0)


def check_writes() -> None:
    transport = LoseReplies()
    client = TmsClient(new_account(), settings.tms_base_url, transport=transport)
    awbs = [e["awb"] for e in next(client.iter_ndr_pages())[:4]]
    ist = timezone(timedelta(hours=5, minutes=30))
    day = datetime.now(ist).date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)

    with tempfile.TemporaryDirectory() as folder:
        sessions = make_session_factory(f"sqlite:///{(Path(folder) / 'check.db').as_posix()}")
        writer = TmsWriter(client, sessions)
        writer.update_address("1", awbs[0], "Flat 1, Test House", "Test ATM", "Pune", "411021")
        writer.schedule_reattempt("2", awbs[0], day.isoformat(), "evening")
        writer.switch_to_prepaid("3", awbs[1])
        writer.confirm_rto("4", awbs[2], "not ordered")
        writer.opt_out("5", awbs[3])
        sessions.kw["bind"].dispose()

    assert len(transport.lost) == 5
    for awb, expected in zip(awbs, (2, 1, 1, 1)):
        events = [t["event"] for t in client.get_shipment(awb)["timeline"]]
        print(awb, events)
        assert len(events) == expected + 1  # plus the original failed delivery
    print("All 5 replies were lost once; each change was saved exactly once")


if __name__ == "__main__":
    {"pages": check_pages, "collect": check_collect, "writes": check_writes}[sys.argv[1]]()
