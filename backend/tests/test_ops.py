"""Stage 9: the staff screen."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.agent import Agent
from app.config import Settings
from app.main import create_app
from app.models import Conversation, LlmCall
from app.ops import Sessions
from app.tms.client import MAX_FAILURES
from app.understand.masking import mask
from test_agent import FakeReader, MONDAY_10AM
from test_understand import form

SLOT = dict(intents=["new_slot"], day="tomorrow", slot="evening")


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def app(client, sessions, reader, monkeypatch):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    monkeypatch.setattr("app.agent.Agent.now", lambda self: MONDAY_10AM)
    monkeypatch.setattr(Agent.__init__, "__defaults__", ("", lambda: MONDAY_10AM))
    return create_app(Settings(_env_file=None, demo_page=True, ops_password="open sesame"), client, reader)


def login(app, name):
    web = TestClient(app)
    assert web.post("/api/ops/login", json={"name": name, "password": "open sesame"}).status_code == 200
    return web


@pytest.fixture
def desk(app):
    return login(app, "Fatima")


@pytest.fixture
def start(app):
    def go(reason="CUSTOMER_NOT_REACHABLE", language="en"):
        return TestClient(app).post("/api/demo/chats", json={"reason_code": reason, "language": language}).json()["id"]
    return go


@pytest.fixture
def says(app, reader):
    def go(chat, text, **changes):
        reader.next = form(**changes)
        replies = TestClient(app).post(f"/api/chat/{chat}/messages", json={"text": text}).json()["messages"]
        return [r["text"] for r in replies]
    return go


def post(web, chat, path, body=None):
    return web.post(f"/api/ops/chats/{chat}/{path}", json=body)


# ---- who gets in ----

def test_everything_needs_a_login(app, start):
    chat, web = start(), TestClient(app)
    for path in ("me", "chats", f"chats/{chat}", "numbers"):
        assert web.get(f"/api/ops/{path}").status_code == 401
    for path in ("take", "give-back", "handled", "messages", "fix/slot", "fix/address", "fix/online-payment",
                 "fix/return", "opt-out"):
        assert post(web, chat, path, {}).status_code == 401
    web.cookies.set("ops_login", "9999999999:46:abc")
    assert web.get("/api/ops/me").status_code == 401


def test_wrong_passwords_are_slowed_down(app):
    web = TestClient(app)
    codes = [web.post("/api/ops/login", json={"name": "x", "password": "no"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_off_without_a_password(client, sessions, monkeypatch, reader):
    monkeypatch.setattr("app.main.make_session_factory", lambda url: sessions)
    web = TestClient(create_app(Settings(_env_file=None), client, reader))
    assert web.post("/api/ops/login", json={"name": "x", "password": ""}).status_code == 503
    assert web.get("/api/ops/chats").status_code == 401


def test_changed_or_old_login_is_refused(monkeypatch):
    logins = Sessions("a")
    token = logins.log_in("फ़ातिमा", "a")
    assert logins.name_of(token) == "फ़ातिमा"
    assert Sessions("b").name_of(token) is None and logins.name_of("9" + token) is None
    assert logins.name_of("") is None and logins.name_of("é:é") is None
    monkeypatch.setattr("app.ops.time.time", lambda: 1e11)
    assert logins.name_of(token) is None


# ---- the list ----

def test_list_puts_the_longest_wait_first_and_filters(desk, start, says):
    quiet, first, second, stopped = start(), start("COD_NOT_READY"), start(language="ta"), start()
    says(first, "call me", intents=["want_human"])
    says(second, "call me", intents=["want_human"], language_written="ta")
    says(stopped, "STOP")
    says(quiet, "hmm", intents=["unclear"])
    body = desk.get("/api/ops/chats?practice=true").json()
    assert [c["id"] for c in body["chats"]] == [first, second, quiet, stopped]
    assert body["counts"] == {"needs_person": 2, "waiting": 1, "opted_out": 1}
    assert "COD_NOT_READY" in body["options"]["reason"]

    def ids(query):
        return [c["id"] for c in desk.get(f"/api/ops/chats?practice=true&{query}").json()["chats"]]
    assert ids("status=needs_person") == [first, second] and ids("reason=COD_NOT_READY") == [first]
    assert ids("status=opted_out") == [stopped] and ids("search=nobody") == [] and ids("search=%25") == []
    assert len(ids("search=PRIYA&brand=Plum")) == 4
    assert desk.get("/api/ops/chats").json()["chats"] == []  # practice chats are left out


# ---- taking over ----

def test_agent_is_silent_until_the_chat_is_given_back(desk, start, says, sessions, reader):
    chat = start()
    says(chat, "tomorrow evening", **SLOT)
    assert post(desk, chat, "messages", {"text": "hi"}).status_code == 409  # take over first
    assert post(desk, chat, "take").json()["status"] == "with_person"
    calls = len(reader.saw)
    assert says(chat, "are you a person?") == [] and len(reader.saw) == calls
    sent = post(desk, chat, "messages", {"text": "Yes, this is Fatima. Is the gate code 12?"}).json()
    assert sent["messages"][-1]["sender"] == "staff"
    post(desk, chat, "give-back")
    # "yes" answers Fatima's question. It must not confirm the agent's old plan.
    assert "Done!" not in says(chat, "yes")[0]
    assert "Shall I confirm?" in says(chat, "tomorrow evening", **SLOT)[0]


def test_plan_survives_when_staff_only_looked(desk, start, says):
    chat = start()
    says(chat, "tomorrow evening", **SLOT)
    post(desk, chat, "take")
    post(desk, chat, "give-back")
    assert "Done!" in says(chat, "yes")[0]


def test_two_people_cannot_answer_at_once(app, desk, start):
    chat, ravi = start(), login(app, "Ravi")
    post(desk, chat, "take")
    refused = post(ravi, chat, "messages", {"text": "hello"})
    assert refused.status_code == 409 and "Fatima" in refused.json()["detail"]
    assert post(ravi, chat, "handled").status_code == 409
    assert post(ravi, chat, "take").json()["taken_by"] == "Ravi"
    assert post(desk, chat, "messages", {"text": "hello"}).status_code == 409


def test_stop_works_during_a_takeover_and_blocks_staff_too(desk, start, says, tms):
    chat = start()
    post(desk, chat, "take")
    assert len(says(chat, "STOP")) == 1
    assert post(desk, chat, "messages", {"text": "sorry!"}).status_code == 409
    shown = desk.get(f"/api/ops/chats/{chat}").json()
    assert shown["can_message"] is False and tms.shipment(shown["awb"])["opted_out"]


@pytest.mark.parametrize("text", ["I'll give you 10% off", "We will refund you", "delivery is free"])
def test_staff_cannot_promise_money(desk, start, text):
    chat = start()
    post(desk, chat, "take")
    refused = post(desk, chat, "messages", {"text": text})
    assert refused.status_code == 422 and "promise" in refused.json()["detail"]
    shown = desk.get(f"/api/ops/chats/{chat}").json()
    assert len(shown["messages"]) == 1 and "Unsafe message blocked" in [e["what"] for e in shown["history"]]


def test_handled_leaves_the_list_and_stays_in_the_history(desk, start, says):
    chat = start()
    says(chat, "call me", intents=["want_human"])
    post(desk, chat, "take")
    done = post(desk, chat, "handled").json()
    assert done["status"] == "waiting" and not done["staff_reasons"] and done["taken_by"] is None
    assert {"what": "Marked as handled", "detail": "Fatima: Customer asked for a person"}.items() <= \
        done["history"][-1].items()


# ---- fixes by staff ----

def test_staff_can_book_a_slot_once(desk, start, tms, sessions):
    chat = start()
    assert post(desk, chat, "fix/slot", {"date": "2026-12-29", "slot": "evening"}).status_code == 409
    post(desk, chat, "take")
    for bad in ("2027-01-03", "2027-01-05", "2026-12-27"):  # Sunday, too far, past
        assert post(desk, chat, "fix/slot", {"date": bad, "slot": "evening"}).status_code == 422
    tms.faults = ["ok", "lost_timeout"]
    fixed = post(desk, chat, "fix/slot", {"date": "2026-12-29", "slot": "evening"}).json()
    assert fixed["messages"][-1]["text"].startswith("Done!") and fixed["can_fix"] is False
    assert tms.shipment(fixed["awb"])["timeline"] == ["reattempt"]
    again = post(desk, chat, "fix/slot", {"date": "2026-12-30", "slot": "morning"})
    assert again.status_code == 409 and tms.shipment(fixed["awb"])["timeline"] == ["reattempt"]
    assert post(desk, chat, "give-back").json()["status"] == "fixed"


def test_staff_address_payment_and_return(desk, start, tms, says):
    chat = start("ADDRESS_ISSUE")
    post(desk, chat, "take")
    address = {"line1": "302 Shanti Apt", "landmark": "SBI ATM", "pincode": "911021"}
    assert "don't deliver" in post(desk, chat, "fix/address", address).json()["detail"]
    fixed = post(desk, chat, "fix/address", {**address, "pincode": "411021"}).json()
    assert fixed["parcel"]["address"]["city"] == "Pune" and fixed["can_fix"]
    assert "pay.test" in post(desk, chat, "fix/online-payment").json()["messages"][-1]["text"]
    assert post(desk, chat, "fix/online-payment").status_code == 409
    returned = post(desk, chat, "fix/return").json()
    assert returned["parcel"]["state"] == "returned" and post(desk, chat, "fix/return").status_code == 409


def test_failed_fix_is_not_shown_as_done(desk, start, tms, says):
    chat = start()
    post(desk, chat, "take")
    tms.refuse = {"reattempt": "BAD_SLOT"}
    refused = post(desk, chat, "fix/slot", {"date": "2026-12-29", "slot": "evening"})
    assert refused.status_code == 502 and "BAD_SLOT" in refused.json()["detail"]
    shown = desk.get(f"/api/ops/chats/{chat}").json()
    assert len(shown["messages"]) == 1 and shown["can_fix"]
    tms.refuse = {}
    assert post(desk, chat, "fix/slot", {"date": "2026-12-29", "slot": "evening"}).status_code == 200


def test_fix_while_the_tms_is_down(desk, start, tms, sessions):
    chat = start()
    post(desk, chat, "take")
    tms.faults = ["500"] * MAX_FAILURES
    slow = post(desk, chat, "fix/slot", {"date": "2026-12-29", "slot": "evening"})
    assert slow.status_code == 502 and "keep trying" in slow.json()["detail"]
    assert desk.get(f"/api/ops/chats/{chat}").json()["saving"]
    assert post(desk, chat, "fix/return").status_code == 409  # one at a time


def test_staff_can_opt_a_customer_out(desk, start, tms):
    chat = start()
    post(desk, chat, "take")
    done = post(desk, chat, "opt-out").json()
    assert done["opted_out"] and tms.shipment(done["awb"])["opted_out"]


# ---- the numbers ----

def test_numbers(desk, start, says, sessions):
    booked, half, returned, silent = start(), start("COD_NOT_READY"), start(), start()
    says(booked, "tomorrow evening", **SLOT), says(booked, "yes")
    says(half, "pay online", intents=["pay_online"]), says(half, "yes")
    says(returned, "return it", intents=["return_parcel"]), says(returned, "yes")
    with sessions() as db:
        db.query(LlmCall).delete()
        db.add(LlmCall(conversation_id=silent, model="gemini-3.1-flash-lite", input_tokens=10 ** 6, output_tokens=0))
        db.add(LlmCall(conversation_id=silent, model="new-model", input_tokens=1, output_tokens=1))
        db.commit()
    got = desk.get("/api/ops/numbers?practice=true").json()
    assert (got["contacted"], got["resolved"], got["rescued"], got["rescued_without_day"]) == (4, 3, 2, 1)
    assert got["ai_cost"] == 22.5 and got["cost_per_rescue"] == 11.25 and got["unpriced_models"] == ["new-model"]
    assert {"reason": "COD_NOT_READY", "contacted": 1, "rescued": 1} in got["by_reason"]
    empty = desk.get("/api/ops/numbers").json()
    assert empty["contacted"] == 0 and empty["cost_per_rescue"] is None


# ---- asking for a person while we wait for an address ----

@pytest.mark.parametrize("text", [
    "யாராவது ஒருவரிடம் பேச வேண்டும்", "மனிதரிடம் பேச வேண்டும்", "எனக்கு கால் பண்ணுங்க", "அதிகாரியிடம் பேசணும்",
    "yaaravadhu kitta pesanum", "oru aal kitta pesa mudiyuma", "முகவரி சரியாக உள்ளது"])
def test_tamil_request_for_a_person_is_not_hidden_as_an_address(text):
    assert mask(text, name="Kavitha Rajan", expecting_address=True).text == text


def test_places_are_still_hidden_before_kitta():
    assert "Murugan" not in mask("Murugan kovil kitta", expecting_address=True).text


def test_urgent_chats_come_before_older_ones(desk, start, says):
    older, urgent = start(), start()
    says(older, "leave it with the guard", intents=["delivery_note"])
    says(urgent, "I already paid online", intents=["already_paid"])
    chats = desk.get("/api/ops/chats?practice=true").json()["chats"]
    assert [(c["id"], c["urgent"]) for c in chats[:2]] == [(urgent, True), (older, False)]


def test_summary_tells_staff_what_to_do(desk, start, says):
    chat = start()
    says(chat, "any day, evening", intents=["new_slot"], day="any", slot="evening")
    before = desk.get(f"/api/ops/chats/{chat}").json()
    assert before["summary"]["agreed"] is None and "evening" in before["summary"]["discussed"]
    assert before["summary"]["missing"] == "a yes to the plan" and before["summary"]["next"] == []
    says(chat, "yes", intents=["yes"])
    says(chat, "I already paid online", intents=["already_paid"])
    after = desk.get(f"/api/ops/chats/{chat}").json()
    assert "evening" in after["summary"]["agreed"] and after["summary"]["tms"] == "Delivery booked"
    assert after["summary"]["wants"]["what"] == "Says they already paid" and after["summary"]["missing"] is None
    assert "Check the payment" in after["summary"]["next"][0]
    assert any("says they already paid" in line for m in after["messages"] for line in m["read_as"])


def test_wrong_replies_are_collected_and_can_be_undone(app, desk, start, says):
    chat = start()
    says(chat, "nice talking to you", intents=["friendly"])
    messages = desk.get(f"/api/ops/chats/{chat}").json()["messages"]
    customer, reply = messages[-2]["id"], messages[-1]["id"]
    path = f"/api/ops/chats/{chat}/messages"
    assert TestClient(app).post(f"{path}/{reply}/wrong", json={}).status_code == 401
    assert desk.post(f"{path}/{customer}/wrong", json={}).status_code == 404
    assert desk.post(f"/api/ops/chats/{start()}/messages/{reply}/wrong", json={}).status_code == 404
    assert desk.post(f"{path}/{reply}/wrong", json={"note": "too cold"}).json()["messages"][-1]["wrong"]["note"] == "too cold"
    [found] = desk.get("/api/ops/wrong-replies?practice=true").json()
    assert found["customer"] == "nice talking to you" and found["test"]["turns"] == ["nice talking to you"]
    assert desk.get("/api/ops/wrong-replies").json() == []  # practice chats stay out unless asked for
    desk.post(f"{path}/{reply}/wrong", json={"wrong": False})
    assert desk.get("/api/ops/wrong-replies?practice=true").json() == []


def test_numbers_for_today_and_the_week(desk, start, sessions):
    ages = {start(): 0, start(): 3, start(): 30}
    with sessions() as db:
        for chat, days in ages.items():
            db.get(Conversation, chat).created_at -= timedelta(days=days)
        db.commit()
    count = lambda period: desk.get(f"/api/ops/numbers?practice=true&period={period}").json()["contacted"]
    assert [count(p) for p in ("today", "week", "all")] == [1, 2, 3]
    assert desk.get("/api/ops/numbers?period=year").status_code == 422


def test_every_reason_has_a_next_step():
    import app.agent, app.decide, app.messaging, app.save_plan, app.staff_summary as s
    from app.understand.llm import Intent, Question
    assert set(Intent.__args__) == set(s.INTENTS) and {*Question.__args__, "returns"} == set(s.QUESTIONS)  # our own code spots "returns"
    for reason in (app.decide.ANGRY, app.decide.TOO_FAR, app.decide.NOT_SERVED, app.agent.QUESTION, app.agent.NOTE,
                   app.agent.UNREADABLE, app.messaging.NO_REPLY, "Customer wants to change a confirmed plan", *s.URGENT):
        assert s.next_step(reason) != "Read the chat and decide."
