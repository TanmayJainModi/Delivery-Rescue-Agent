"""Stage 10: the two addresses the graders' program uses."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.agent import Agent
from app.config import Settings
from app.db import Base
from app.main import create_app
from app.models import Conversation, Message
from app.tms import TmsClient
from app.tms.client import MAX_FAILURES
from app.tms.limiter import RateLimiter
from fake_tms import FakeTms
from test_agent import FakeReader, MONDAY_10AM
from test_ops import SLOT
from test_understand import form

KEY = "graders-secret-key"


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def theirs():
    """The graders' TMS account. Our own is the `tms` fixture."""
    fake = FakeTms(ndr_count=6)
    for ndr in fake.ndrs:
        ndr["reason_code"] = "CUSTOMER_NOT_REACHABLE"
    return fake


@pytest.fixture
def app(client, sessions, reader, theirs, monkeypatch):
    def handler(request):
        if request.headers["Authorization"] != f"Bearer {KEY}":
            return httpx.Response(401, json={"error": {"code": "AUTH", "message": "no"}})
        return theirs(request)
    monkeypatch.setattr("app.eval_doors.TmsClient", lambda key, url: TmsClient(
        key, "https://tms.test", transport=httpx.MockTransport(handler),
        limiter=RateLimiter(limit=1000, background_limit=1000), sleep=lambda _: None))
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    monkeypatch.setattr("app.agent.Agent.now", lambda self: MONDAY_10AM)
    monkeypatch.setattr(Agent.__init__, "__defaults__", ("", lambda: MONDAY_10AM))
    return create_app(Settings(_env_file=None, eval_doors=True, ops_password="pw"), client, reader)


@pytest.fixture
def web(app):
    return TestClient(app)


def start(web, awb="A3", key=KEY):
    return web.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})


@pytest.fixture
def says(web, reader):
    def go(chat, text, **changes):
        reader.next = form(**changes)
        answer = web.post(f"/api/eval/conversations/{chat}/messages", json={"text": text})
        assert answer.status_code == 200 and list(answer.json()) == ["messages"]
        assert all(list(m) == ["text"] for m in answer.json()["messages"])
        return [m["text"] for m in answer.json()["messages"]]
    return go


def test_a_whole_chat_lands_in_the_graders_account_once(web, says, theirs, tms):
    first = start(web)
    assert first.status_code == 200 and set(first.json()) == {"conversation_id", "messages"}
    assert [set(m) for m in first.json()["messages"]] == [{"text"}]
    chat = first.json()["conversation_id"]
    assert "Shall I confirm?" in says(chat, "tomorrow evening", **SLOT)[0]
    theirs.faults = ["ok", "lost_timeout", "lost_500"]  # saved, but we don't hear back
    assert says(chat, "yes")[0].startswith("Done!")
    # Already saved by the time we answered
    assert theirs.shipment("A3")["timeline"] == ["reattempt"]
    assert theirs.shipment("A3")["next_attempt"] == {"date": "2026-12-29", "slot": "evening"}
    assert tms.requests == 0  # nothing went to our own account


def test_off_by_default(client, sessions, reader, monkeypatch):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    web = TestClient(create_app(Settings(_env_file=None), client, reader))
    assert start(web).status_code in (404, 405)


def test_asking_twice_gives_the_same_chat_until_the_customer_writes(web, says, sessions):
    with ThreadPoolExecutor(4) as pool:
        answers = [r.json() for r in pool.map(lambda _: start(web), range(4))]
    assert all(a == answers[0] for a in answers) and len(answers[0]["messages"]) == 1
    old = answers[0]["conversation_id"]
    says(old, "tomorrow evening", **SLOT)
    fresh = start(web).json()
    assert fresh["conversation_id"] != old and fresh["messages"] == answers[0]["messages"]
    # A new test must not confirm the plan from the old one
    assert "Done!" not in says(fresh["conversation_id"], "yes")[0]


def test_old_and_new_chat_cannot_both_book(web, says, theirs):
    old = start(web).json()["conversation_id"]
    says(old, "tomorrow evening", **SLOT)
    new = start(web).json()["conversation_id"]
    says(new, "tomorrow evening", **SLOT), says(new, "yes")
    assert "Done!" not in says(old, "yes")[0]
    assert theirs.shipment("A3")["timeline"] == ["reattempt"]


def test_stop_covers_one_parcel_and_silences_it(web, says, theirs):
    # N0 and N1 have the same phone number, like every test parcel in the real sandbox
    one, other = (start(web, awb).json()["conversation_id"] for awb in ("A0", "A1"))
    assert len(says(one, "STOP")) == 1 and theirs.shipment("A0")["opted_out"]
    assert says(one, "hello?") == []
    assert "Shall I confirm?" in says(other, "tomorrow evening", **SLOT)[0]
    assert start(web, "A0").json()["messages"] == []


@pytest.mark.parametrize("body, status", [
    ({"awb": "A3", "tms_api_key": "wrong"}, 401), ({"awb": "nope", "tms_api_key": KEY}, 404),
    ({"awb": "A3"}, 422), ({"awb": "A3", "tms_api_key": "a\nb"}, 422), ({"awb": "A3", "tms_api_key": "é"}, 422)])
def test_bad_starts(web, body, status):
    assert web.post("/api/eval/conversations", json=body).status_code == status


def test_finished_parcel_and_tms_down(web, theirs):
    theirs.shipment("A3")["status"] = "DELIVERED"
    assert start(web).status_code == 409
    theirs.faults = ["500"] * MAX_FAILURES
    assert start(web, "A2").status_code == 503
    assert start(web, "A2").status_code == 200


def test_messages_only_reach_test_chats(web, client, sessions):
    assert web.post("/api/eval/conversations/nope/messages", json={"text": "hi"}).status_code == 404
    chat = start(web).json()["conversation_id"]
    with sessions() as db:
        db.get_one(Conversation, chat).no_reminders = False
        db.commit()
    assert web.post(f"/api/eval/conversations/{chat}/messages", json={"text": "hi"}).status_code == 404


def test_key_is_never_stored_or_logged(web, says, theirs, sessions, caplog):
    caplog.set_level(logging.DEBUG)
    theirs.faults = ["500", "429"]
    says(start(web).json()["conversation_id"], "STOP")
    start(web, key="wrong-secret")
    assert KEY not in caplog.text and "wrong-secret" not in caplog.text
    with sessions() as db:
        saved = [str(db.execute(table.select()).all()) for table in Base.metadata.sorted_tables]
    assert "STOP" in str(saved) and KEY not in str(saved)


def test_staff_fix_goes_to_the_graders_account(web, theirs, tms):
    chat = start(web).json()["conversation_id"]
    web.post("/api/ops/login", json={"name": "Ritu", "password": "pw"})
    assert web.post(f"/api/ops/chats/{chat}/take").status_code == 200
    fixed = web.post(f"/api/ops/chats/{chat}/fix/slot", json={"date": "2026-12-29", "slot": "morning"})
    assert fixed.status_code == 200 and theirs.shipment("A3")["timeline"] == ["reattempt"]
    assert tms.requests == 0


def test_after_a_restart_the_chat_must_be_started_again(web, client, sessions, reader, monkeypatch):
    chat = start(web).json()["conversation_id"]
    again = TestClient(create_app(Settings(_env_file=None, eval_doors=True, ops_password="pw"), client, reader))
    write = f"/api/eval/conversations/{chat}/messages"
    assert again.post(write, json={"text": "hi"}).status_code == 409
    again.post("/api/ops/login", json={"name": "Ritu", "password": "pw"})
    assert again.post(f"/api/ops/chats/{chat}/take").status_code == 409
    assert again.get(f"/api/ops/chats/{chat}").status_code == 200
    assert start(again).json()["conversation_id"] == chat
    assert again.post(write, json={"text": "hi"}).status_code == 200


def test_unfinished_update_is_retried_on_the_right_account(app, web, says, theirs, monkeypatch):
    chat = start(web).json()["conversation_id"]
    says(chat, "tomorrow evening", **SLOT)
    theirs.faults = ["ok"] + ["500"] * (MAX_FAILURES + 1)
    assert "Done!" not in says(chat, "yes")[0]
    with TestClient(app):  # starts the background work
        for _ in range(100):
            if theirs.shipment("A3")["timeline"]:
                break
            threading.Event().wait(0.05)
    assert theirs.shipment("A3")["timeline"] == ["reattempt"]


def test_background_worker_does_not_take_a_test_chat(web, sessions):
    start(web)
    with sessions() as db:
        chat = db.scalars(select(Conversation)).one()
        assert chat.is_test and chat.no_reminders and chat.ndr.status == "contacted"
        assert db.scalar(select(func.count(Message.id))) == 1


@pytest.mark.parametrize("home", ["https://challenge.test", "https://ours.test"])
def test_keys_from_both_tms_systems_work(client, sessions, reader, theirs, monkeypatch, home):
    """The two systems refuse each other's keys. The booking must land where the key was made."""
    def handler(request):
        if not str(request.url).startswith(home):
            return httpx.Response(401, json={"error": {"code": "AUTH", "message": "no"}})
        return theirs(request)
    monkeypatch.setattr("app.eval_doors.TmsClient", lambda key, url: TmsClient(
        key, url, transport=httpx.MockTransport(handler),
        limiter=RateLimiter(limit=1000, background_limit=1000), sleep=lambda _: None))
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    monkeypatch.setattr(Agent.__init__, "__defaults__", ("", lambda: MONDAY_10AM))
    web = TestClient(create_app(Settings(_env_file=None, eval_doors=True, tms_base_url="https://ours.test",
                                         eval_tms_url="https://challenge.test"), client, reader))
    chat = start(web).json()["conversation_id"]
    reader.next = form(intents=["new_slot"], day="tomorrow", slot="evening")
    web.post(f"/api/eval/conversations/{chat}/messages", json={"text": "tomorrow evening"})
    reader.next = form(intents=["yes"])
    assert "Done" in web.post(f"/api/eval/conversations/{chat}/messages", json={"text": "yes"}).json()["messages"][0]["text"]
    assert theirs.shipment("A3")["next_attempt"]["slot"] == "evening"
    assert start(web, awb="A4").status_code == 200
