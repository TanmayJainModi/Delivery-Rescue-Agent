"""Stage 8: one reminder that fits the situation, then a person."""
from datetime import timedelta, timezone

import pytest
from sqlalchemy import select, update

from app.collector import Collector
from app.contact_rules import record_opt_out
from app.first_contact import FirstContact
from app.follow_up import FollowUp
from app.models import Conversation, Message, Ndr
from app.tms.client import MAX_FAILURES
from test_agent import MONDAY_10AM, agent, chat, load, reader  # noqa: F401
from test_understand import form

HOUR = timedelta(hours=1)
SLOT = dict(intents=["address_ok", "new_slot"], day="today", slot="evening")


class Clock:
    now = MONDAY_10AM

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def follow(sessions, client, agent, clock):  # noqa: F811
    agent._clock = clock
    return FollowUp(sessions, client, agent.lock_for, remind_after=HOUR, hand_over_after=HOUR,
                    start_hour=9, end_hour=21, clock=clock)


@pytest.fixture
def quiet_for(sessions, follow, clock):
    """Moves the clock: the newest message becomes exactly this old, then we follow up."""
    def go(wait, at=None):
        clock.now = at or clock.now + wait
        with sessions() as db:
            newest = db.scalar(select(Message.id).order_by(Message.id.desc()))
            db.execute(update(Message).where(Message.id == newest).values(
                created_at=clock.now.astimezone(timezone.utc) - wait))
            db.commit()
        return follow.check()
    return go


def sent(sessions, chat):  # noqa: F811
    with sessions() as db:
        return [m.text for m in db.scalars(select(Message).where(
            Message.conversation_id == chat, Message.sender == "agent").order_by(Message.id))]


def test_one_reminder_then_a_person(sessions, chat, quiet_for, follow):  # noqa: F811
    assert quiet_for(HOUR * 0.9) == 0
    assert quiet_for(HOUR) == 1
    reminder = sent(sessions, chat)[1]
    assert reminder.startswith("Hi Test, just a reminder about your Plum order.")
    assert "correct address" in reminder and "A0" not in reminder and "STOP" not in reminder
    assert quiet_for(HOUR * 0.5) == 0 and load(sessions, chat).staff_flag is None
    quiet_for(HOUR)
    quiet_for(HOUR)
    assert load(sessions, chat).staff_flag == "No reply after our reminder" and len(sent(sessions, chat)) == 2


def test_stopped_before_confirming(agent, reader, sessions, chat, quiet_for, tms):  # noqa: F811
    reader.next = form(**SLOT)
    agent.handle(chat, "address is right, today evening")
    quiet_for(HOUR)
    assert "Delivery: Monday 28 December, evening\n\nShall I confirm?" in sent(sessions, chat)[-1]
    assert "Done!" in agent.handle(chat, "yes")[0] and tms.shipment("A0")["timeline"] == ["reattempt"]
    assert quiet_for(HOUR * 5) == 0  # finished: nothing more


def test_offered_slot_has_passed(agent, reader, sessions, chat, quiet_for):  # noqa: F811
    reader.next = form(**SLOT)
    agent.handle(chat, "address is right, today evening")
    quiet_for(HOUR, at=MONDAY_10AM.replace(hour=17))
    reminder = sent(sessions, chat)[-1]
    assert "too late to book" in reminder and "Which day suits you" in reminder and "Shall I" not in reminder
    agent.handle(chat, "yes")
    assert load(sessions, chat).agreed is None


def test_asks_only_for_what_is_missing(agent, reader, sessions, chat, quiet_for):  # noqa: F811
    reader.next = form(intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1")
    agent.handle(chat, "302 shanti apt near ATM")
    quiet_for(HOUR)
    assert sent(sessions, chat)[-1].endswith("What is the 6-digit pincode?")


def test_address_saved_but_no_day(agent, reader, sessions, chat, quiet_for):  # noqa: F811
    reader.next = form(intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1", pincode="PINCODE_1")
    agent.handle(chat, "302 shanti apt near ATM 560038")
    agent.handle(chat, "yes")
    quiet_for(HOUR)
    assert "Your new address is saved." in sent(sessions, chat)[-1] and "Which day" in sent(sessions, chat)[-1]


def test_only_one_reminder_even_after_a_reply(agent, reader, sessions, chat, quiet_for):  # noqa: F811
    quiet_for(HOUR)
    reader.next = form(**SLOT)
    agent.handle(chat, "address is right, today evening")
    before = len(sent(sessions, chat))
    quiet_for(HOUR)
    assert len(sent(sessions, chat)) == before and load(sessions, chat).staff_flag == "No reply after our reminder"
    agent.handle(chat, "yes")  # still welcome, and the case solves itself
    assert load(sessions, chat).staff_flag is None and load(sessions, chat).agreed


@pytest.mark.parametrize("text,changes", [
    ("STOP", {}), ("idiots", dict(intents=["abuse"])), ("wrong number", dict(intents=["wrong_person"])),
    ("I want to talk to a person", dict(intents=["want_human"]))])
def test_who_gets_no_reminder(agent, reader, sessions, chat, quiet_for, text, changes):  # noqa: F811
    reader.next = form(**changes)
    agent.handle(chat, text)
    before = sent(sessions, chat)
    quiet_for(HOUR * 3)
    assert sent(sessions, chat) == before


def test_no_reminder_at_night(sessions, chat, quiet_for):  # noqa: F811
    assert quiet_for(HOUR * 2, at=MONDAY_10AM.replace(hour=21)) == 0
    assert quiet_for(HOUR * 14, at=MONDAY_10AM.replace(day=29, hour=9)) == 1


def test_fixed_or_blocked_elsewhere(sessions, chat, quiet_for, tms, client):  # noqa: F811
    tms.shipment("A0")["status"] = "REATTEMPT_SCHEDULED"
    quiet_for(HOUR)
    assert len(sent(sessions, chat)) == 1 and load(sessions, chat).ndr.status == "closed"


def test_stop_on_another_parcel_cancels_the_reminder(sessions, chat, quiet_for, client):  # noqa: F811
    with sessions() as db:
        record_opt_out(db, client.account, load(sessions, chat).ndr.phone, "other")
        db.commit()
    quiet_for(HOUR)
    assert len(sent(sessions, chat)) == 1 and load(sessions, chat).opted_out


def test_reply_during_the_check_cancels_the_reminder(agent, reader, sessions, chat, quiet_for, client, monkeypatch):  # noqa: F811
    real = client.get_shipment

    def customer_writes_meanwhile(*args):
        monkeypatch.setattr(client, "get_shipment", real)
        reader.next = form(intents=["greeting"])
        agent.handle(chat, "hi")
        return real(*args)
    monkeypatch.setattr(client, "get_shipment", customer_writes_meanwhile)
    quiet_for(HOUR)
    assert not any("reminder" in m for m in sent(sessions, chat)) and load(sessions, chat).reminded_at is None


def test_tms_down_sends_nothing_and_tries_later(sessions, chat, quiet_for, follow, tms):  # noqa: F811
    tms.faults = ["500"] * MAX_FAILURES
    with pytest.raises(Exception):
        quiet_for(HOUR)
    assert len(sent(sessions, chat)) == 1
    assert follow.check() == 1 and len(sent(sessions, chat)) == 2


@pytest.mark.parametrize("language,start", [
    ("hi", "नमस्ते Test"), ("hinglish", "Namaste Test"), ("ta", "வணக்கம் Test")])
def test_reminder_language(sessions, chat, quiet_for, language, start):  # noqa: F811
    with sessions() as db:
        db.get_one(Conversation, chat).language = language
        db.commit()
    quiet_for(HOUR)
    assert sent(sessions, chat)[-1].startswith(start)


def test_graders_chats_get_no_reminder(sessions, chat, quiet_for):  # noqa: F811
    with sessions() as db:
        db.get_one(Conversation, chat).no_reminders = True
        db.commit()
    assert quiet_for(HOUR * 3) == 0


def test_all_reasons_are_kept(agent, reader, sessions, chat):  # noqa: F811
    for text, intent in (("call me", "want_human"), ("idiots", "abuse"), ("idiots", "abuse")):
        reader.next = form(intents=[intent])
        agent.handle(chat, text)
    saved = load(sessions, chat)
    assert [r["reason"] for r in saved.staff_reasons] == ["Customer asked for a person", "Customer is angry"]
    since = saved.needs_staff_since
    reader.next = form(**SLOT)
    assert "Shall I confirm?" in agent.handle(chat, "okay, address is right, today evening")[0]  # still helps
    saved = load(sessions, chat)
    assert [r["reason"] for r in saved.staff_reasons] == ["Customer asked for a person"]
    assert saved.needs_staff_since == since


def test_blocked_customers_new_failure_goes_to_staff_without_a_message(client, sessions, tms):
    Collector(client, sessions).sync()
    with sessions() as db:
        record_opt_out(db, client.account, db.scalars(select(Ndr).where(Ndr.ndr_id == "N0")).one().phone, "A0")
        db.commit()
    contact = FirstContact(client, sessions)
    contact.list_blocked()
    contact.list_blocked()
    with sessions() as db:
        chats = db.scalars(select(Conversation)).all()
        assert {c.awb for c in chats} == {"A0", "A1"} and not db.scalars(select(Message)).all()
        assert all(c.opted_out and "Do not message" in c.staff_flag for c in chats)


def test_no_answer_rings_once_and_goes_to_the_team(sessions, chat, quiet_for, follow):  # noqa: F811
    from app.voice import ring
    follow._ring = ring
    quiet_for(HOUR)  # the reminder
    with sessions() as db:
        assert not db.get(Conversation, chat).called_at
    quiet_for(HOUR)
    with sessions() as db:
        row = db.get(Conversation, chat)
        assert row.call_state == "ringing" and row.staff_flag == "No reply after our reminder"
