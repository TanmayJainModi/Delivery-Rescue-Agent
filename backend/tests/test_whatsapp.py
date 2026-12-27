"""Practice chats on WhatsApp, with a pretend Twilio."""
from urllib.parse import parse_qs, urlencode

import httpx
import pytest
from fastapi.testclient import TestClient

from app import whatsapp
from app.config import Settings
from app.main import create_app
from app.models import Conversation
from test_agent import FakeReader
from test_understand import form

URL = "https://live.test/api/whatsapp"
ME = {"From": "whatsapp:+910000000001", "To": "whatsapp:+10000000000"}


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def sent():
    return []


@pytest.fixture
def app(client, sessions, reader, sent, monkeypatch):
    def twilio(request):
        sent.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(201, json={})
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    settings = Settings(_env_file=None, demo_page=True, twilio_account_sid="ACtest", twilio_auth_token="secret")
    return create_app(settings, client, reader, whatsapp_transport=httpx.MockTransport(twilio))


@pytest.fixture
def write(app):
    web, count = TestClient(app), iter(range(1000))

    def go(text, token="secret", number=None, **extra):
        fields = {**ME, "Body": text, "MessageSid": f"SM{next(count) if number is None else number}", "MediaUrl": "", **extra}
        return web.post("/api/whatsapp", content=urlencode(fields), headers={
            "host": "live.test", "x-forwarded-proto": "https", "content-type": "application/x-www-form-urlencoded",
            "x-twilio-signature": whatsapp.signature(token, URL, list(fields.items()))})
    return go


def test_twilios_own_example_signature():
    # From Twilio's security docs
    fields = {"CallSid": "CA1234567890ABCDE", "Caller": "+14158675309", "Digits": "1234", "From": "+14158675309", "To": "+18005551212"}
    assert whatsapp.signature("12345", "https://mycompany.com/myapp.php?foo=1&bar=2",
                              list(fields.items())) == "RSOYDt4T1cUTdK1PDd93/VVr8B8="


def test_a_whole_chat_books_once(write, reader, tms, sessions):
    assert "Which day suits you" in write("hi").text
    reader.next = form(intents=["new_slot"], day="any", slot="evening")
    assert "Shall I confirm?" in write("any evening").text
    reader.next = form(intents=["yes"])
    first, repeated = write("yes", number="same"), write("yes", number="same")
    assert "Done!" in first.text and "<Message>" not in repeated.text
    with sessions() as db:
        awb = db.query(Conversation).one().awb
    assert len(tms.shipment(awb)["timeline"]) == 1


def test_only_twilio_gets_in(write, sessions):
    assert write("hi", token="guess").status_code == 403
    with sessions() as db:
        assert not db.query(Conversation).count()


def test_silent_after_stop_until_they_ask_for_a_new_parcel(write, reader):
    write("hi")
    assert "message you again" in write("STOP").text
    assert "<Message>" not in write("hello?").text
    assert "<Message>" not in write("").text
    assert "Which day suits you" in write("new").text


def test_staff_messages_are_sent_once(write, app, sessions, sent):
    write("hi")
    app.state.whatsapp.send_waiting()
    assert sent == []  # the greeting already went as the answer
    with sessions() as db:
        chat = db.query(Conversation).one()
        from app.messaging import send_to_customer
        send_to_customer(db, chat, "Fatima here, I will check.", "staff")
        db.commit()
    app.state.whatsapp.send_waiting()
    app.state.whatsapp.send_waiting()
    assert [(m["To"], m["From"], m["Body"]) for m in sent] == [(ME["From"], ME["To"], "Fatima here, I will check.")]


def test_a_slow_answer_is_sent_later(write, app, sent, monkeypatch):
    monkeypatch.setattr(whatsapp, "ANSWER_WITHIN", 0)
    assert "<Message>" not in write("hi").text
    app.state.whatsapp._pool.shutdown(wait=True)
    app.state.whatsapp.send_waiting()
    assert len(sent) == 1 and "Which day suits you" in sent[0]["Body"]


def test_voice_notes_get_a_clear_answer(write):
    write("hi")
    assert "only read text" in write("").text


def test_off_without_keys(client, sessions, monkeypatch):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    web = TestClient(create_app(Settings(_env_file=None, demo_page=True), client, FakeReader()))
    assert web.post("/api/whatsapp", content="Body=hi").status_code in (404, 405)
