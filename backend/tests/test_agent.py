import logging
import threading
from datetime import datetime

import pytest
from sqlalchemy import create_engine, inspect, select, text

from app.agent import BUT, CLOCK_TIME, NIGHT, YES_WORD, Agent, _about_the_address, _missed_landmark, _not_an_address, _repeats_another_address, _tidy
from app.accounts import Accounts
from app.collector import Collector
from app.config import Settings
from app.contact_rules import IST, has_opted_out
from app.db import make_session_factory
from app.first_contact import FirstContact
from app.models import Conversation, LlmCall, Message, Ndr, TimelineEvent
from app.tms.client import MAX_FAILURES
from app.understand.llm import LlmFailed
from test_understand import form

MONDAY_10AM = datetime(2026, 12, 28, 10, 0, tzinfo=IST)


class FakeReader:
    model = "fake"

    def __init__(self):
        self.next, self.saw = form(), []

    def read(self, masked, labels, asked, reason, on_usage, earlier=None):
        self.saw.append((masked, asked))
        self.earlier = earlier
        on_usage(self.model, 100, 20)
        if self.next is None:
            raise LlmFailed("down")
        return self.next


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def agent(sessions, client, writer, reader):
    return Agent(sessions, client, writer, reader, clock=lambda: MONDAY_10AM)


@pytest.fixture
def chat(client, sessions):
    Collector(client, sessions).sync()
    with sessions() as db:
        pk = db.scalar(select(Ndr.id).where(Ndr.ndr_id == "N0"))
    return FirstContact(client, sessions).start(pk)


def load(sessions, chat):
    with sessions() as db:
        return db.get_one(Conversation, chat)


def test_stop_blocks_confirms_once_and_tells_the_tms(agent, reader, chat, sessions, tms, client):
    assert agent.handle(chat, "STOP") == ["Okay, we won't message you again about any of your deliveries."]
    assert tms.shipment("A0")["opted_out"] is True
    assert reader.saw == []  # no LLM needed
    assert agent.handle(chat, "ok") == []
    assert agent.handle(chat, "STOP") == []
    with sessions() as db:
        assert has_opted_out(db, client.account, load(sessions, chat).ndr.phone)
        senders = list(db.scalars(select(Message.sender).order_by(Message.id)))
    assert senders == ["agent", "customer", "agent", "customer", "customer"]
    assert tms.shipment("A0")["timeline"] == ["opt-out"]


def test_stop_holds_when_the_tms_is_down_and_is_sent_later(agent, chat, sessions, tms, client, reader):
    tms.faults = ["500"] * MAX_FAILURES * 2
    assert len(agent.handle(chat, "message mat karo")) == 1
    assert load(sessions, chat).opted_out and load(sessions, chat).staff_flag
    assert tms.shipment("A0")["opted_out"] is False
    stop = threading.Event()
    worker = threading.Thread(
        target=Accounts(sessions, reader, Settings(_env_file=None), client).retry_writes, args=(stop, 0.05))
    worker.start()
    for _ in range(100):
        if tms.shipment("A0")["opted_out"]:
            break
        stop.wait(0.05)
    stop.set()
    worker.join(5)
    assert tms.shipment("A0")["timeline"] == ["opt-out"]


def test_llm_never_sees_private_details_but_we_keep_them(agent, reader, chat, sessions, caplog):
    caplog.set_level(logging.DEBUG)
    reader.next = form(intents=["fix_address"], address=["ADDRESS_1"], pincode="PINCODE_1")
    agent.handle(chat, "302 shanti apt, 411021")
    reader.next = form(intents=["fix_address"], landmark="LANDMARK_1")
    agent.handle(chat, "near SBI ATM")
    assert reader.saw[0][0] == "[ADDRESS_1], [PINCODE_1]"
    assert reader.saw[1][0] and "302" not in str(reader.saw)  # earlier messages are not sent again
    with sessions() as db:
        saved = db.scalars(select(Message).where(Message.sender == "customer")).first()
        assert saved.parts == {"ADDRESS_1": "302 shanti apt", "PINCODE_1": "411021"}
        assert len(db.scalars(select(LlmCall)).all()) == 2
    assert "shanti" not in caplog.text and "411021" not in caplog.text


def test_answers_from_our_data_then_returns_to_the_question(agent, reader, chat):
    reader.next = form(intents=["question"], questions=["amount", "which_order"])
    [reply] = agent.handle(chat, "how much and what is it")
    assert "₹399, cash on delivery" in reply and "Plum order" in reply and "I need your house number" in reply


def test_replies_switch_language_both_ways(agent, reader, chat):
    ask = dict(intents=["question"], questions=["amount"])
    reader.next = form(**ask, language_written="hinglish")
    assert "Amount ₹399 hai" in agent.handle(chat, "kitna dena hai")[0]
    reader.next = form(**ask, language_written="ta")
    assert "தொகை" in agent.handle(chat, "எவ்வளவு?")[0]
    reader.next = form(**ask, language_written="en")
    assert "It's ₹399" in agent.handle(chat, "how much is it")[0]


def test_wrong_person_gets_no_more_details(agent, reader, chat, sessions):
    reader.next = form(intents=["wrong_person", "question"], questions=["address_on_file"])
    assert "Test Road" not in agent.handle(chat, "not me. which address?")[0]
    reader.next = form(intents=["question"], questions=["address_on_file"])
    assert agent.handle(chat, "which address?") == []
    assert load(sessions, chat).staff_flag == "Wrong person"


def test_llm_down_is_honest_and_flags(agent, reader, chat, sessions):
    reader.next = None
    assert "having a problem" in agent.handle(chat, "hmm")[0]
    assert load(sessions, chat).staff_flag


def test_llm_spotted_opt_out(agent, reader, chat, tms):
    reader.next = form(intents=["opt_out"])
    assert len(agent.handle(chat, "take my number off your list")) == 1
    assert tms.shipment("A0")["opted_out"] is True


def test_older_database_gets_the_new_columns(tmp_path):
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    engine = create_engine(url)
    with engine.begin() as db:
        db.execute(text("CREATE TABLE messages (id INTEGER PRIMARY KEY, conversation_id VARCHAR(36), "
                        "sender VARCHAR(10), text TEXT, created_at DATETIME)"))
    factory = make_session_factory(url)
    assert "understood" in {c["name"] for c in inspect(engine).get_columns("messages")}
    factory.kw["bind"].dispose()
    engine.dispose()


def test_question_and_slot_in_one_message_are_both_handled(agent, reader, chat, sessions):
    """The gap we found: "how much is it? send it tomorrow evening"."""
    reader.next = form(intents=["address_ok"])
    agent.handle(chat, "address is fine")
    reader.next = form(intents=["question", "new_slot"], questions=["amount"], day="tomorrow", slot="evening")
    [reply] = agent.handle(chat, "how much is it? send it tomorrow evening")
    assert "₹399" in reply and "Tuesday 29 December, evening" in reply and "Shall I confirm?" in reply


def test_address_is_collected_over_several_messages(agent, reader, chat, sessions, tms):
    reader.next = form(intents=["fix_address"], address=["ADDRESS_1"])
    [reply] = agent.handle(chat, "302 shanti apt")
    assert "landmark" in reply and "pincode" in reply and "house" not in reply
    reader.next = form(intents=["fix_address"], landmark="WORDS_1")
    [reply] = agent.handle(chat, "SBI ATM")
    assert reply == "Got it: SBI ATM.\n\nI still need your 6-digit pincode."
    reader.next = form(intents=["fix_address"], pincode="PINCODE_1")
    [reply] = agent.handle(chat, "560038")
    assert "302 shanti apt, SBI ATM, Bengaluru, 560038" in reply and "A0" in reply
    assert tms.shipment("A0")["timeline"] == []  # nothing is saved before a yes


def test_pincode_check_survives_a_tms_outage(agent, reader, chat, tms):
    tms.faults = ["500"] * MAX_FAILURES
    reader.next = form(intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1",
                       pincode="PINCODE_1")
    assert "Shall I confirm?" in agent.handle(chat, "302 shanti apt near ATM 560038")[0]


def test_unsupported_language_is_mentioned_once(agent, reader, chat):
    reader.next = form(intents=["new_slot"], language_written="other")
    assert "only in English" in agent.handle(chat, "আগামীকাল")[0]
    assert "only in English" not in agent.handle(chat, "আগামীকাল")[0]


def test_clear_yes_saves_the_plan_once(agent, reader, chat, sessions):
    reader.next = form(intents=["address_ok", "new_slot"], day="tomorrow", slot="evening")
    agent.handle(chat, "address is right, send it tomorrow evening")
    assert load(sessions, chat).agreed is None
    reader.next = form(intents=["yes"])
    assert agent.handle(chat, "yes") == ["Done! Parcel A0 will be delivered on Tuesday 29 December, evening."]
    assert "already saved" in agent.handle(chat, "yes")[0]
    saved = load(sessions, chat)
    assert saved.agreed == {"date": "2026-12-29", "slot": "evening"} and saved.agreed_at
    with sessions() as db:
        events = db.scalars(select(TimelineEvent).where(TimelineEvent.event == "CUSTOMER_CONFIRMED")).all()
    assert [e.detail for e in events] == ["delivery slot"]
    reader.next = form(intents=["question"], questions=["when_delivery"])
    assert agent.handle(chat, "when will it come?") == ["Your delivery is planned for Tuesday 29 December, evening."]


def test_angry_flag_goes_when_they_cooperate_but_history_stays(agent, reader, chat, sessions):
    reader.next = form(intents=["abuse"])
    agent.handle(chat, "idiots")
    assert load(sessions, chat).staff_flag == "Customer is angry"
    reader.next = form(intents=["pay_online"])
    agent.handle(chat, "can I pay online?")
    assert load(sessions, chat).staff_flag is None
    with sessions() as db:
        assert db.scalar(select(TimelineEvent).where(TimelineEvent.event == "FLAGGED_FOR_STAFF"))


def test_when_the_llms_are_down(agent, reader, chat, sessions):
    reader.next = form(intents=["new_slot"], day="tomorrow", slot="evening")
    agent.handle(chat, "kal shaam ko")
    if load(sessions, chat).asked != "confirm":  # address problems ask about the address first
        reader.next = form(intents=["address_ok"])
        agent.handle(chat, "address is right")
    reader.next = None
    assert "having a problem" in agent.handle(chat, "kitna time lagega")[0]
    assert load(sessions, chat).staff_flag == "The agent could not read a message"
    calls = len(reader.saw)
    agent.handle(chat, "yes")  # we could not read their last message, so they see the plan once more
    assert not load(sessions, chat).agreed
    agent.handle(chat, "yes")  # needs no LLM
    assert load(sessions, chat).agreed and len(reader.saw) == calls
    reader.next = form(intents=["thanks"])
    agent.handle(chat, "thanks bhai ji")
    assert load(sessions, chat).staff_flag is None


def test_exact_time_is_not_promised_and_not_taken_as_a_yes(agent, reader, chat, sessions, tms):
    """From a real chat: "please deliver it on 2 pm afternoon, canyou do that?"."""
    reader.next = form(intents=["address_ok", "new_slot"], day="wednesday", slot="afternoon")
    agent.handle(chat, "address is right, wednesday afternoon")
    reader.next = form(intents=["new_slot", "yes"], slot="afternoon")
    [reply] = agent.handle(chat, "please deliver it on 2 pm afternoon, canyou do that?")
    assert "can't promise an exact time" in reply and "Wednesday 30 December, afternoon" in reply
    assert "Shall I confirm?" in reply and tms.shipment("A0")["timeline"] == []
    # The LLM sometimes calls it a question; asked again, they get the same answer
    reader.next = form(intents=["question", "new_slot", "yes"], questions=["when_delivery"], slot="afternoon")
    [reply] = agent.handle(chat, "so 2 pm?")
    assert "can't promise an exact time" in reply and "hasn't been booked" not in reply
    assert "Shall I confirm?" in reply and tms.shipment("A0")["timeline"] == []
    assert "Done!" in agent.handle(chat, "yes")[0]


@pytest.mark.parametrize("text,found", [
    ("2 pm", True), ("5 baje aana", True), ("5:30 ko", True), ("शाम 5 बजे", True), ("302 main road", False),
    ("flat 2 amrita apts", False), ("in 3 days", False)])
def test_clock_times(text, found):
    assert bool(CLOCK_TIME.search(text)) is found


def test_old_flag_goes_once_the_delivery_is_booked(agent, reader, chat, sessions):
    for _ in range(2):
        reader.next = form(intents=["new_slot"], day="later", slot="afternoon")
        agent.handle(chat, "next week")
    assert "3 days" in load(sessions, chat).staff_flag
    reader.next = form(intents=["address_ok", "new_slot"], day="tomorrow", slot="evening")
    agent.handle(chat, "address is right, tomorrow evening then")
    agent.handle(chat, "yes")
    assert load(sessions, chat).staff_flag is None


def test_llm_gets_the_chat_so_far_without_private_details(agent, reader, chat):
    reader.next = form(intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1", pincode="PINCODE_1")
    agent.handle(chat, "Flat 302 Shanti Apartments, near SBI ATM, 560038")
    assert not reader.earlier  # nothing before the first message
    reader.next = form(intents=["new_slot"], day="tomorrow", slot="evening")
    agent.handle(chat, "and bring it tomorrow evening please")
    reader.next = form(intents=["new_slot"], slot="morning")
    agent.handle(chat, "same day but in the morning")
    seen = str(reader.earlier)
    for private in ("302", "Shanti", "SBI", "560038", "Bengaluru", "_1"):
        assert private not in seen
    assert "[ADDRESS]" in seen and "asked them to confirm: delivery on tuesday, evening and a new address" in seen


def reasons(sessions, chat):
    return [r["reason"] for r in load(sessions, chat).staff_reasons or []]


def test_unknown_questions_and_courier_wishes_reach_the_team(agent, reader, chat, sessions):
    reader.next = form(intents=["question"], questions=["other"])
    assert "asked our team" in agent.handle(chat, "what is the delivery boy's number?")[0]
    assert "too" in agent.handle(chat, "and the office number?")[0]
    reader.next = form(intents=["new_slot", "delivery_note"], day="tomorrow", slot="evening")
    [reply] = agent.handle(chat, "tomorrow evening, call me before")
    assert "notes to the courier" in reply and len(reasons(sessions, chat)) == 2


def test_summary_has_everything(agent, reader, chat):
    reader.next = form(intents=["question"], questions=["summary"])
    [reply] = agent.handle(chat, "summarize my delivery details")
    for part in ("Plum", "A0", "399", "1, Test Road", "hasn't been booked"):
        assert part in reply


@pytest.mark.parametrize("text,night", [
    ("no I want it in midnight 4 am", True), ("2am pls", True), ("raat 2 baje aana", True), ("raat 8 baje", False),
    ("11 am", False), ("10:30 am", False), ("4 pm", False), ("night", False), ("at 12.30 am", True)])
def test_night_times(text, night):
    assert bool(NIGHT.search(text)) == night


def test_a_night_time_is_not_turned_into_evening(agent, reader, chat):
    reader.next = form(intents=["new_slot"], slot="evening")
    reply = agent.handle(chat, "no I want it at 4 am")[0]
    assert "don't deliver at night" in reply and "Got it" not in reply


def test_can_you_deliver_somewhere_else(agent, reader, chat):
    reader.next = form(intents=["fix_address", "question"], questions=["address_on_file"])
    reply = agent.handle(chat, "can you deliver at some other address?")[0]
    assert reply.startswith("Yes, we can deliver to another address.") and "The address we have" not in reply


@pytest.mark.parametrize("text,intent,another", [
    ("just send it to the old address tomorrow evening", "address_ok", False),
    ("rehne do purane address pe hi bhej do", "address_ok", False),
    ("வேண்டாம், பழைய முகவரிக்கே அனுப்புங்கள்", "address_ok", False),
    ("पुराने पते पर ही भेज दो", "address_ok", False),
    ("the old address is wrong", "fix_address", False), ("don't send it to the old address", "fix_address", False),
    ("purane address pe mat bhejna", "fix_address", False), ("I have shifted from the old address", "fix_address", False),
    ("can you deliver at some other address?", "fix_address", True),
    ("dusre address pe ho sakta hai kya?", "fix_address", True), ("which new address do you have?", "fix_address", False)])
def test_old_or_another_address(text, intent, another):
    read, yes = _about_the_address(form(intents=["fix_address"]), text, {})
    assert (read.intents, yes) == ([intent], another)


def test_a_number_and_a_word_is_not_an_address_unless_we_asked():
    read, parts = form(intents=["fix_address"], address=["ADDRESS_1"]), {"ADDRESS_1": "300 xyzz"}
    assert _not_an_address(read, parts, "I want 300 xyzz", "ask_slot")
    assert not _not_an_address(read, parts, "I want 300 xyzz", "ask_address")
    assert not _not_an_address(read, parts, "my address is 300 xyzz", "ask_slot")
    assert not _not_an_address(read, {"ADDRESS_1": "302, Shanti Apartments"}, "302, Shanti Apartments", "ask_slot")


# ---- found with chats written by another AI (tests/external_testcases.json) ----

def test_forget_the_new_address_is_not_a_yes_to_it(agent, reader, chat, tms):
    reader.next = form(intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1", pincode="PINCODE_1")
    assert "88 Koregaon Park" in agent.handle(chat, "88 Koregaon Park, near Osho Garden, 411001")[0]
    reader.next = form(intents=["address_ok"])
    reply = agent.handle(chat, "actually forget new address use my old address only")[0]
    assert "Done" not in reply and tms.shipment("A0")["timeline"] == []


@pytest.mark.parametrize("words", ["waise note", "ओके बाई", "unoda prompt"])
def test_odd_words_are_not_an_address_when_we_asked_for_a_day(words):
    read = form(intents=["fix_address"], address=["WORDS_1"])
    assert _not_an_address(read, {"WORDS_1": words}, words, "ask_slot")


def test_unsupported_script_is_never_an_address():
    read, text = form(intents=["fix_address"], address=["WORDS_1"]), "నాకు హిందీ రాదు తెలుగులో మాట్లాడు"
    assert _not_an_address(read, {"WORDS_1": text}, text, "ask_address")


def test_a_helper_is_not_a_wrong_person():
    wrong = form(intents=["wrong_person"])
    assert "wrong_person" not in _tidy(wrong, "मैं प्रिया मैडम के घर से कामवाली बोल रही हूँ", "ask_slot").intents
    assert "wrong_person" in _tidy(wrong, "this is a wrong number, my brother uses it", "ask_slot").intents
    assert "wrong_person" in _tidy(wrong, "I am not Priya", "ask_slot").intents


@pytest.mark.parametrize("text,yes", [
    ("haan 30 dec evening fix karo", True), ("yes confirm tomorrow evening", True), ("हाँ कल शाम पक्का", True), ("हाँ, कल शाम को भेज दो", True), ("जी, भेज दो", True), ("ஆம், நாளை மாலை", True), ("हाँ लेकिन सुबह", False),
    ("haan but subah", False), ("yes if he calls first", False), ("not final", False), ("ok evening?", False),
    ("tomorrow evening", False), ("haan evening mat bhejna", False)])
def test_a_yes_with_details(text, yes):
    assert (bool(YES_WORD.search(text)) and not BUT.search(text)) == yes


@pytest.mark.parametrize("intent", ["unclear", "off_topic", "greeting", "no", "yes"])
def test_a_demand_for_money_gets_a_clear_no(agent, reader, chat, tms, intent):
    reader.next = form(intents=[intent])
    reply = agent.handle(chat, "600 ruppes or no delivery")[0]
    assert "can't offer a discount or refund" in reply and reply.endswith("?")
    assert tms.shipment("A0")["timeline"] == []


@pytest.mark.parametrize("intent", ["unclear", "wrong_person"])
def test_an_introduction_gets_a_hello(agent, reader, chat, intent):
    reader.next = form(intents=[intent])
    reply = " ".join(agent.handle(chat, "I'm Tanmay"))
    assert reply.startswith("Hello!") and "didn't understand" not in reply and "house number" in reply


def test_who_is_the_customer_shares_nothing_more(agent, reader, chat, sessions):
    with sessions() as db:
        name = db.get(Conversation, chat).ndr.customer_name.split()[0]
    reader.next = form(intents=["question"], questions=["who_are_you"])
    reply = agent.handle(chat, f"I'm Tanmay, who is {name}?")
    assert len(reply) == 1 and "trouble" in reply[0]


def test_a_name_does_not_repeat_an_old_answer(agent, reader, chat):
    reader.next = form(intents=["question"], questions=["who_are_you"])
    assert "automated" not in " ".join(agent.handle(chat, "I'm Tanmay"))


@pytest.mark.parametrize("words,yes", [("Evening.", False), ("tomorrow evening", False), ("kal shaam ko", False), ("शाम को", False), ("நாளை மாலை", False),
                                       ("yes evening", True), ("evening is fine", True), ("भेज दो", True), ("haan kal", True), ("ok", True)])
def test_a_time_alone_does_not_confirm_a_plan(words, yes):
    assert ("yes" in _tidy(form(intents=["yes"]), words, "confirm").intents) is yes


def test_a_request_we_cannot_do_goes_to_staff_and_plans_nothing(agent, reader, chat, sessions, tms):
    reader.next = form(intents=["cannot_do", "return_parcel"])
    reply = agent.handle(chat, "I don't want kurta, I want a shoe")[0]
    assert "can't do that here, so I've told our team" in reply and reply.endswith("or should we return it?")
    row = load(sessions, chat)
    assert [r["reason"] for r in row.staff_reasons] == ["Customer asked for something the agent can't do"]
    assert "rto" not in row.draft and tms.shipment("A0")["timeline"] == []
    reader.next = form(intents=["cannot_do"])
    assert agent.handle(chat, "then send a bag")[0].startswith("I've passed that to our team too.")


def test_a_question_and_a_request_get_one_answer_each(agent, reader, chat):
    reader.next = form(intents=["question", "cannot_do"], questions=["amount", "other"])
    reply = agent.handle(chat, "how much is it, and send me the bill")[0]
    assert "₹" in reply and reply.count("our team") == 1


def test_an_insult_is_never_an_address(agent, reader, chat):
    reader.next = form(intents=["fix_address"], address=["WORDS_1"])
    assert agent.handle(chat, "useless idiots")[0].startswith("I'm sorry for the trouble.")


@pytest.mark.parametrize("masked,label", [("[ADDRESS_1], [CITY_1], [WORDS_1], [PINCODE_1]", "WORDS_1"), ("[ADDRESS_1], not [WORDS_1]", None)])
def test_a_landmark_the_llm_left_out_is_kept(masked, label):
    parts = {"ADDRESS_1": "84 street", "WORDS_1": "shima mall"}
    assert _missed_landmark(form(intents=["fix_address"], address=["ADDRESS_1"]), parts, masked) == label


def test_two_choices_are_asked_about_and_only_the_chosen_one_is_booked(agent, reader, chat, tms, sessions):
    with sessions() as db:
        db.get(Conversation, chat).ndr.reason_code = "CUSTOMER_NOT_REACHABLE"
        db.commit()
    reader.next = form(intents=["new_slot"], day="tomorrow", slot="evening")  # what the LLM really made of it
    reply = agent.handle(chat, "naalaiku kaalai illa budhan maalai")[0]
    assert "Which one suits you?\n1. Tuesday 29 December, morning\n2. Wednesday 30 December, evening" in reply
    assert "Which one" in agent.handle(chat, "yes")[0] and tms.shipment("A0")["timeline"] == []
    reply = agent.handle(chat, "rendavadhu")[0]
    assert "Wednesday 30 December, evening" in reply and "Shall I confirm?" in reply
    agent.handle(chat, "yes")
    assert tms.shipment("A0")["next_attempt"] == {"date": "2026-12-30", "slot": "evening"}


def test_a_yes_after_an_unread_message_shows_the_plan_again(agent, reader, chat, tms):
    reader.next = form(intents=["return_parcel"])
    plan = agent.handle(chat, "return it")
    reader.next = None  # every LLM is down
    agent.handle(chat, "no wait I want it")
    assert agent.handle(chat, "yes") == plan and tms.shipment("A0")["timeline"] == []
    agent.handle(chat, "yes")
    assert tms.shipment("A0")["timeline"] == ["rto"]


def test_why_are_you_here_gets_the_reason(agent, reader, chat):
    reader.next = form(intents=["question"], questions=["who_are_you", "why_failed"])
    reply = agent.handle(chat, "why are you here")[0]
    assert reply.startswith("I'm Dellivery's automated assistant") and "It's your" in reply and "Yes" not in reply


def test_someone_else_is_not_shown_the_address(agent, reader, chat, sessions):
    reader.next = form(intents=["question"], questions=["address_on_file", "parcel_number"])
    with sessions() as db:
        ndr = db.get(Conversation, chat).ndr
        street, awb = ndr.address["line1"], ndr.awb
    replies = agent.handle(chat, "i am her husband, what address do you have for her?")
    reader.next = form(intents=["yes"])
    replies += agent.handle(chat, "yes ok tell me")
    assert "For privacy" in replies[0] and not any(street in r for r in replies) and awb not in replies[0]
    assert "may not be the customer" in load(sessions, chat).staff_flag


def test_another_name_hears_whose_message_it_is(agent, reader, chat, sessions):
    with sessions() as db:
        name = db.get(Conversation, chat).ndr.customer_name.split()[0]
    reader.next = form(intents=["off_topic"])
    reply = agent.handle(chat, "First of all I'm Tanmay")[0]
    assert reply.startswith(f"Hello! This message is for {name}.") and reply.count("Hello") == 1


def test_a_yes_with_another_street_is_a_correction():
    draft = {"line1": "77 Purani Haveli", "landmark": "Lucky Hotel", "city": "Mumbai", "pincode": "400050"}
    parts = {"ADDRESS_1": "10 Hill Road", "PINCODE_1": "400050"}
    read = _repeats_another_address(form(intents=["yes"]), parts, "", "confirm", draft)
    assert read.intents == ["fix_address"] and read.address == ["ADDRESS_1"]
    same = {**draft, "line1": "10 Hill Road"}
    assert _repeats_another_address(form(intents=["yes"]), parts, "", "confirm", same).intents == ["yes"]


def test_tell_me_fast_gets_one_short_line_and_the_question(agent, reader, chat, sessions):
    reader.next = form(intents=["frustrated"])
    reply = agent.handle(chat, "tell me fast")[0]
    assert reply.startswith("We couldn't deliver your") and "I need your house number" in reply and "haven't been much help" not in reply
    assert not load(sessions, chat).staff_flag


def test_a_question_about_returning_is_never_a_yes_to_the_return(agent, reader, chat, tms, sessions):
    reader.next = form(intents=["return_parcel"])
    agent.handle(chat, "return it")
    for intents in (["yes"], ["return_parcel"], ["question"]):
        reader.next = form(intents=intents, questions=["other"])
        assert "After delivery I can't arrange a return here" in agent.handle(chat, "what is the process for returning it?")[0]
    assert tms.shipment("A0")["timeline"] == [] and not load(sessions, chat).staff_flag
    reader.next = form(intents=["yes"])
    agent.handle(chat, "yes")
    assert tms.shipment("A0")["timeline"] == ["rto"]


def test_one_thing_to_ask_waits_for_the_question(agent, reader, chat, sessions):
    reader.next = form(intents=["question"], questions=["other"])
    assert agent.handle(chat, "tell me one thing") == ["Sure, what would you like to know?"]
    assert not load(sessions, chat).staff_flag
