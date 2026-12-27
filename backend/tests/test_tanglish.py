"""Tamil in English letters: understood, answered the same way, and private details hidden."""
import string

import pytest

from app.ask import ASK, DAY_NAMES, MONTH_NAMES, SLOT_NAMES
from app.first_messages import TEXT
from app.replies import REPLIES
from app.understand.language import next_language
from app.understand.masking import mask
from app.understand.simple import read_simple
from app.understand.stop import find_stop
from test_decide import decide, said
from test_understand import form


@pytest.mark.parametrize("texts", [ASK, REPLIES, TEXT, DAY_NAMES, MONTH_NAMES, SLOT_NAMES])
def test_every_language_has_every_message_with_the_same_blanks(texts):
    def blanks(value):
        return {name for _, name, _, _ in string.Formatter().parse(value) if name} if isinstance(value, str) else None
    for language, own in texts.items():
        if isinstance(own, list):
            assert len(own) == len(texts["en"])
            continue
        assert set(texts["en"]) - set(own) <= {"languages"}, language  # said in English only
        for key, value in own.items():
            assert blanks(value) == blanks(texts["en"][key]), (language, key)
    assert "tanglish" in texts


@pytest.mark.parametrize("written,requested,text,expected", [
    ("tamil_roman", None, "naalai vaanga", "tanglish"), ("ta", None, "seri pannunga", "tanglish"),
    ("ta", None, "நாளை வாங்க", "ta"), ("en", "ta", "Can you talk in Tamil?", "ta"),
    ("tamil_roman", "ta", "tamil la pesunga", "tanglish"), ("en", "tamil_roman", "tamil in english letters", "tanglish")])
def test_language(written, requested, text, expected):
    assert next_language("en", False, form(language_written=written, language_requested=requested), text)[0] == expected


@pytest.mark.parametrize("text,intent", [("aama", "yes"), ("Seri.", "yes"), ("nandri", "thanks"), ("vanakkam!", "greeting")])
def test_simple_words(text, intent):
    simple = read_simple(text)
    assert simple.intents == [intent] and next_language("ta", False, simple, text)[0] == "tanglish"


@pytest.mark.parametrize("text,stop", [
    ("enakku message anuppadheenga", True), ("inime message anuppa vendam", True), ("msg anupathinga", True),
    ("message niruthunga", True), ("message pannunga", False), ("parcel anuppadheenga", False),
    ("delivery vendam", False), ("naalai anuppunga", False)])
def test_stop(text, stop):
    assert find_stop(text) == (stop, "tanglish" if stop else None)


def test_address_and_landmark_are_hidden_separately():
    masked = mask("veetu number 12, Gandhi street, Murugan kovil pakkathula, 600001", expecting_address=True)
    assert masked.parts == {"ADDRESS_1": "veetu number 12, Gandhi street", "LANDMARK_1": "Murugan kovil",
                            "PINCODE_1": "600001"}


@pytest.mark.parametrize("text", [
    "naalaikku kaalaila anuppunga", "venda, thiruppi anuppidunga", "evlo panam kudukanum?", "illa, saayangalam venum",
    "en kitta cash illa", "5 mani ku vaanga", "naalai marunaal madhiyam vaanga"])
def test_ordinary_words_are_not_hidden(text):
    assert mask(text, expecting_address=True).text == text


def test_plan_reads_well():
    text = said(decide(language="tanglish", intents=["new_slot"], day="tomorrow", slot="morning"))
    assert "Tuesday 29 December, kaalai deliver pannuvom" in text and text.endswith("Confirm pannalaama?")
