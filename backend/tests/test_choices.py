from datetime import date

import pytest

from app.understand.choices import pick, two_choices

MONDAY = date(2026, 12, 28)
BOTH = [{"date": "2026-12-29", "slot": "morning"}, {"date": "2026-12-30", "slot": "evening"}]


@pytest.mark.parametrize("text", [
    "naalaiku kaalai illa budhan maalai", "naalaikku kaalai alladhu budhan maalai", "tomorrow morning or Wednesday evening",
    "morning tomorrow or evening on wed", "kal subah ya parso shaam", "कल सुबह या परसों शाम", "நாளை காலை அல்லது புதன் மாலை",
    "29th morning or 30 dec evening", "tuesday 29 dec morning / day after tomorrow evening"])
def test_two_choices_are_found(text):
    assert two_choices(text, MONDAY) == BOTH


@pytest.mark.parametrize("text", [
    "tomorrow evening", "tomorrow or wednesday evening", "tomorrow morning or evening", "not tomorrow morning or wednesday evening",
    "tomorrow morning, sorry wednesday evening", "tomorrow morning or tuesday morning", "yes or no", "kal subah nahi, parso shaam",
    "naalaikku kaalai venaam illa budhan maalai", "flat 29 or 30, MG road", "aaj ya kal"])
def test_anything_else_is_left_to_the_llm(text):
    assert two_choices(text, MONDAY) == []


@pytest.mark.parametrize("text,nth", [
    ("rendavadhu", 1), ("the second one", 1), ("2", 1), ("option 1", 0), ("pehla wala", 0), ("दूसरा वाला", 1), ("இரண்டாவது", 1),
    ("முதல்", 0), ("wednesday", 1), ("morning one please", 0), ("budhan maalai", 1), ("kal wala", 0),
    ("2 pm", None), ("ok", None), ("not the first", None), ("second one but morning", None), ("friday", None), ("both", None),
    ("first or second", None), ("29 MG road", None)])
def test_which_one_they_pick(text, nth):
    assert pick(text, BOTH, MONDAY) == (None if nth is None else BOTH[nth])
