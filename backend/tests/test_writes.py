from concurrent.futures import ThreadPoolExecutor

import pytest

from app.tms import DecisionConflict, TmsRejected, TmsUnavailable, TmsWriter, WriteNotConfirmed
from app.tms.client import MAX_FAILURES

BOOKING = ("d1", "A1", "2026-12-28", "evening")


@pytest.mark.parametrize("fault", ["lost_timeout", "lost_500", "garbled"])
def test_lost_reply_still_books_once(writer, tms, fault):
    tms.faults = [fault, fault]
    writer.schedule_reattempt(*BOOKING)
    assert tms.shipment("A1")["timeline"] == ["reattempt"]
    assert len(tms.keys) == 3 and len(set(tms.keys)) == 1


def test_every_reply_lost_then_found_by_looking_up(writer, tms):
    tms.faults = ["lost_timeout"] * MAX_FAILURES
    assert writer.schedule_reattempt(*BOOKING)["next_attempt"]["slot"] == "evening"
    assert tms.shipment("A1")["timeline"] == ["reattempt"]


def test_finishes_after_restart_with_the_same_key(writer, client, sessions, tms):
    # Saved by the TMS, but every reply and the look-up fail; then the app restarts.
    tms.faults = ["lost_timeout"] * MAX_FAILURES + ["500"] * MAX_FAILURES
    with pytest.raises(TmsUnavailable):
        writer.schedule_reattempt(*BOOKING)
    restarted = TmsWriter(client, sessions)
    assert restarted.resume_pending() == 0
    assert tms.shipment("A1")["timeline"] == ["reattempt"]
    assert len(set(tms.keys)) == 1


def test_repeating_a_finished_decision_sends_nothing(writer, tms):
    first = writer.schedule_reattempt(*BOOKING)
    sent = tms.requests
    assert writer.schedule_reattempt(*BOOKING) == first
    assert tms.requests == sent


def test_same_decision_at_the_same_time_books_once(writer, tms):
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: writer.schedule_reattempt(*BOOKING), range(8)))
    assert tms.shipment("A1")["timeline"] == ["reattempt"]


def test_changed_details_need_a_new_decision(writer, tms):
    writer.schedule_reattempt(*BOOKING)
    with pytest.raises(DecisionConflict):
        writer.schedule_reattempt("d1", "A1", "2026-12-28", "morning")
    assert tms.shipment("A1")["next_attempt"]["slot"] == "evening"


def test_rejection_is_remembered(writer, tms):
    for _ in range(2):
        with pytest.raises(TmsRejected) as caught:
            writer.schedule_reattempt("d2", "A1", "2026-12-27", "evening")
        assert caught.value.code == "SUNDAY"
    assert tms.requests == 1


def test_wrong_reply_is_flagged_not_trusted(writer, tms, monkeypatch):
    monkeypatch.setattr(writer._client, "send_write", lambda *a: tms.shipment("A1"))
    with pytest.raises(WriteNotConfirmed):
        writer.schedule_reattempt(*BOOKING)


def test_all_other_actions(writer, tms):
    writer.update_address("a", "A2", "Flat 302", "SBI ATM", "Pune", "411021")
    writer.switch_to_prepaid("p", "A2")
    writer.confirm_rto("r", "A3", "not ordered")
    writer.opt_out("o", "A4")
    assert tms.shipment("A2")["timeline"] == ["address", "payment-mode"]
    assert tms.shipment("A3")["status"] == "RTO_CONFIRMED"
    assert tms.shipment("A4")["opted_out"] is True
