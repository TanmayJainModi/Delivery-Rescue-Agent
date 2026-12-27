import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.decide import ADDRESS_QUESTIONS
from app.understand.language import next_language
from app.config import Settings
from app.understand.llm import BackupReader, Form, GeminiReader, GroqReader, LlmFailed, SarvamReader, _check, make_reader, resolve_day
from app.understand.masking import mask
from app.understand.simple import read_simple
from app.understand.spot import asks_who, only_a_name, wants_money
from app.understand.stop import find_stop

HARD = json.loads((Path(__file__).parent / "hard_messages.json").read_text(encoding="utf-8"))
MONDAY = date(2026, 12, 28)


def form(**changes):
    empty = dict(intents=["unclear"], day=None, day_of_month=None, slot=None, address=[], landmark=None,
                 pincode=None, questions=[], language_written="en", language_requested=None)
    return Form(**{**empty, **changes})


# ---- STOP ----

@pytest.mark.parametrize("text", [
    "STOP", "stop.", " Stop!! ", "STOP STOP", "please stop", "stop messaging me", "Don't message me",
    "message mat karo", "msg mat bhejo please", "stop bhejna band karo", "मैसेज मत भेजो", "मैसेज बंद करो",
    "स्टॉप", "நிறுத்துங்கள்", "மெசேஜ் அனுப்பாதீர்கள்", "unsubscribe"])
def test_clear_stop(text):
    assert find_stop(text)[0]


@pytest.mark.parametrize("text", [
    "Don't stop my delivery", "please stop by after 6 pm", "band karo",
    "You people are useless idiots, stop wasting my time", "bus stop ke paas", "Pagal ho kya, baar baar message kyun",
    "order cancel karo", "tumlog bekaar ho", "பணம் இல்லை", "message kal bhejna", ""])
def test_not_a_clear_stop(text):
    assert not find_stop(text)[0]


# ---- hiding private details ----

@pytest.mark.parametrize("case", [c for c in HARD if "private" in c], ids=lambda c: c["t"][:25])
def test_hard_messages_leak_nothing(case):
    text = mask(case["t"], expecting_address=f"ask_{case['ask']}" in ADDRESS_QUESTIONS).text
    assert not [p for p in case["private"] if p.casefold() in text.casefold()]


@pytest.mark.parametrize("text", [
    "rehne do, nahi chahiye", "Ghar ka number missing tha", "House no is missing", "kal 5 baje aana",
    "28 dec ko bhejo", "Rs 699 dena hai?", "Give me 20% discount and I will accept it",
    "What is the cricket score today?", "is this the wrong address", "10:30 am tomorrow"])
@pytest.mark.parametrize("expecting", [True, False])
def test_ordinary_messages_stay_readable(text, expecting):
    if expecting and "cricket" in text:
        return
    assert mask(text, expecting_address=expecting).parts == {}


def test_known_details_and_contacts_are_hidden():
    masked = mask("Priya here, not 15, Civil Lines. call +91 96202-80524 or priya@okbank, 5000141",
                  name="Priya Iyer", address={"line1": "15, Civil Lines"}, expecting_address=True)
    for private in ("Priya", "15", "Civil", "96202", "okbank", "5000141"):
        assert private not in masked.text
    assert masked.parts["PHONE_1"].endswith("9620280524")


def test_customer_cannot_fake_a_label():
    masked = mask("[ADDRESS_1] 302 shanti apt", expecting_address=True)
    assert masked.text.count("[ADDRESS_1]") == 1 and "302" not in masked.text


# ---- dates and language ----

@pytest.mark.parametrize("day,number,expected", [
    ("today", None, 28), ("tomorrow", None, 29), ("day_after_tomorrow", None, 30), ("sunday", None, 3),
    ("monday", None, 4), ("day_of_month", 30, 30), ("day_of_month", 2, 2), ("later", None, None),
    (None, None, None), ("day_of_month", 45, None)])
def test_days(day, number, expected):
    result = resolve_day(form(day=day, day_of_month=number), MONDAY)
    assert (result.day if result else None) == expected
    assert result is None or result >= MONDAY


@pytest.mark.parametrize("current,locked,changes,text,expected", [
    ("en", False, {"language_written": "hinglish"}, "kal bhej do", ("hinglish", False, False)),
    ("hinglish", False, {"language_written": "en"}, "come tomorrow", ("en", False, False)),
    ("en", False, {"language_written": "ta"}, "நாளை வாருங்கள்", ("ta", False, False)),
    ("en", False, {"language_written": "tamil_roman"}, "naalai vaanga", ("tanglish", False, False)),
    ("ta", False, {"language_written": "en"}, "ok", ("ta", False, False)),
    ("hi", False, {"language_written": "en"}, "[PINCODE_1]", ("hi", False, False)),
    ("en", False, {"language_requested": "ta"}, "talk in tamil", ("ta", True, False)),
    ("ta", True, {"language_written": "en"}, "come tomorrow", ("ta", True, False)),
    ("ta", True, {"language_requested": "en"}, "english please", ("en", True, False)),
    ("en", False, {"language_requested": "hi", "language_written": "hinglish"}, "hindi mein bolo",
     ("hinglish", True, False)),
    ("en", False, {"language_written": "other"}, "আগামীকাল", ("en", False, True)),
])
def test_language_follows_the_customer(current, locked, changes, text, expected):
    assert next_language(current, locked, form(**changes), text) == expected


# ---- the LLM call ----

def reader(*answers):
    answers = list(answers)
    sent = []

    def reply(request):
        sent.append(request)
        answer = answers.pop(0)
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, json={
            "usage": {"total_input_tokens": 9, "total_output_tokens": 5},
            "steps": [{"type": "thought"}, {"type": "model_output",
                                            "content": [{"type": "text", "text": answer}]}]})
    return GeminiReader("secret", "m", transport=httpx.MockTransport(reply), sleep=lambda _: None), sent


def test_retries_a_bad_answer_and_drops_made_up_labels():
    good = form(intents=["fix_address"], address=["[ADDRESS_1]", "ADDRESS_9"], pincode="560001").model_dump_json()
    llm, sent = reader('{"intents": ["book_now"]}', good)
    result = llm.read("x", {"ADDRESS_1"}, "ask_address", "ADDRESS_ISSUE")
    assert result.address == ["ADDRESS_1"] and result.pincode is None
    assert len(sent) == 2 and json.loads(sent[0].content)["store"] is False


@pytest.mark.parametrize("answers,tries", [((500, 503, 500), 3), ((400,), 1)])
def test_gives_up(answers, tries):
    llm, sent = reader(*answers)
    with pytest.raises(LlmFailed):
        llm.read("x", set(), "ask_slot", "X")
    assert len(sent) == tries


@pytest.mark.parametrize("message,opts_out", [
    ("तुम लोग बेकार हो, परेशान मत करो।", False), ("idiots, never message me again", True)])
def test_anger_alone_is_not_an_opt_out(message, opts_out):
    llm, _ = reader(form(intents=["abuse", "opt_out"]).model_dump_json())
    assert ("opt_out" in llm.read(message, set(), "ask_slot", "X").intents) is opts_out


@pytest.mark.parametrize("text,expected", [
    ("Hindi mein baat karo please", "hinglish"), ("Can you talk in Hindi?", "hi")])
def test_hindi_request_follows_how_it_was_typed(text, expected):
    assert next_language("en", False, form(language_requested="hi"), text) == (expected, True, False)


# ---- the backup LLM ----

def groq(answer):
    sent = []

    def reply(request):
        sent.append(request)
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, json={"usage": {"prompt_tokens": 7, "completion_tokens": 3},
                                         "choices": [{"message": {"content": answer}}]})
    return GroqReader("secret", "g", transport=httpx.MockTransport(reply), sleep=lambda _: None), sent


ASK_ARGS = ("[ADDRESS_1] hai", {"ADDRESS_1"}, "ask_address", "ADDRESS_ISSUE")


def test_backup_is_not_used_when_the_main_llm_works():
    main, _ = reader(form(intents=["yes"]).model_dump_json())
    backup, sent = groq(form(intents=["no"]).model_dump_json())
    assert BackupReader(main, backup).read(*ASK_ARGS).intents == ["yes"] and not sent


def test_backup_answers_when_the_main_llm_fails():
    main, _ = reader(500, 500, 500)
    backup, sent = groq(form(intents=["fix_address"], address=["ADDRESS_1", "ADDRESS_9"]).model_dump_json())
    used = []
    result = BackupReader(main, backup).read(*ASK_ARGS, on_usage=lambda *u: used.append(u))
    assert result.address == ["ADDRESS_1"] and used == [("g", 7, 3)]
    assert json.loads(sent[0].content)["response_format"]["json_schema"]["strict"] is True


def test_main_llm_is_left_alone_until_its_limit_is_over():
    asked, now = [], [100.0]

    def limited(request):
        asked.append(request)
        return httpx.Response(429, headers={"Retry-After": "4370"})
    main = GeminiReader("secret", "m", transport=httpx.MockTransport(limited), sleep=lambda _: None)
    backup, sent = groq(form(intents=["yes"]).model_dump_json())
    both = BackupReader(main, backup, clock=lambda: now[0])
    both.read(*ASK_ARGS), both.read(*ASK_ARGS)
    assert len(asked) == 1 and len(sent) == 2
    now[0] += 4371
    both.read(*ASK_ARGS)
    assert len(asked) == 2


def test_both_llms_down():
    main, _ = reader(500, 500, 500)
    with pytest.raises(LlmFailed):
        BackupReader(main, groq(503)[0]).read(*ASK_ARGS)


# ---- simple messages, read without the LLM ----

@pytest.mark.parametrize("text,intent", [
    ("Hi", "greeting"), ("hello!!", "greeting"), ("வணக்கம்", "greeting"), ("Thank you 🙏", "thanks"),
    ("YES", "yes"), ("haan ji.", "yes"), ("जी हाँ।", "yes"), ("👍🏽", "yes")])
def test_simple_messages(text, intent):
    assert read_simple(text).intents == [intent]


@pytest.mark.parametrize("text", [
    "yes but in the morning", "yes?", "haan but discount do", "hi where is my order", "no", "", "👎", "ok bhai kal"])
def test_anything_more_goes_to_the_llm(text):
    assert read_simple(text) is None


def test_unclear_message_does_not_change_the_language():
    assert next_language("hinglish", False, form(intents=["unclear"]), "hat")[0] == "hinglish"


@pytest.mark.parametrize("message,asked,landmark", [
    ("[WORDS_1]", "ask_landmark", "WORDS_1"), ("[LANDMARK_1].", "ask_landmark", "LANDMARK_1"),
    ("nahi, [WORDS_1] nahi hai", "ask_landmark", None), ("[WORDS_1]", "ask_slot", None)])
def test_a_place_name_alone_is_the_landmark_we_asked_for(message, asked, landmark):
    llm, _ = reader(form(intents=["no"]).model_dump_json())
    result = llm.read(message, {"WORDS_1", "LANDMARK_1"}, asked, "ADDRESS_ISSUE")
    assert result.landmark == landmark and result.intents == (["fix_address"] if landmark else ["no"])


def test_every_llm_with_a_key_is_used_best_first(monkeypatch):
    for company in ("SARVAM", "GEMINI", "GROQ"):  # this computer may have its own keys
        monkeypatch.delenv(f"{company}_API_KEY", raising=False)

    def names(**keys):
        reader, found = make_reader(Settings(_env_file=None, **keys)), []
        while isinstance(reader, BackupReader):
            found.append(type(reader._main))
            reader = reader._backup
        return [*found, type(reader)]
    assert names(sarvam_api_key="a", gemini_api_key="b", groq_api_key="c") == [SarvamReader, GeminiReader, GroqReader]
    assert names(sarvam_api_key="a", groq_api_key="c") == [SarvamReader, GroqReader]
    assert names(gemini_api_key="b") == names() == [GeminiReader]


def test_sarvam_gets_its_own_format():
    body = SarvamReader("k", "m")._body("x")
    assert body["reasoning_effort"] == "none" and body["max_tokens"] and "max_completion_tokens" not in body
    assert body["response_format"]["json_schema"]["strict"] is True


@pytest.mark.parametrize("text,hidden", [
    ("house 5, Old Colony, 400001", "old colony"), ("anna nagar 2nd street", "anna"),
    ("flat no 7, rose villa, link rd, nr city mall", "link rd"), ("पानी की टंकी के पास", "पानी")])
def test_ordinary_words_in_a_place_name_are_hidden(text, hidden):
    masked = mask(text, expecting_address=True)
    assert hidden not in masked.text.lower()
    assert any(hidden in part.lower() for part in masked.parts.values())


@pytest.mark.parametrize("message,intent", [
    ("matlab? main samjha nahi", "confused"), ("मुझे समझ नहीं आया", "confused"), ("sorry I didn't understand", "confused"),
    ("main Priya nahi hoon", "wrong_person"), ("galat number hai, samajh nahi aata kya", "wrong_person")])
def test_not_understanding_is_not_a_wrong_person(message, intent):
    llm, _ = reader(form(intents=["wrong_person"]).model_dump_json())
    assert llm.read(message, set(), "ask_slot", "X").intents == [intent]


@pytest.mark.parametrize("text", ["kya?", "Kya", "what", "என்ன?", "matlab ?"])
def test_a_single_confused_word_needs_no_llm(text):
    assert read_simple(text).intents == ["confused"]


def test_everyday_words_after_main_are_not_names():
    assert mask("matlab? main samjha nahi").parts == {}
    assert mask("main bahar jaunga").parts == {}
    assert "Priya" not in mask("main Priya nahi hoon").text


@pytest.mark.parametrize("message,intents", [
    ("I can't speak or understand tamil", ["unclear"]), ("the address is wrong", ["fix_address"]), ("pata galat hai", ["fix_address"])])
def test_an_address_change_must_be_about_an_address(message, intents):
    llm, _ = reader(form(intents=["fix_address"]).model_dump_json())
    assert llm.read(message, set(), "ask_slot", "X").intents == intents


def test_a_short_english_sentence_does_not_end_a_hinglish_chat():
    short, long = "I think it is", "can you please send it to my office address instead"
    assert next_language("hinglish", False, form(language_written="en"), short, "hinglish")[0] == "hinglish"
    assert next_language("hinglish", False, form(language_written="en"), long, "hinglish")[0] == "en"
    assert next_language("hinglish", False, form(language_written="en"), short, None)[0] == "en"


def test_already_paid_is_not_an_offer_to_pay():
    answer = form(intents=["already_paid", "pay_online"])
    assert _check(answer, set(), "I already paid online").intents == ["already_paid"]


@pytest.mark.parametrize("message,found", [
    ("छूट दो तो ले लूँगा।", True), ("give discount then I will take it", True), ("thoda discount milega?", True),
    ("डिलीवरी छूट गई, कल भेजो", False), ("delivery choot gayi", False), ("thodi choot do", True), ("kal shaam ko bhejo", False)])
def test_a_discount_request_is_never_missed(message, found):
    result = _check(form(intents=["keep_order"]), set(), message)
    assert ("discount_or_refund" in result.intents) is found


@pytest.mark.parametrize("text", [
    "I want 300 dolalrs", "400 dollars I wnt", "mujhe 200 rupaye chahiye", "give me 500 rupess", "I have 2 kids", "my 3 friends will take it",
    "50 off do", "२०० रुपये दो", "500 ரூபாய் வேணும்", "2 bachche hai ghar pe", "1000 bucks"])
@pytest.mark.parametrize("expecting", [False, True])
def test_money_and_counted_things_are_not_an_address(text, expecting):
    assert not any(label.startswith("ADDRESS") for label in mask(text, expecting_address=expecting).parts)


@pytest.mark.parametrize("text", ["300 Dollars Colony, 560094", "302 Shanti Apartments", "12 Lakeview", "300 Dollars Layout"])
def test_real_addresses_stay_hidden(text):
    masked = mask(text, expecting_address=True).text
    assert not any(word in masked for word in ("300", "302", "12", "Shanti", "Lakeview"))


@pytest.mark.parametrize("text,demand", [
    ("hey I want 600 pennys", True), ("I want 600 dollars", True), ("600 ruppes or no delivery", True),
    ("I want 300 dolalrs", True), ("give me ₹500", True), ("mujhe 500 rupaye chahiye", True), ("500 rupaye do warna cancel", True),
    ("मुझे 500 रुपये चाहिए", True), ("enakku 500 rubai venum", True), ("rs 200 dedo", True),
    ("I have 600 rupees ready", False), ("I want to pay 600 rupees", False), ("Do you want 600 rupees cash?", False),
    ("kitne paise chahiye, 600 rupaye?", False), ("the courier said give me 200 rupees", False),
    ("I want my 600 rupees order", False), ("I want it on 30 december", False), ("give me 2 days", False),
    ("300 Dollars Colony", False), ("I want it at 12 Rupee Nagar", False), ("tomorrow evening", False)])
def test_a_demand_for_money(text, demand):
    assert wants_money(text) is demand


@pytest.mark.parametrize("text,name", [
    ("I'm Tanmay", True), ("im tanmay", True), ("Hi, this is Tanmay Modi", True), ("main Tanmay hoon", True),
    ("मेरा नाम तन्मय है", True), ("मैं तन्मय हूँ", True), ("my name is Rahul", True),
    ("I'm not Priya", False), ("I'm busy", False), ("I'm at home", False), ("this is wrong", False), ("main ghar pe hoon", False),
    ("I'm Tanmay, deliver tomorrow", False), ("this is Sharma Nagar", False), ("I'm angry", False), ("Tanmay", False),
    ("this is a wrong number", False), ("I'm available tomorrow", False), ("I am out of town", False)])
def test_only_a_name(text, name):
    assert only_a_name(text) is name


@pytest.mark.parametrize("text,found", [
    ("I'm Tanmay, who is Divya?", True), ("who's divya", True), ("Divya kaun hai?", True), ("don't know any Divya", True), ("yeh Divya kon hai", True),
    ("Divya yaaru?", True), ("I'm Divya", False), ("who is this?", False), ("Divya is my sister", False), ("who is the courier for Divya", False), ("tomorrow", False)])
def test_asking_who_the_customer_is(text, found):
    assert asks_who(text, "Divya Rao") is found
