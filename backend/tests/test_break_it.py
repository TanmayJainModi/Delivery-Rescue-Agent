"""The "Try to break it" page must show what really happened, with a pretend TMS here."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from test_agent import FakeReader
from test_understand import form


@pytest.fixture
def web(client, sessions, tms, monkeypatch):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    reader = FakeReader()
    reader.next = form(intents=["new_slot"], day="any", slot="evening")
    settings = Settings(_env_file=None, demo_page=True, tms_api_key="secret-key", tms_base_url="https://tms.test")
    return TestClient(create_app(settings, client, reader, httpx.MockTransport(tms)))


@pytest.mark.parametrize("fault,sent", [("lost_reply", 2), ("double_yes", 1), ("tms_down", 4)])
def test_one_booking_whatever_goes_wrong(web, tms, fault, sent):
    result = web.post("/api/demo/break", json={"fault": fault}).json()
    assert result["bookings"] == 1 and result["booked"]["slot"] == "evening"
    assert len(result["attempts"]) == sent and len({a["request_number"] for a in result["attempts"]}) == 1
    assert "Done!" in " ".join(result["talk"][1]["agent"])
    assert len(tms.shipment(result["awb"])["timeline"]) == 1


def test_only_known_faults(web):
    assert web.post("/api/demo/break", json={"fault": "delete_everything"}).status_code == 422
