"""Stage 7: what the customer agreed reaches the TMS exactly once, and we tell the truth."""
import pytest
from sqlalchemy import select

from app.agent import Agent
from app.ask import ASK
from app.first_messages import TEXT
from app.history import parcel_history
from app.messaging import promises_money, send_to_customer
from app.models import Conversation, Message, TimelineEvent
from app.replies import REPLIES
from app.tms import TmsWriter
from app.tms.client import MAX_FAILURES
from test_agent import MONDAY_10AM, agent, chat, load, reader  # noqa: F401
from test_understand import form

ADDRESS = dict(intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1", pincode="PINCODE_1")
DOWN = ["500"] * MAX_FAILURES


def plan(agent, reader, chat, *steps):  # noqa: F811
    for text, changes in steps:
        reader.next = form(**changes)
        [reply] = agent.handle(chat, text)
    assert "Shall I confirm?" in reply


def plan_slot(agent, reader, chat):  # noqa: F811
    plan(agent, reader, chat, ("address is right, tomorrow evening",
                               dict(intents=["address_ok", "new_slot"], day="tomorrow", slot="evening")))


def plan_address(agent, reader, chat, **more):  # noqa: F811
    plan(agent, reader, chat, ("302 shanti apt near ATM 560038", {**ADDRESS, **more}))


def last_message(sessions, chat):  # noqa: F811
    with sessions() as db:
        return db.scalars(select(Message).where(Message.conversation_id == chat)
                          .order_by(Message.id.desc())).first().text


def events(sessions):
    with sessions() as db:
        return [e.event for e in db.scalars(select(TimelineEvent).where(TimelineEvent.awb == "A0"))]


def test_address_is_saved_before_the_slot(agent, reader, chat, tms, sessions):  # noqa: F811
    plan_address(agent, reader, chat, intents=["fix_address", "new_slot"], day="tomorrow", slot="morning")
    [reply] = agent.handle(chat, "yes")
    assert tms.shipment("A0")["timeline"] == ["address", "reattempt"]
    assert reply.startswith("Done!") and "560038" in reply and "Tuesday 29 December, morning" in reply
    saved = load(sessions, chat)
    assert saved.ndr.address["pincode"] == "560038" and saved.ndr.status == "rebooked"
    assert not saved.tms_jobs and saved.tms_state is None and saved.staff_flag is None


def test_new_address_alone_also_needs_a_day(agent, reader, chat, tms):  # noqa: F811
    plan_address(agent, reader, chat)
    [reply] = agent.handle(chat, "yes")
    assert "Done!" in reply and "Which day suits you" in reply
    plan(agent, reader, chat, ("tomorrow evening", dict(intents=["new_slot"], day="tomorrow", slot="evening")))
    assert "Done!" in agent.handle(chat, "yes")[0]
    assert tms.shipment("A0")["timeline"] == ["address", "reattempt"]


def test_online_payment_gives_the_link(agent, reader, chat, tms, sessions):  # noqa: F811
    plan(agent, reader, chat, ("pay online", dict(intents=["pay_online"])))
    [reply] = agent.handle(chat, "yes")
    assert "https://pay.test/1" in reply and "Which day" in reply
    assert load(sessions, chat).ndr.payment_mode == "PREPAID_PENDING"


def test_return(agent, reader, chat, tms, sessions):  # noqa: F811
    plan(agent, reader, chat, ("take it back", dict(intents=["return_parcel"])))
    assert agent.handle(chat, "yes") == ["Done! Parcel A0 will be returned. It won't be delivered."]
    assert tms.shipment("A0")["status"] == "RTO_CONFIRMED" and load(sessions, chat).ndr.status == "returned"


@pytest.mark.parametrize("fault", ["lost_timeout", "lost_500", "garbled", "500"])
def test_lost_replies_still_book_once(agent, reader, chat, tms, fault, sessions):  # noqa: F811
    plan_slot(agent, reader, chat)
    tms.faults = ["ok", fault, fault]
    assert agent.handle(chat, "yes")[0].startswith("Done!")
    agent.handle(chat, "yes")
    assert tms.shipment("A0")["timeline"] == ["reattempt"] and len(set(tms.keys)) == 1
    with sessions() as db:
        steps = parcel_history(db, db.get_one(Conversation, chat))
    assert {"what": "TMS needed retries", "detail": "reattempt: 2"}.items() <= steps[-1].items() or any(
        s["what"] == "TMS needed retries" and s["detail"] == "reattempt: 2" for s in steps)


def test_never_says_done_while_the_tms_is_down_then_finishes_after_a_restart(
        agent, reader, chat, tms, sessions, client):  # noqa: F811
    plan_address(agent, reader, chat, intents=["fix_address", "new_slot"], day="tomorrow", slot="morning")
    # The address is saved; the booking is saved too, but every reply and look-up is lost
    tms.faults = ["ok", "ok"] + ["lost_timeout"] * MAX_FAILURES + DOWN
    [reply] = agent.handle(chat, "yes")
    assert "560038" in reply and "Tuesday" not in reply and "once it's saved" in reply
    saved = load(sessions, chat)
    assert saved.staff_flag == "A TMS update is not confirmed yet" and saved.tms_state == "pending"
    reader.next = form(intents=["question"], questions=["when_delivery"])
    assert "once it's saved" in agent.handle(chat, "when will it come")[0]

    restarted = Agent(sessions, client, TmsWriter(client, sessions), reader, clock=lambda: MONDAY_10AM)
    restarted.finish_updates()
    restarted.finish_updates()
    assert last_message(sessions, chat) == "Done! Parcel A0 will be delivered on Tuesday 29 December, morning."
    assert tms.shipment("A0")["timeline"] == ["address", "reattempt"] and len(set(tms.keys)) == 2
    assert load(sessions, chat).staff_flag is None
    assert events(sessions).count("TMS_ADDRESS_SAVED") == events(sessions).count("TMS_DELIVERY_BOOKED") == 1


def test_crash_right_after_the_yes_loses_nothing(agent, reader, chat, tms, sessions, monkeypatch):  # noqa: F811
    plan_slot(agent, reader, chat)
    monkeypatch.setattr(agent._saver, "save", lambda *a: (a[0].commit(), 1 / 0))
    with pytest.raises(ZeroDivisionError):
        agent.handle(chat, "yes")
    monkeypatch.undo()
    agent.finish_updates()
    assert tms.shipment("A0")["timeline"] == ["reattempt"] and last_message(sessions, chat).startswith("Done!")


def test_no_message_after_stop_even_when_the_update_finishes_later(agent, reader, chat, tms, sessions):  # noqa: F811
    plan_slot(agent, reader, chat)
    tms.faults = list(DOWN)
    agent.handle(chat, "yes")
    agent.handle(chat, "STOP")
    before = last_message(sessions, chat)
    agent.finish_updates()
    assert last_message(sessions, chat) == before and "reattempt" in tms.shipment("A0")["timeline"]


def test_parcel_changed_elsewhere_is_not_booked_again(agent, reader, chat, tms, sessions):  # noqa: F811
    plan_slot(agent, reader, chat)
    tms.shipment("A0").update(status="REATTEMPT_SCHEDULED", next_attempt={"date": "2026-12-30", "slot": "morning"})
    [reply] = agent.handle(chat, "yes")
    assert "team member" in reply and "Done" not in reply and tms.shipment("A0")["timeline"] == []
    assert load(sessions, chat).staff_flag == "The parcel was already changed in the TMS"
    assert "team is checking" in agent.handle(chat, "yes")[0]


def test_refused_slot_asks_for_another_day_then_a_person(agent, reader, chat, tms, sessions):  # noqa: F811
    tms.refuse = {"reattempt": "BAD_SLOT"}
    plan_slot(agent, reader, chat)
    [reply] = agent.handle(chat, "yes")
    assert "isn't available" in reply and "Which day" in reply and load(sessions, chat).agreed == {}
    slot = ("wednesday morning", dict(intents=["new_slot"], day="wednesday", slot="morning"))
    plan(agent, reader, chat, slot)
    assert "team member" in agent.handle(chat, "yes")[0]
    assert load(sessions, chat).staff_flag == "The TMS refused an update: BAD_SLOT"


def test_refused_address_does_not_book_the_slot(agent, reader, chat, tms):  # noqa: F811
    tms.refuse = {"address": "NOT_SERVICEABLE"}
    plan_address(agent, reader, chat, intents=["fix_address", "new_slot"], day="tomorrow", slot="morning")
    [reply] = agent.handle(chat, "yes")
    assert "don't deliver to pincode 560038" in reply and tms.shipment("A0")["timeline"] == []
    tms.refuse = {}
    reader.next = form(intents=["fix_address"], pincode="PINCODE_1")
    [reply] = agent.handle(chat, "411021")
    assert "Shall I confirm?" in reply and "411021" in reply and "Tuesday 29 December, morning" in reply
    assert "Done!" in agent.handle(chat, "yes")[0]
    assert tms.shipment("A0")["timeline"] == ["address", "reattempt"]


# ---- no promises of money ----

@pytest.mark.parametrize("text", [
    "You will get a full refund", "10% off", "free delivery for you", "आपको रिफंड मिलेगा", "Aapka paise wapas",
    "உங்களுக்கு தள்ளுபடி", "Sorry, I can't offer a discount or refund here. But here is a refund"])
def test_promises_are_noticed(text):
    assert promises_money(text)


def test_our_own_texts_are_fine():
    for texts in (*ASK.values(), *REPLIES.values(), *TEXT.values()):
        for text in texts.values():
            assert not isinstance(text, str) or not promises_money(text), text


def test_a_promise_is_never_sent(chat, sessions):  # noqa: F811
    with sessions() as db:
        send_to_customer(db, db.get_one(Conversation, chat), "Address: 302, full refund approved apt")
        db.commit()
    assert last_message(sessions, chat) == "Sure, I've asked a team member to help. They will reply here."
    assert "MESSAGE_BLOCKED" in events(sessions) and "promise" in load(sessions, chat).staff_flag
