"""Voice calls on the website, with a pretend speech service."""
import base64
import json
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import voice
from app.config import Settings
from app.main import create_app
from app.models import Conversation, utc_now
from test_agent import FakeReader
from test_understand import form


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def speech():
    """What the customer "says" is the audio itself. Remembers what was spoken aloud."""
    class Fake:
        spoken, broken = [], False

        def __call__(self, request):
            if self.broken:
                return httpx.Response(400)
            if request.url.path == "/speech-to-text":
                said = request.content.split(b"\r\n\r\n")
                return httpx.Response(200, json={"transcript": next(
                    p.split(b"\r\n--")[0].decode() for h, p in zip(said, said[1:]) if b'name="file"' in h)})
            self.spoken.append(json.loads(request.content)["text"])
            return httpx.Response(200, json={"audios": [base64.b64encode(b"sound").decode()]})
    fake = Fake()
    fake.spoken = []
    return fake


def make(client, sessions, reader, speech, monkeypatch, **changes):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    monkeypatch.setattr("app.voice.time.sleep", lambda _: None)
    settings = Settings(_env_file=None, **{"demo_page": True, "voice_calls": True, "sarvam_api_key": "key", **changes})
    return TestClient(create_app(settings, client, reader, speech_transport=httpx.MockTransport(speech)))


@pytest.fixture
def web(client, sessions, reader, speech, monkeypatch):
    return make(client, sessions, reader, speech, monkeypatch)


def start(web, reason="CUSTOMER_NOT_REACHABLE", language="en", name="Zubaida Khan"):
    return web.post("/api/demo/chats", json={"reason_code": reason, "language": language, "customer_name": name}).json()["id"]


def answer(web, chat):
    assert web.post(f"/api/voice/{chat}/ring").status_code == 200
    assert web.get(f"/api/chat/{chat}").json()["ringing"]
    return web.post(f"/api/voice/{chat}/answer").json()


def say(web, chat, call, words):
    return web.post(f"/api/voice/{chat}/say?call={call}", content=words.encode(), headers={"content-type": "audio/webm"})


def pick_up(web, chat):
    """Answers, and says it is them."""
    return say(web, chat, answer(web, chat)["call"], "yes, speaking").json()


def test_a_whole_call_books_once_and_ends(web, reader, tms, sessions, speech):
    chat = start(web)
    who = answer(web, chat)
    assert "automated assistant" in who["text"] and "speaking with Zubaida?" in who["text"]
    assert "order" not in who["text"] and "Wakefit" not in who["text"]  # nothing before they confirm
    first = say(web, chat, who["call"], "Yes, this is Zubaida.").json()
    assert "Which day" in first["text"] and first["audio"] and not first["ended"]
    reader.next = form(intents=["new_slot"], day="any", slot="evening")
    plan = say(web, chat, first["call"], "any evening").json()
    assert plan["heard"] == "any evening" and "Shall I confirm" in plan["text"] and "DLV" not in plan["text"]
    reader.next = form(intents=["yes"])
    done = say(web, chat, first["call"], "yes").json()
    assert "Done" in done["text"] and done["ended"]
    assert say(web, chat, first["call"], "yes").status_code == 409
    with sessions() as db:
        assert len(tms.shipment(db.get(Conversation, chat).awb)["timeline"]) == 1
    texts = [m["text"] for m in web.get(f"/api/chat/{chat}").json()["messages"]]
    assert "any evening" in texts and "yes" in texts
    assert not any("Khan" in s or "DLV" in s for s in speech.spoken)
    assert web.post(f"/api/voice/{chat}/ring").status_code == 409  # nothing left to call about


def test_an_address_is_asked_for_in_the_chat(web):
    first = pick_up(web, start(web, "ADDRESS_ISSUE"))
    assert first["ended"] and "in the chat" in first["text"]


def test_a_saved_address_is_never_spoken(web, reader, sessions, speech):
    chat = start(web)
    call = pick_up(web, chat)["call"]
    with sessions() as db:
        line = db.get(Conversation, chat).ndr.address["line1"]
    reader.next = form(intents=["question"], questions=["address_on_file"])
    reply = say(web, chat, call, "which address do you have?").json()
    assert line in web.get(f"/api/chat/{chat}").json()["messages"][-1]["text"]
    assert reply["ended"] and not any(line in s for s in speech.spoken)


def test_stop_on_the_phone_stops_everything(web, tms, sessions):
    chat = start(web)
    call = answer(web, chat)["call"]
    assert say(web, chat, call, "STOP").json()["ended"]
    with sessions() as db:
        assert db.get(Conversation, chat).opted_out
    assert web.post(f"/api/voice/{chat}/ring").status_code == 409


def test_silence_is_asked_once_then_moves_to_the_chat(web):
    chat = start(web)
    call = answer(web, chat)["call"]
    assert not say(web, chat, call, "").json()["ended"]
    assert say(web, chat, call, "").json()["ended"]


def test_a_broken_voice_still_shows_the_words(web, speech):
    chat = start(web)
    speech.broken = True
    first = answer(web, chat)
    assert first["audio"] is None and "Zubaida" in first["text"]


def test_romanised_chats_are_spoken_in_the_real_script(web):
    assert "नमस्ते" in answer(web, start(web, language="hinglish"))["text"]


def test_an_old_or_declined_ring_cannot_be_answered(web, sessions):
    chat = start(web)
    web.post(f"/api/voice/{chat}/ring")
    web.post(f"/api/voice/{chat}/decline")
    assert web.post(f"/api/voice/{chat}/answer").status_code == 409
    web.post(f"/api/voice/{chat}/ring")
    with sessions() as db:
        db.get(Conversation, chat).called_at = utc_now() - timedelta(minutes=2)
        db.commit()
    assert not web.get(f"/api/chat/{chat}").json()["ringing"]
    assert web.post(f"/api/voice/{chat}/answer").status_code == 409


def test_limits(client, sessions, reader, speech, monkeypatch):
    web = make(client, sessions, reader, speech, monkeypatch, voice_calls_per_day=1)
    answer(web, start(web))
    chat = start(web)
    web.post(f"/api/voice/{chat}/ring")
    assert web.post(f"/api/voice/{chat}/answer").status_code == 429
    monkeypatch.setattr(voice, "MAX_AUDIO", 3)
    assert say(web, chat, "x", "too long").status_code == 413


@pytest.mark.parametrize("changes", [{"voice_calls": False}, {"sarvam_api_key": ""}])
def test_off(client, sessions, reader, speech, monkeypatch, changes):
    web = make(client, sessions, reader, speech, monkeypatch, **changes)
    chat = start(web)
    assert web.post(f"/api/voice/{chat}/ring").status_code in (404, 405)
    assert not web.get(f"/api/chat/{chat}").json()["voice"]


def test_only_the_practice_page_can_ring_by_hand(client, sessions, reader, speech, monkeypatch):
    chat = start(make(client, sessions, reader, speech, monkeypatch))
    real = make(client, sessions, reader, speech, monkeypatch, demo_page=False)
    assert real.post(f"/api/voice/{chat}/ring").status_code in (404, 405)


@pytest.mark.parametrize("text,language,spoken", [
    ("Done! Parcel DLVS123 will be delivered on Monday.", "en", "Done! Your parcel will be delivered on Monday."),
    ("हम पार्सल DLVS123 की डिलीवरी कल करेंगे।", "hi", "हम पार्सल की डिलीवरी कल करेंगे।"),
    ("Which time: morning / evening?\n\nOkay?", "en", "Which time: morning, evening? Okay?"),
    ("Pay here: https://pay.example/DLVS1", "en", "Pay here: the link is in your chat")])
def test_speakable(text, language, spoken):
    assert voice.speakable(text, language) == spoken


@pytest.mark.parametrize("words", ["No, wrong number", "I'm her brother"])
def test_someone_else_hears_nothing_about_the_order(web, sessions, speech, words):
    chat = start(web)
    reply = say(web, chat, answer(web, chat)["call"], words).json()
    assert reply["ended"] and "ask Zubaida" in reply["text"]
    assert not any("order" in s or "Wakefit" in s for s in speech.spoken)
    with sessions() as db:
        assert db.get(Conversation, chat).staff_flag == "Someone else answered our call"


def test_an_unclear_answer_is_asked_once_more(web):
    chat = start(web)
    call = answer(web, chat)["call"]
    assert "yes or no" in say(web, chat, call, "hello? hello?").json()["text"]
    assert say(web, chat, call, "what's the weather").json()["ended"]


def test_stop_calling_counts_before_we_know_who_it_is(web, reader, sessions):
    chat = start(web)
    call = answer(web, chat)["call"]
    reader.next = form(intents=["opt_out"])
    assert say(web, chat, call, "Stop calling me.").json()["ended"]
    with sessions() as db:
        assert db.get(Conversation, chat).opted_out


@pytest.mark.parametrize("words,them", [
    ("Yes.", True), ("Yeah, speaking.", True), ("Speaking", True), ("हाँ, बोल रही हूँ।", True), ("जी", True), ("ஆமா, நான்தான்.", True),
    ("Ananya here", True), ("No.", False), ("नहीं, गलत नंबर है।", False), ("இல்ல, தப்பான நம்பர்.", False), ("I'm her husband", False),
    ("Hello?", None), ("who is this", None)])
def test_is_customer(words, them):
    assert voice.is_customer(words, "Ananya") is them
