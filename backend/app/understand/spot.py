"""Two kinds of message our own code recognises, because the LLM often calls them unclear."""
import re

from . import words as w
from .masking import _is_money

_AMOUNT = re.compile(r"(?:₹|\$|\brs\.?|\binr\b)\s*\d[\d,]*(?:\s*/-)?|\d[\d,]*\s*([^\W\d_][^\s\d.,!?]*)", re.I)
_GIVE_BEFORE = re.compile(r"\b(?:i(?:'ll| will)? (?:only )?(?:want|wnt|wanna)|give(?: me)?|gimme|pay me|send me|we want|mujhe|enakku)\b[^.!?]{0,20}$", re.I)
_GIVE_AFTER = re.compile(r"^\s*(?:do(?=\W*$|\W+(?:warna|nahi to))|chah?i+y?e|de ?do\b|de ?dijiye|dijiye|venum|vendum|kudu\w*|kodu\w*|चाहिए|चाहिये|दो(?!\S)|दे दो|दीजिए|வேணும்|வேண்டும்|கொடு)", re.I)
_OR_ELSE = re.compile(r"^\s*,?\s*(?:or (?:no|cancel|return|else|i\b)|otherwise|warna|nahi to|illana|वरना|नहीं तो|இல்லன்னா)", re.I)
# "I want to pay 600 rupees", "600 rupees ready", "the courier asked me to give 200 rupees"
_THEY_PAY = re.compile(r"\b(?:to pay|i'?ll pay|will pay|can pay|paid|cash|cod|ready|upi|online|change|courier|driver|rider|delivery (?:boy|guy|man)|he|she|they|kya|kitn\w*)\b|\?"
                       r"|क्या|कितन|कूरियर|ड्राइवर|கூரியர்", re.I)
_THING = re.compile(r"^\s*(?:wal[aei]|ka|ki|parcel|order|kurta|product|item)\b", re.I)

_INTRODUCES = re.compile(
    r"\W*(?:(?:hi+|hello|hey+|namaste|vanakkam)\W+)?"
    r"(?:(?:i am|i'?m|my name is|my name'?s|myself|this is|mera naam|naan|en p[ae]+r|मेरा नाम|என் பெயர்)\s+(?P<en>[^\W\d_][^\d,.?!]*?)(?:\s+(?:here|speaking|hai|hoon|है|हूँ))?"
    r"|(?:main?|मैं)\s+(?P<hi>[^\W\d_][^\d,.?!]*?)\s+(?:(?:bol rah[ai] )?(?:hoon|hun|hu)|(?:बोल रह[ाी] )?(?:हूँ|हूं)))\W*", re.I)
_NOT_A_NAME = set("""not no wrong someone somebody else a an the my your his her their customer owner stranger person busy angry upset sad
sick ill fine good okay out away home outside travelling traveling late free available ready sure sorry here there done waiting tired
hungry confused lost interested happy serious asking going coming trying at in on from to for of and but so very really just still
nahi nahin mat ghar bahar theek thik pareshan taiyar taiyaar naraz bimar yahan wahan aapka uska iska illa veetla
नहीं घर बाहर ठीक परेशान तैयार बीमार यहाँ இல்லை""".split())


def wants_money(text: str) -> bool:
    """ "I want 600 dollars" or "600 rupees or no delivery": a demand, with no word like discount."""
    if _THEY_PAY.search(text):
        return False
    for amount in _AMOUNT.finditer(text):
        unit = (amount[1] or "").casefold()
        before, after = text[:amount.start()], text[amount.end():]
        if unit and not _is_money(unit, (after.split() or [""])[0].casefold()) or _THING.search(after):
            continue
        if _GIVE_BEFORE.search(before) or _GIVE_AFTER.search(after) or _OR_ELSE.search(after):
            return True
    return False


def asks_who(text: str, customer: str) -> bool:
    """ "Who is Divya?", when Divya is the customer: we are probably writing to someone else."""
    first = re.escape((customer.split() or [""])[0])
    return bool(first) and bool(re.search(
        rf"\b(?:who(?:'?s| is| the hell is)?|don'?t know(?: any| who)?|no) {first}(?!\S*\w)|(?<!\w){first} (?:kaun|kon|yaar|yaaru|who)\b"
        rf"|(?:kaun|kon) (?:hai )?{first}|{first} (?:कौन|யார்)|(?:कौन|யார்) (?:है |இந்த )?{first}", text, re.I))


def only_a_name(text: str) -> bool:
    """ "I'm Tanmay" and nothing else."""
    found = _INTRODUCES.fullmatch(text)
    if not found:
        return False
    names = (found["en"] or found["hi"]).casefold().split()
    return len(names) <= 3 and not any(
        name in _NOT_A_NAME or name in w.SAFE or name in w.ADDRESS_WORDS or name in w.AREA_WORDS for name in names)
