import re

import pytest

from app.first_messages import (
    KNOWN_REASONS, LANGUAGES, REMARK_DETAIL, TEXT, build_first_message, choose_language)
from app.models import Ndr


def ndr(reason="ADDRESS_ISSUE", remark="", language=None, city="Pune", name="Priya Iyer"):
    return Ndr(awb="DLV13B2100057", brand="boAt", reason_code=reason, courier_remark=remark,
               customer_name=name, phone="9620280524", language=language, cod_amount=699,
               address={"line1": "15, Civil Lines", "city": city, "pincode": "500014"},
               items=[{"sku": "SKU7668", "name": "Trimmer", "qty": 1}])


def test_every_language_has_every_line():
    assert all(TEXT[lang].keys() == TEXT["en"].keys() for lang in LANGUAGES)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("reason,remark", [(r, "") for r in [*sorted(KNOWN_REASONS), "MADE_UP"]]
                         + list(REMARK_DETAIL))
def test_message_is_complete_and_reveals_nothing(reason, remark, language):
    text = build_first_message(ndr(reason, remark), language)
    assert "Priya" in text and "boAt Trimmer" in text and len(text.split("\n\n")) == 3
    assert not re.search(r"[{}]|DLV|Iyer|9620280524|Civil|500014|699", text)
    assert not re.search(r"\bstop\b|refund|discount|free", text, re.I)


def test_fitting_remark_adds_detail_and_mismatched_one_is_ignored():
    general = build_first_message(ndr(), "en")
    assert "pincode doesn't seem to match" in build_first_message(ndr(remark="Pincode mismatch"), "en")
    # What the sandbox really sends for a new ADDRESS_ISSUE
    assert build_first_message(ndr(remark="Phone switched off, no answer at door"), "en") == general


def test_unknown_reason_does_not_offer_a_slot():
    assert "Do you still want this order" in build_first_message(ndr("LOST"), "en")


def test_missing_name():
    assert build_first_message(ndr(name=""), "en").startswith("Hi, this is")


@pytest.mark.parametrize("language,city,expected", [
    ("ta", "Mumbai", "ta"), ("hinglish", "Pune", "hinglish"),
    (None, "Chennai", "en"), ("", "Patna", "en"), ("fr", "Delhi", "en"),
])
def test_language_choice(language, city, expected):
    assert choose_language(ndr(language=language, city=city)) == expected
