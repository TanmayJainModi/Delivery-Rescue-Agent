import logging

import httpx
import pytest

from app.tms import TmsAuthError, TmsClient, TmsRejected, TmsUnavailable
from app.tms.client import MAX_FAILURES


def test_reads_every_page_despite_errors(client, tms):
    tms.faults = ["500", "ok", "500", "500", "ok", "garbled"]
    ids = [e["ndr_id"] for page in client.iter_ndr_pages() for e in page]
    assert sorted(ids) == sorted(f"N{i}" for i in range(120))


def test_obeys_slow_down(client, tms, monkeypatch):
    pauses = []
    monkeypatch.setattr(client._limiter, "pause", pauses.append)
    tms.faults = ["429"]
    assert client.get_shipment("A1")["awb"] == "A1"
    assert pauses == [1.0]


def test_gives_up_after_limit(client, tms):
    tms.faults = ["500"] * 50
    with pytest.raises(TmsUnavailable):
        client.get_shipment("A1")
    assert tms.requests == MAX_FAILURES


def test_does_not_retry_a_real_rejection(client, tms):
    with pytest.raises(TmsRejected) as caught:
        client.send_write("A1", "reattempt", {"date": "2026-12-27", "slot": "evening"}, "k")
    assert caught.value.code == "SUNDAY"
    assert tms.requests == 1


def test_bad_key_is_not_retried():
    client = TmsClient("bad", "https://tms.test",
                       transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    with pytest.raises(TmsAuthError):
        client.get_shipment("A1")


def test_write_without_key_is_refused(client, tms):
    with pytest.raises(ValueError):
        client.send_write("A1", "opt_out", {}, "")
    assert tms.requests == 0


def test_logs_hold_nothing_private(client, tms, writer, caplog):
    caplog.set_level(logging.DEBUG)
    tms.faults = ["500", "lost_timeout"]
    writer.update_address("d", "A1", "Flat 302", "SBI ATM", "Pune", "411021")
    assert "retrying" in caplog.text
    for private in ("secret-key", "Flat 302", "SBI ATM", "411021"):
        assert private not in caplog.text
