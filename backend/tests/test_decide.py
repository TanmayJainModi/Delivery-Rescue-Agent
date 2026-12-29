"""One test, or more, for every row of the Stage 5 table in the plan."""
import re
from datetime import datetime

import pytest

from app.ask import ASK
from app.contact_rules import IST
from app.decide import Decider, open_days, open_slots
from app.first_messages import LANGUAGES
from app.models import Ndr
from test_understand import form

MONDAY = datetime(2026, 12, 28, 10, 0, tzinfo=IST)
SATURDAY = datetime(2026, 12, 26, 13, 0, tzinfo=IST)
PLACE = {"ADDRESS_1": "Flat 302, Shanti Apartments", "LANDMARK_1": "SBI ATM", "PINCODE_1": "560038"}
FULL = dict(intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1", pincode="PINCODE_1")
SLOT = {"wants_slot": True, "date": "2026-12-29", "slot": "evening"}


def decide(asked="ask_slot", draft=None, parts=None, reason="CUSTOMER_NOT_REACHABLE", now=MONDAY,
           language="en", served=True, contact="", agreed=None, wants_change=False, change_open=False, **changes):
    ndr = Ndr(awb="DLV57", brand="boAt", reason_code=reason, courier_remark="", payment_mode="COD", cod_amount=399, attempted_at=MONDAY,
              address={"line1": "15, Civil Lines", "city": "Hyderabad", "pincode": "500014"},
              items=[{"name": "Trimmer"}])
    return Decider(form(**changes), parts or {}, asked, draft, ndr, language, now,
                   lambda pin: served, contact, agreed, wants_change=wants_change, change_open=change_open).run()


def said(decision):
    return "\n".join(decision.lines)


# ---- slots ----

def test_full_slot_goes_to_the_plan():
    result = decide(intents=["new_slot"], day="tomorrow", slot="evening")
    assert result.asked == "confirm" and not result.confirmed
    assert "Tuesday 29 December, evening" in said(result) and "DLV57" in said(result)


def test_missing_time_then_missing_day():
    result = decide(intents=["new_slot"], day="tomorrow")
    assert result.asked == "ask_time"
    assert decide("ask_time", result.draft, intents=["new_slot"], slot="morning").asked == "confirm"
    assert decide(intents=["new_slot"], slot="morning").asked == "ask_day"


def test_sunday_is_refused_with_other_days():
    result = decide(now=SATURDAY, intents=["new_slot"], day="tomorrow", slot="evening")
    assert result.asked == "ask_day" and "date" not in result.draft
    assert "Sundays" in said(result) and "Monday 28 December" in said(result)
    assert "Sunday 27" not in said(result)
    # The evening they chose is remembered
    result = decide("ask_day", result.draft, now=SATURDAY, intents=["new_slot"], day="monday")
    assert "Monday 28 December, evening" in said(result)


@pytest.mark.parametrize("day,number", [("later", None), ("day_of_month", 5), ("friday", None)])
def test_more_than_three_days_is_refused(day, number):
    result = decide(intents=["new_slot"], day=day, day_of_month=number, slot="evening")
    assert "3 days" in said(result) and result.asked == "ask_day" and not result.flag
    assert decide("ask_day", result.draft, intents=["new_slot"], day="later").flag


def test_time_already_passed_today():
    late = MONDAY.replace(hour=17)
    result = decide(now=late, intents=["new_slot"], day="today", slot="evening")
    assert "too late" in said(result) and result.asked == "ask_day" and "28 December" not in said(result)
    result = decide(intents=["new_slot"], day="today", slot="morning")  # it is 10 am
    assert result.asked == "ask_time" and "afternoon / evening" in said(result)
    assert "Which day suits you: Tuesday" in said(
        decide(intents=["new_slot"], slot="morning"))  # today's morning is gone


def test_open_days_and_slots():
    assert [d.day for d in open_days(SATURDAY)] == [26, 28, 29]
    assert open_slots(SATURDAY.date(), SATURDAY) == ["evening"]
    assert [d.day for d in open_days(SATURDAY.replace(hour=22))] == [28, 29]


def test_any_day_any_time():
    result = decide(intents=["new_slot"], day="any", slot="any")
    assert result.draft["date"] == "2026-12-28" and result.draft["slot"] == "afternoon"


# ---- address ----

def test_full_address_goes_to_the_plan():
    result = decide("ask_address", parts=PLACE, reason="ADDRESS_ISSUE", **FULL)
    assert result.asked == "confirm"
    assert "Flat 302, Shanti Apartments, SBI ATM, Bengaluru, 560038" in said(result)


@pytest.mark.parametrize("gone,asked", [("address", "ask_line1"), ("landmark", "ask_landmark"),
                                        ("pincode", "ask_pincode")])
def test_asks_only_for_what_is_missing(gone, asked):
    parts = {k: v for k, v in PLACE.items() if not k.startswith(gone.upper())}
    result = decide("ask_address", parts=parts, reason="ADDRESS_ISSUE",
                    **{**FULL, gone: [] if gone == "address" else None})
    assert result.asked == asked and len(said(result).splitlines()) == 2 and said(result).startswith("Got it: ")


def test_only_the_pincode_was_wrong():
    result = decide("ask_address", parts={"PINCODE_1": "560038"}, reason="ADDRESS_ISSUE",
                    intents=["fix_address"], pincode="PINCODE_1")
    assert "15, Civil Lines" in said(result)
    result = decide("ask_line1", result.draft, reason="ADDRESS_ISSUE", intents=["yes"])
    assert result.asked == "ask_landmark"
    result = decide("ask_landmark", result.draft, reason="ADDRESS_ISSUE", intents=["no"])
    assert result.asked == "confirm" and "15, Civil Lines, Bengaluru, 560038" in said(result)


def test_no_landmark_said_in_other_words():
    draft = {"fixing_address": True, "line1": "Flat 302", "pincode": "560038"}
    assert decide("ask_landmark", draft, intents=["fix_address"]).asked == "confirm"


def test_missing_house_number_is_asked_once():
    parts = {**PLACE, "ADDRESS_1": "Rose Villa"}
    result = decide("ask_address", parts=parts, reason="ADDRESS_ISSUE", **FULL)
    assert result.asked == "ask_house"
    given = decide("ask_house", result.draft, {"ADDRESS_1": "12"}, "ADDRESS_ISSUE",
                   intents=["fix_address"], address=["ADDRESS_1"])
    assert given.draft["line1"] == "12, Rose Villa"
    assert decide("ask_house", result.draft, reason="ADDRESS_ISSUE", intents=["no"]).asked == "confirm"


def test_bad_and_unserved_pincodes():
    short = decide("ask_address", parts={**PLACE, "PINCODE_1": "40002"}, reason="ADDRESS_ISSUE", **FULL)
    assert short.asked == "ask_pincode" and "6 digits" in said(short)
    fixed = decide("ask_pincode", short.draft, {"PINCODE_1": "400021"}, "ADDRESS_ISSUE",
                   intents=["fix_address"], pincode="PINCODE_1")
    assert fixed.asked == "confirm" and "Mumbai, 400021" in said(fixed)
    far = decide("ask_address", parts=PLACE, reason="ADDRESS_ISSUE", served=False, **FULL)
    assert far.asked == "ask_pincode" and "560038" in said(far) and not far.flag
    assert decide("ask_pincode", far.draft, PLACE, "ADDRESS_ISSUE", served=False,
                  intents=["fix_address"], pincode="PINCODE_1").flag


def test_slot_alone_does_not_skip_a_wrong_address():
    result = decide("ask_address", reason="ADDRESS_ISSUE", intents=["new_slot"], day="tomorrow", slot="evening")
    assert result.asked == "ask_address" and "noted: Tuesday 29 December, evening" in said(result)
    result = decide("ask_address", result.draft, reason="ADDRESS_ISSUE", intents=["address_ok"])
    assert result.asked == "confirm" and "29 December" in said(result)


def test_address_and_slot_together():
    result = decide("ask_address", parts=PLACE, reason="ADDRESS_ISSUE",
                    **{**FULL, "intents": ["fix_address", "new_slot"], "day": "tomorrow", "slot": "morning"})
    assert "Address:" in said(result) and "Tuesday 29 December, morning" in said(result)


# ---- payment, return, discount, abuse, off-topic ----

def test_payment_choices():
    result = decide("ask_payment", reason="COD_NOT_READY", intents=["pay_online"])
    assert result.asked == "confirm" and result.draft == {"prepaid": True}
    result = decide("ask_payment", reason="COD_NOT_READY", intents=["pay_cash"])
    assert result.asked == "ask_day" and "cash ready" in said(result)


@pytest.mark.parametrize("intent,reason", [("return_parcel", "not want"), ("not_ordered", "not ordered")])
def test_return_replaces_the_plan_and_is_confirmed_once(intent, reason):
    result = decide("confirm", SLOT, intents=[intent])
    assert set(result.draft) == {"rto"} and reason in result.draft["rto"]
    assert not result.confirmed and "return your boAt Trimmer order" in said(result)
    assert decide("confirm", result.draft, intents=["yes", "return_parcel"]).confirmed
    assert decide("confirm", result.draft, intents=["return_parcel"]).confirmed  # they insist
    back = decide("confirm", result.draft, intents=["keep_order"])
    assert "rto" not in back.draft and back.asked == "ask_slot"


@pytest.mark.parametrize("language", LANGUAGES)
def test_discount_is_refused_without_a_promise(language):
    result = decide(language=language, intents=["discount_or_refund"])
    assert result.asked == "ask_keep" and result.lines[0] == ASK[language]["no_discount"]
    both = decide(intents=["discount_or_refund", "new_slot"], day="tomorrow", slot="evening")
    assert both.asked == "confirm" and "can't offer" in said(both)


def test_abuse_closes_once_and_changes_nothing():
    result = decide(intents=["abuse"], contact="1800-000")
    assert result.flag and "1800-000" in said(result) and set(result.draft) == {"closed"}
    again = decide("confirm", {**SLOT, **result.draft}, intents=["abuse"])
    assert again.lines == ["I'm still here if you need help with this delivery."]
    assert again.flag and again.asked == "confirm" and again.draft["date"]
    # Angry, but with a real request: help them
    assert decide(intents=["abuse", "new_slot"], day="tomorrow", slot="morning").asked == "confirm"


def test_off_topic_returns_to_the_question():
    result = decide(intents=["off_topic"])
    assert "only help with this delivery" in said(result) and "Which day" in said(result)
    assert "Shall I confirm?" in said(decide("confirm", SLOT, intents=["off_topic"]))


# ---- yes, no and changed minds ----

def test_yes_to_the_plan():
    assert decide("confirm", SLOT, intents=["yes"]).confirmed
    assert decide("confirm", {"prepaid": True}, intents=["yes", "pay_online"]).confirmed


def test_yes_with_a_change_asks_again():
    result = decide("confirm", SLOT, intents=["yes", "new_slot"], slot="morning")
    assert not result.confirmed and "29 December, morning" in said(result)


def test_changed_mind_uses_the_new_choice():
    result = decide("confirm", SLOT, intents=["no", "new_slot"], day="day_after_tomorrow")
    assert result.draft["date"] == "2026-12-30" and not result.confirmed


@pytest.mark.parametrize("asked,intent,expected", [
    ("confirm", "no", "ask_change"), ("ask_keep", "yes", "ask_slot"), ("ask_keep", "no", "confirm"),
    ("ask_slot", "no", "ask_keep"), ("ask_payment", "yes", "ask_payment"), ("ask_payment", "no", "ask_slot"),
    ("ask_address", "yes", "ask_saved"), ("ask_saved", "yes", "ask_slot"), ("ask_saved", "no", "ask_address"), ("agreed", "yes", "agreed"), ("confirm", "unclear", "confirm")])
def test_short_answers(asked, intent, expected):
    result = decide(asked, SLOT if asked == "confirm" else None, intents=[intent])
    assert result.asked == expected and not result.confirmed


def test_unclear_twice_is_flagged():
    first = decide(intents=["unclear"])
    assert not first.flag and decide(draft=first.draft, intents=["unclear"]).flag


# ---- wording ----

def test_every_language_has_every_line_with_the_same_blanks():
    for language in LANGUAGES:
        assert ASK[language].keys() == ASK["en"].keys()
        for key, text in ASK[language].items():
            assert set(re.findall(r"{(\w+)}", text)) == set(re.findall(r"{(\w+)}", ASK["en"][key])), (language, key)


@pytest.mark.parametrize("language", LANGUAGES)
def test_whole_plan_in_each_language(language):
    text = said(decide("ask_address", parts=PLACE, language=language, reason="ADDRESS_ISSUE", **{
        **FULL, "intents": ["fix_address", "new_slot", "pay_online"], "day": "tomorrow", "slot": "morning"}))
    assert text.count("•") == 3 and "29" in text and "560038" in text and "{" not in text


# ---- greetings, single changes ----

@pytest.mark.parametrize("intent,start", [
    ("greeting", "Hello!"), ("how_are_you", "I'm doing well"), ("thanks", "You're welcome!")])
def test_friendly_messages_get_a_friendly_answer(intent, start):
    result = decide("ask_payment", reason="COD_NOT_READY", intents=[intent])
    assert said(result).startswith(start) and "pay online" in said(result) and "only help" not in said(result)


def test_can_i_pay_online_gets_a_yes_and_one_sentence():
    text = said(decide("ask_payment", reason="COD_NOT_READY", intents=["pay_online"]))
    assert text.startswith("Sure, you can pay online.") and "•" not in text and "DLV57" in text


# ---- Stage 6: only a clear yes counts ----

@pytest.mark.parametrize("extra", ["discount_or_refund", "no", "fix_address"])
def test_a_yes_with_a_condition_is_not_a_yes(extra):
    assert not decide("confirm", SLOT, intents=["yes", extra]).confirmed


@pytest.mark.parametrize("asked", ["ask_slot", "ask_keep", "ask_time", "ask_payment", "ask_address"])
def test_yes_to_anything_else_confirms_nothing(asked):
    assert not decide(asked, SLOT, intents=["yes"]).confirmed


def test_yes_that_comes_too_late():
    result = decide("confirm", SLOT, now=MONDAY.replace(day=29, hour=17), intents=["yes"])
    assert not result.confirmed and result.asked == "ask_day" and "too late" in said(result)
    assert "date" not in result.draft and result.draft["slot"] == "evening"


AGREED = {"date": "2026-12-29", "slot": "evening"}


@pytest.mark.parametrize("change", [
    dict(intents=["return_parcel"]), dict(intents=["no"])])
def test_changing_a_confirmed_plan_goes_to_a_person(change):
    result = decide("agreed", {}, agreed=AGREED, **change)
    assert result.flag and result.asked == "agreed" and "team member" in said(result)


def test_repeating_a_confirmed_plan_changes_nothing():
    result = decide("agreed", {}, agreed=AGREED, intents=["new_slot"], day="tomorrow", slot="evening")
    assert not result.flag and not result.confirmed and result.asked == "agreed"


def test_adding_to_a_confirmed_plan_is_fine():
    result = decide("agreed", {}, agreed={"prepaid": True}, intents=["new_slot"], day="tomorrow", slot="evening")
    assert result.asked == "confirm" and not result.flag


def test_quiet_after_a_confirmed_plan():
    assert decide("agreed", {}, agreed=AGREED, intents=["yes"]).lines == ["That's already saved, so there's nothing more to do."]
    assert said(decide("agreed", {}, agreed=AGREED, intents=["thanks"])) == "You're welcome!"


def test_small_talk_does_not_repeat_the_whole_plan():
    text = said(decide("confirm", SLOT, intents=["greeting", "how_are_you"]))
    assert text.startswith("I'm doing well") and text.endswith("Shall I confirm the plan above?")
    assert "DLV57" not in text
    # and a yes after that still counts
    assert decide("confirm", SLOT, intents=["yes"]).confirmed


def test_yes_to_which_day_asks_them_to_choose():
    result = decide("ask_slot", intents=["yes"])
    assert said(result).startswith("Sure! Please choose one:") and result.asked == "ask_slot"


# ---- fixes from the whole-chat scores (Stage 11) ----

def test_correct_is_a_yes_only_to_a_plan_that_is_just_an_address():
    address = {"line1": "Flat 302", "landmark": "SBI ATM", "pincode": "560038"}
    assert decide("confirm", address, intents=["address_ok"]).confirmed
    assert not decide("confirm", {**address, **SLOT}, intents=["address_ok"]).confirmed
    assert not decide("confirm", SLOT, intents=["address_ok"]).confirmed
    assert not decide("confirm", address, intents=["address_ok", "question"], questions=["amount"]).confirmed


def test_only_the_house_number_is_corrected():
    draft = {"line1": "house 5, Old Colony", "landmark": "SBI ATM", "pincode": "560038"}
    result = decide("confirm", draft, {"ADDRESS_1": "house 15"}, intents=["no", "fix_address"], address=["ADDRESS_1"])
    assert result.draft["line1"] == "house 15, Old Colony" and not result.confirmed


def test_any_day_moves_to_a_day_with_the_time_they_want():
    first = decide(intents=["new_slot"], day="any", now=MONDAY.replace(hour=15))
    result = decide(first.asked, first.draft, intents=["new_slot"], slot="morning", now=MONDAY.replace(hour=15))
    assert (result.draft["date"], result.draft["slot"]) == ("2026-12-29", "morning")


# ---- confused customers ----

CITY_PLACE = {"ADDRESS_1": "84 street, banglore, shima mall", "PINCODE_1": "302031"}
CITY_FORM = dict(intents=["fix_address"], address=["ADDRESS_1"], pincode="PINCODE_1")


def address_chat(asked="ask_address", draft=None, parts=None, **changes):
    return decide(asked, draft, parts, reason="ADDRESS_ISSUE", **changes)


def test_city_and_pincode_must_match():
    asked = address_chat(parts=CITY_PLACE, **CITY_FORM)
    assert asked.asked == "ask_city" and "302031 is in Jaipur, but you wrote Bengaluru" in said(asked)
    jaipur = address_chat("ask_city", asked.draft, {"CITY_1": "jaipur"}, intents=["unclear"])
    assert jaipur.asked == "confirm" and "84 street, shima mall, Jaipur, 302031" in said(jaipur)
    bengaluru = address_chat("ask_city", asked.draft, {"CITY_1": "bangalore"}, intents=["fix_address"], city="CITY_1")
    assert bengaluru.asked == "ask_pincode"
    done = address_chat("ask_pincode", bengaluru.draft, {"PINCODE_1": "560034"}, intents=["fix_address"], pincode="PINCODE_1")
    assert "84 street, shima mall, Bengaluru, 560034" in said(done)
    both = address_chat("ask_city", asked.draft, {"CITY_1": "jaipur", "CITY_2": "bangalore"}, intents=["fix_address"])
    assert both.asked == "ask_city"
    both = address_chat("ask_city", asked.draft, {"CITY_1": "jaipur", "CITY_2": "bangalore"}, intents=["fix_address"], city="CITY_1")
    assert both.asked == "confirm"


def test_city_is_asked_when_the_pincode_does_not_tell():
    asked = address_chat(parts={"ADDRESS_1": "Flat 9, Lake View", "LANDMARK_1": "Axis Bank", "PINCODE_1": "440010"},
                         intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1", pincode="PINCODE_1")
    assert asked.asked == "ask_which_city"
    done = address_chat("ask_which_city", asked.draft, {"WORDS_1": "nagpur"}, intents=["fix_address"], address=["WORDS_1"])
    assert "Flat 9, Lake View, Axis Bank, Nagpur, 440010" in said(done)


def test_no_pincode_is_helped_then_goes_to_a_person_and_never_to_a_return():
    first = address_chat(intents=["no_pincode"])
    assert "searching online" in said(first) and "return" not in said(first) and "pincode?" not in said(first)
    rest = address_chat(first.asked, first.draft, {k: v for k, v in PLACE.items() if k != "PINCODE_1"}, intents=["fix_address"], address=["ADDRESS_1"], landmark="LANDMARK_1")
    assert rest.asked == "ask_pincode"
    second = address_chat("ask_pincode", rest.draft, intents=["no_pincode"])
    assert second.flag and "team member" in said(second)
    help_me = address_chat(intents=["no", "question"], questions=["other"])
    assert help_me.asked == "ask_address"


@pytest.mark.parametrize("asked,reason,start", [
    ("ask_address", "ADDRESS_ISSUE", "The courier couldn't find"), ("ask_slot", "CUSTOMER_NOT_REACHABLE", "Tell us when"),
    ("ask_payment", "COD_NOT_READY", "paid for in cash"), ("ask_keep", "CUSTOMER_REFUSED", "still want it")])
def test_confused_customers_get_an_explanation(asked, reason, start):
    result = decide(asked, reason=reason, intents=["confused"])
    assert start in said(result) and result.asked == asked and not result.flag
    assert decide(asked, {"confused": 2}, reason=reason, intents=["confused"]).flag


def test_small_talk_after_booking_is_short_and_never_silent():
    agreed = {"date": "2026-12-29", "slot": "evening"}
    first = decide("agreed", intents=["greeting"], agreed=agreed)
    assert said(first) == "Hello! Your delivery is planned for Tuesday 29 December, evening. Do you need help with it?"
    second = decide("agreed", first.draft, intents=["are_you_there"], agreed=agreed)
    assert said(second) == "Yes, I'm here to help with this delivery."
    assert said(decide("agreed", second.draft, intents=["greeting"], agreed=agreed)) == "Hello! How can I help with your delivery?"
    assert said(decide("agreed", second.draft, intents=["thanks"], agreed=agreed)) == "You're welcome!"


def test_whole_new_address_when_we_only_asked_for_a_landmark():
    draft = {"fixing_address": True, "line1": "77 Purani Haveli"}
    parts = {"ADDRESS_1": "84 street", "CITY_1": "banglore", "WORDS_1": "shima mall", "PINCODE_1": "560034"}
    result = address_chat("ask_landmark", draft, parts, intents=["fix_address"], city="CITY_1",
                          landmark="ADDRESS_1", pincode="PINCODE_1")
    assert "\n84 street, shima mall, Bengaluru, 560034" in said(result)
    assert result.draft["landmark"] == "shima mall"


def test_todays_name_means_today_while_it_can_be_booked():
    early = decide(intents=["new_slot"], day="monday", slot="evening")
    assert early.draft["date"] == "2026-12-28"
    late = decide(intents=["new_slot"], day="monday", now=MONDAY.replace(hour=20))
    assert "3 days" in said(late)


# ---- a more natural chat ----

def test_language_problem_starts_again_and_asks_nothing_new():
    result = decide(intents=["language_problem"], reason="FUTURE_DELIVERY_REQUESTED")
    assert result.asked == "ask_slot" and said(result).startswith("Sure, let's talk in English.")
    assert "boAt Trimmer order" in said(result) and "address" not in said(result)


def test_two_failed_pincodes_go_to_a_person_and_a_guess_is_checked():
    def pin(draft, code, served):
        return address_chat("ask_pincode", draft, {"PINCODE_1": code}, intents=["fix_address"], pincode="PINCODE_1", served=served)
    draft = {"fixing_address": True, "line1": "Flat 302", "landmark": "SBI ATM"}
    first = pin(draft, "204567", False)
    assert "team member" not in said(first) and not first.flag
    second = pin(first.draft, "463049", False)
    assert second.flag and said(second).startswith("That pincode doesn't work, so I've asked a team member")
    waiting = address_chat("ask_pincode", second.draft, intents=["greeting"])
    assert "Our team is finding your pincode" in said(waiting)
    found = pin(waiting.draft, "400081", True)
    assert found.asked == "confirm" and "make sure pincode 400081 is right" in said(found)


def test_a_repeated_question_is_shorter():
    first = address_chat("ask_landmark", {"fixing_address": True, "line1": "Flat 302"}, intents=["greeting"])
    assert "Which landmark is near you?" in said(first)
    second = address_chat("ask_landmark", {**first.draft, "same": 0}, intents=["greeting"])
    assert "Is there a landmark nearby" in said(second)


def test_excuses_are_acknowledged_and_notes_do_not_block_a_booking():
    assert "Thanks for telling us" in said(decide(intents=["explains"]))
    assert decide("confirm", SLOT, intents=["yes", "delivery_note"]).confirmed
    assert decide(intents=["delivery_note"]).asked == "ask_slot"


def test_a_time_without_a_day_is_acknowledged():
    result = decide(intents=["new_slot"], slot="evening")
    assert result.asked == "ask_day" and said(result).startswith("Got it: evening.")


def test_a_goodbye_ends_the_chat_and_later_does_not_push():
    end = decide("agreed", {}, agreed=AGREED, intents=["friendly"])
    assert said(end) == "Thank you! Have a good day."
    middle = decide(intents=["friendly"])
    assert said(middle).startswith("Thank you!") and middle.asked == "ask_slot"
    later = decide("confirm", SLOT, intents=["not_now"])
    assert "take your time" in said(later) and later.asked == "confirm" and not later.confirmed
    assert decide("confirm", later.draft, intents=["yes"]).confirmed


def test_a_change_after_booking_is_asked_for_and_remembered():
    which = decide("agreed", {}, agreed=AGREED, intents=["new_slot"], wants_change=True)
    assert said(which).startswith("Sure. Which day and time") and not which.flag
    change = decide("agreed", which.draft, agreed=AGREED, intents=["new_slot"], day="wednesday", slot="morning")
    assert change.flag == "Customer wants to change a confirmed plan" and not change.confirmed
    assert "to change it to Wednesday 30 December, morning" in said(change)
    for intent in ("greeting", "yes"):  # neither may say that everything is done
        later = decide("agreed", change.draft, agreed=AGREED, intents=[intent], change_open=True)
        assert "checking your change to Wednesday 30 December, morning" in said(later)
        assert "stays planned for Tuesday 29 December, evening" in said(later) and later.draft["change"]
    only_time = decide("agreed", {}, agreed=AGREED, intents=["new_slot"], slot="morning")
    assert "Tuesday 29 December, morning" in said(only_time)


def test_frustration_is_not_abuse():
    first = decide(intents=["frustrated"])
    assert "haven't been much help" in said(first) and first.asked == "ask_slot" and not first.flag and "Which day" in said(first)
    assert decide(draft=first.draft, intents=["frustrated"]).flag


# ---- difficult customers (docs/to_fix.md, 27 December) ----

@pytest.mark.parametrize("asked", ["ask_address", "ask_landmark", "ask_house", "ask_pincode"])
def test_they_can_go_back_to_the_saved_address(asked):
    draft = {**SLOT, "fixing_address": True, "line1": "Flat 9", "times": {"ask_address": 1}}
    result = decide(asked, draft, reason="FUTURE_DELIVERY_REQUESTED", intents=["address_ok"])
    assert result.asked == "confirm" and "line1" not in result.draft
    assert "15, Civil Lines, Hyderabad, 500014" in said(result) and "Tuesday 29 December, evening" in said(result)


def test_yes_does_not_mean_the_failed_address_is_right():
    result = decide("ask_address", reason="ADDRESS_ISSUE", intents=["yes"])
    assert result.asked == "ask_saved" and "15, Civil Lines" in said(result) and "address_ok" not in result.draft
    booked = decide("ask_saved", result.draft, reason="ADDRESS_ISSUE", intents=["yes", "new_slot"], day="tomorrow", slot="evening")
    assert booked.asked == "confirm" and "Address: 15, Civil Lines" in said(booked)
    assert decide("ask_saved", result.draft, reason="ADDRESS_ISSUE", intents=["no"]).asked == "ask_address"


def test_only_yes_gets_a_suggestion_but_no_booking():
    first = decide("ask_time", {"wants_slot": True, "date": "2026-12-29"}, intents=["yes"])
    second = decide("ask_time", first.draft, intents=["yes"])
    assert "choose" in said(first) and first.asked == "ask_time"
    assert second.asked == "confirm" and not second.confirmed and "earliest" in said(second)
    assert "Tuesday 29 December, morning" in said(second)


def test_the_same_question_is_not_asked_a_third_time():
    draft = {"fixing_address": True, "line1": "Flat 9", "landmark": "SBI ATM", "pincode": "560038", "said_city": "Pune"}
    first = decide("ask_city", draft, intents=["unclear"])
    second = decide("ask_city", first.draft, intents=["unclear"])
    assert not first.flag and "Which city" in said(first)
    assert second.flag and "Which city" not in said(second) and "same thing" in said(second)


def test_a_question_does_not_count_as_a_failed_answer_but_ours_is_not_repeated_forever():
    result = decide(intents=["question"], questions=["amount"])
    assert result.lines and not result.flag
    result = decide(result.asked, result.draft, intents=["question"], questions=["amount"])
    assert not result.lines and not result.flag  # the answer itself is added by the agent


def test_today_on_a_sunday():
    result = decide(now=SATURDAY.replace(day=27), intents=["new_slot"], day="today")
    assert "Today is Sunday" in said(result) and result.asked == "ask_day"


def test_an_insult_gets_no_final_goodbye():
    assert "trouble you further" not in said(decide(intents=["abuse"]))


def test_a_new_house_number_keeps_the_street():
    draft = {"fixing_address": True, "line1": "19 Park Street", "landmark": "FC Road", "pincode": "411001", "city": "Pune"}
    result = decide("confirm", draft, {"ADDRESS_1": "91"}, intents=["fix_address"], address=["ADDRESS_1"])
    assert result.draft["line1"] == "91 Park Street"


def test_two_hellos_do_not_use_up_the_customers_answers():
    first = decide("ask_slot", intents=["greeting"])
    second = decide("ask_slot", first.draft, intents=["greeting"])
    assert len(second.lines) == 2  # hello, and what we need
    yes = decide("ask_slot", second.draft, intents=["yes"])
    text = "\n".join(yes.lines)
    assert "still here" not in text and not text.rstrip().endswith(":") and not yes.flag


def test_never_choose_one_without_choices():
    draft = {}
    for _ in range(4):
        result = decide("ask_slot", draft, intents=["yes"])
        draft = result.draft
        assert not "\n".join(result.lines).rstrip().endswith("choose one:")
        if result.asked != "ask_slot":
            break


@pytest.mark.parametrize("intents,asked", [(["yes", "cannot_do"], "confirm"), (["cannot_do"], "confirm"), (["no", "cannot_do"], "ask_keep"),
                                           (["return_parcel", "cannot_do"], "ask_keep")])
def test_asking_for_more_is_not_a_yes_and_keeps_the_plan(intents, asked):
    plan = {"date": "2026-12-29", "slot": "morning"}
    result = decide("confirm", plan, intents=intents)
    assert not result.confirmed and result.asked == asked
    assert "rto" not in result.draft and result.draft["slot"] == "morning"


def test_a_new_pincode_keeps_the_new_street():
    first = decide("ask_slot", {"address_ok": True}, {"ADDRESS_1": "10 Hill Road", "LANDMARK_1": "Lucky Hotel"}, intents=["fix_address"],
                   address=["ADDRESS_1"], landmark="LANDMARK_1")
    then = decide(first.asked, first.draft, {"PINCODE_1": "500001"}, intents=["fix_address"], pincode="PINCODE_1")
    assert then.draft["line1"] == "10 Hill Road"
