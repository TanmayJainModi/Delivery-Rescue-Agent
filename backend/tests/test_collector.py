import threading

import pytest
from sqlalchemy import func, select

from app.collector import Collector
from app.models import Ndr, TimelineEvent
from app.tms import TmsUnavailable
from app.tms.client import MAX_FAILURES


@pytest.fixture
def collector(client, sessions):
    return Collector(client, sessions)


def count(sessions, model=Ndr):
    with sessions() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_loads_everything_once(collector, sessions):
    assert collector.sync() == 120
    assert collector.sync() == 0
    assert count(sessions) == 120
    assert count(sessions, TimelineEvent) == 120


def test_repeated_full_reads_add_nothing(client, sessions):
    from datetime import timedelta
    always_full = Collector(client, sessions, full_sync_every=timedelta(0))
    assert always_full.sync() == 120
    assert always_full.sync() == 0
    assert count(sessions) == 120


def test_quick_check_finds_new_ones_with_few_requests(collector, tms):
    collector.sync()
    tms.add_ndrs(60)  # more than one page
    before = tms.requests
    assert collector.sync() == 60
    assert tms.requests - before <= 4


def test_nothing_missed_when_list_shrinks_while_reading(collector, tms, sessions):
    # Closing old ones moves the rest to earlier pages.
    tms.before_request = lambda n: tms.ndrs.pop(0) if n in (2, 3) else None
    everyone_still_open = {e["ndr_id"] for e in tms.ndrs[2:]}
    collector.sync()
    with sessions() as db:
        assert everyone_still_open <= set(db.scalars(select(Ndr.ndr_id)))


def test_interrupted_first_load_starts_again(collector, tms, sessions):
    tms.faults = ["ok", "ok"] + ["500"] * MAX_FAILURES
    with pytest.raises(TmsUnavailable):
        collector.sync()
    assert count(sessions) == 0
    assert collector.sync() == 120


def test_damaged_record_is_skipped(collector, tms, sessions, caplog):
    del tms.ndrs[5]["customer"]["phone"]
    assert collector.sync() == 119
    assert "Skipped damaged record N5" in caplog.text


def test_loop_survives_a_bad_round(collector, monkeypatch):
    stop, rounds = threading.Event(), []

    def sync():
        rounds.append(1)
        if len(rounds) == 1:
            raise RuntimeError("boom")
        stop.set()

    monkeypatch.setattr(collector, "sync", sync)
    collector.run(stop, every_seconds=0)
    assert len(rounds) == 2
