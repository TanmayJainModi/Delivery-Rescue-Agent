import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.collector import Collector
from app.config import Settings
from app.contact_rules import has_opted_out, record_opt_out
from app.first_contact import FirstContact
from app.main import create_app
from app.messaging import MessageBlocked, send_to_customer
from app.models import Conversation, Message, Ndr


@pytest.fixture
def contact(client, sessions):
    Collector(client, sessions).sync()
    return FirstContact(client, sessions)


def row(sessions, ndr_id):
    with sessions() as db:
        return db.scalars(select(Ndr).where(Ndr.ndr_id == ndr_id)).one()


def messages(sessions):
    with sessions() as db:
        return db.scalars(select(Message)).all()


def test_sends_one_first_message_even_if_started_together(contact, sessions):
    pk = row(sessions, "N7").id
    with ThreadPoolExecutor(6) as pool:
        ids = set(pool.map(lambda _: contact.start(pk), range(6)))
    assert len(ids) == 1 and None not in ids
    assert len(messages(sessions)) == 1
    assert row(sessions, "N7").status == "contacted"


def test_does_not_write_if_already_fixed_elsewhere(contact, sessions, tms):
    tms.shipment("A7")["status"] = "REATTEMPT_SCHEDULED"
    assert contact.start(row(sessions, "N7").id) is None
    assert row(sessions, "N7").status == "closed" and not messages(sessions)


def test_opt_out_found_in_the_tms_covers_the_customer(contact, sessions, tms, client):
    tms.shipment("A0")["opted_out"] = True
    assert contact.start(row(sessions, "N0").id) is None
    assert contact.start(row(sessions, "N1").id) is None  # same customer, other parcel
    assert not messages(sessions)


def test_no_later_message_gets_past_a_stop(contact, sessions, client):
    chat_id = contact.start(row(sessions, "N7").id)
    with sessions() as db:
        chat = db.get_one(Conversation, chat_id)
        record_opt_out(db, client.account, chat.ndr.phone, chat.awb)
        for sender in ("agent", "staff"):
            with pytest.raises(MessageBlocked):
                send_to_customer(db, chat, "hello", sender)


def test_send_due_respects_hours(contact, sessions):
    assert contact.send_due(0, 0) == 0
    assert contact.send_due(0, 24, limit=3) == 3
    assert contact.send_due(0, 24, limit=3) == 3
    assert len(messages(sessions)) == 6


@pytest.fixture
def web(client, sessions, monkeypatch):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    from test_agent import FakeReader
    from test_understand import form
    reader = FakeReader()
    reader.next = form(intents=["new_slot"], language_written="ta")
    return TestClient(create_app(Settings(_env_file=None, demo_page=True), client, reader))


def test_chat_page_api(web):
    made = web.post("/api/demo/chats", json={"reason_code": "ADDRESS_ISSUE", "language": "ta"})
    chat = f"/api/chat/{made.json()['id']}"
    assert web.post(f"{chat}/messages", json={"text": "வணக்கம்"}).status_code == 201
    body = web.get(chat).json()
    assert [m["sender"] for m in body["messages"]] == ["agent", "customer", "agent"]
    assert body["messages"][0]["text"].startswith("வணக்கம் Priya")
    assert web.post(f"{chat}/messages", json={"text": ""}).status_code == 422
    assert web.get("/api/chat/nope").status_code == 404
    assert web.get("/api/demo/chats").status_code == 405  # no public list of chats


def test_unknown_reason_is_flagged_for_staff(web, sessions):
    chat_id = web.post("/api/demo/chats", json={"reason_code": "PARCEL_LOST"}).json()["id"]
    with sessions() as db:
        assert db.get_one(Conversation, chat_id).staff_flag


def test_stop_in_one_test_chat_does_not_block_another(web, sessions, tms, client):
    first = web.post("/api/demo/chats", json={"reason_code": "ADDRESS_ISSUE"}).json()["id"]
    with sessions() as db:
        chat = db.get_one(Conversation, first)
        chat.opted_out = True
        with pytest.raises(MessageBlocked):
            send_to_customer(db, chat, "hello")
        assert not has_opted_out(db, client.account, chat.ndr.phone)
        db.commit()
    assert web.post("/api/demo/chats", json={"reason_code": "ADDRESS_ISSUE"}).json()["id"]


def test_demo_page_is_off_by_default(client, sessions, monkeypatch):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    web = TestClient(create_app(Settings(_env_file=None), client))
    assert web.post("/api/demo/chats", json={"reason_code": "ADDRESS_ISSUE"}).status_code == 404
    assert web.post("/api/demo/break", json={"fault": "tms_down"}).status_code == 404


def test_workers_collect_and_send_by_themselves(client, sessions, monkeypatch):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    settings = Settings(_env_file=None, run_workers=True, poll_seconds=1,
                        message_start_hour=0, message_end_hour=24)
    # The first-message loop runs every 5s; make its waits short here.
    monkeypatch.setattr(FirstContact.run, "__defaults__", (0.05,))
    with TestClient(create_app(settings, client)):
        deadline = time.monotonic() + 15
        while len(messages(sessions)) < 20 and time.monotonic() < deadline:
            time.sleep(0.1)
    assert len(messages(sessions)) >= 20
    time.sleep(0.5)  # let the threads finish before the tables are removed
