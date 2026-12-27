"""Decides which language to reply in."""
import unicodedata

from .llm import Form
from .masking import _LABEL

NEUTRAL = {"ok", "okay", "yes", "no", "stop", "thanks", "k", "hi", "hello"}

TANGLISH_REQUEST = {"la", "pesunga", "pesu", "sollunga", "ezhudhunga", "pannunga"}
HINGLISH_REQUEST = {"mein", "me", "baat", "karo", "kro", "bolo", "bol", "likho", "batao", "kijiye", "boliye"}


def script_of(text: str) -> str | None:
    """"hi" or "ta" if most letters are in that script, else None."""
    text = _LABEL.sub("", text)
    hindi = sum("\u0900" <= c <= "\u097f" for c in text)
    tamil = sum("\u0b80" <= c <= "\u0bff" for c in text)
    latin = sum(c.isascii() and c.isalpha() for c in text)
    if max(hindi, tamil) <= latin:
        return None
    return "hi" if hindi > tamil else "ta"



def in_unsupported_script(text: str) -> bool:
    """Bengali, Telugu and so on. Works even when the whole message was hidden from the LLM."""
    letters = [c for c in text if c.isalpha()]
    known = sum(c.isascii() or "\u0900" <= c <= "\u097f" or "\u0b80" <= c <= "\u0bff"
                or unicodedata.name(c, "").startswith("LATIN") for c in letters)
    return known * 2 < len(letters)


def next_language(current: str, locked: bool, form: Form, masked_text: str,
                  before: str | None = None) -> tuple[str, bool, bool]:
    """(language, locked, not supported). Locked means the customer asked for it.
    before: how their previous message was written."""
    letters = "".join(c if c.isalpha() else " " for c in _LABEL.sub(" ", masked_text))
    words = set(letters.casefold().split())
    wanted = form.language_requested
    if wanted == "other":
        return "en", False, True
    if wanted:
        if wanted == "hi" and not script_of(masked_text) and (
                form.language_written == "hinglish" or HINGLISH_REQUEST & words):
            wanted = "hinglish"  # they read Hindi in English letters
        if wanted == "tamil_roman" or wanted == "ta" and not script_of(masked_text) and (
                form.language_written in ("ta", "tamil_roman") or TANGLISH_REQUEST & words):
            wanted = "tanglish"
        return wanted, True, False
    if locked:
        return current, True, False

    if form.language_written == "neutral" or words <= NEUTRAL:
        return current, False, False
    if form.language_written == "other":
        return "en", False, True
    if script := script_of(masked_text):
        return script, False, False
    if form.language_written == "en" and len(words) < 6 and current == {
            "hinglish": "hinglish", "tamil_roman": "tanglish"}.get(before or ""):
        return current, False, False  # people mix in short English sentences
    if form.intents == ["unclear"] and len(words) == 1:
        return current, False, False  # "hat" is no reason to change language
    return {"en": "en", "hinglish": "hinglish", "hi": "hinglish",
            # Not in Tamil script (checked above), so it is Tamil in English letters
            "ta": "tanglish", "tamil_roman": "tanglish"}[form.language_written], False, False
