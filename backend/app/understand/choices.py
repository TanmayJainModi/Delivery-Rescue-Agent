"""Two choices in one message, such as "tomorrow morning or Wednesday evening". The LLM's form
holds one day and one time, so it would pick one or mix them. Our code spots them, and we ask."""
import re
from datetime import date, timedelta

_DAYS = [  # days from today, or a weekday (Monday = 0). Longer ones first
    ("in", 2, r"\bday after tomorrow\b|\bpars[ou]n?\b|\bnaalai ?ma[rt]\w*|\bnaalaik+u ?ma[rt]u\w*|\bnaalann?aik+u\b|परसों|நாளை ?மறுநாள்|நாளன்னைக்கு"),
    ("in", 1, r"\btomm?orr?ow\b|\btmrw?\b|\bkal\b|\bnaalai\w*|\bnalaik+u\b|(?<!\w)कल(?!\w)|நாளை\S*"),
    ("in", 0, r"\btoday\b|\baaj\b|\bin+ik+[iu]\b|\binnaik+[iu]\b|आज(?!क)|இன்று|இன்னைக்கு|இன்னிக்கு"),
    ("on", 0, r"\bmon(?:day)?\b|\bsom ?va+r\b|\bthingal\b|सोमवार|திங்கள்|திங்கட்கிழமை"),
    ("on", 1, r"\btue(?:s|sday)?\b|\bmangal ?va+r\b|\bsev+ai\b|मंगलवार|செவ்வாய்"),
    ("on", 2, r"\bwed(?:nesday)?\b|\bbudh ?va+r\b|\bbudhan\b|बुधवार|புதன்"),
    ("on", 3, r"\bthu(?:rs?|rsday)?\b|\bguru ?va+r\b|\bv[iy]y?a+[zl]h?an\b|गुरुवार|गुरूवार|வியாழன்|வியாழக்கிழமை"),
    ("on", 4, r"\bfri(?:day)?\b|\bshuk[r]?a? ?va+r\b|\bvel+i\b|शुक्रवार|வெள்ளி"),
    ("on", 5, r"\bsat(?:urday)?\b|\bshani ?va+r\b|\bsani\b|शनिवार|சனி"),
    ("on", 6, r"\bsun(?:day)?\b|\bravi ?va+r\b|\bitva+r\b|\bnyaa?yiru\b|रविवार|इतवार|ஞாயிறு"),
]
_DATE = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th| ?(?:dec|jan)\w*| (?:ko|tareekh|tarikh)\b| ?(?:दिसंबर|दिसम्बर|जनवरी|டிசம்பர்|ஜனவரி))", re.I)
_SLOTS = {
    "morning": r"\bmorn\w*|\bsubah?\b|\bsubha\b|\bka+lai\w*|सुबह|காலை\S*",
    "afternoon": r"\bafter ?noon\b|\bdo ?pa?har\b|\bmadh?iy[ae]m\b|दोपहर|மதியம்|மத்தியானம்",
    "evening": r"\beven\w*|\bevng?\b|\bsha+m\b|\bma+lai\w*|\bsa+yangaa?la?m\b|शाम|மாலை\S*|சாயங்காலம்",
}
# "illa" can mean "or" or "no". Asking is right both times
_OR = re.compile(r"\bor\b|\byaa?\b|\billa(?:na|ati|tti)?\b|\bal+a[dt]hu\b|/|(?<!\w)या(?!\w)|அல்லது|(?<!\w)இல்ல\S*", re.I)
_NEGATIVE = re.compile(r"\bnot\b|n'?t\b|\bcannot\b|\bneither\b|\bnah[ii]n?\b|\bmat\b|\bven[dn]?aa?m\b|\bmudiyadhu\b|नहीं|मत(?!\w)|வேண்டாம்|வேணாம்|முடியாது", re.I)
_NTH = [r"\bfirst\b|\b1st\b|\bformer\b|\bp[ea]hl[aei]\b|\bmudh?al\w*|पहल[ाेी]|முதல\S*",
        r"\bsecond\b|\b2nd\b|\blatter\b|\bd[ou]o?sr[aei]\b|\brend[au]+(?:v[ae][dt]h?u)?\b|दूसर[ाेी]|இரண்டா\S*|ரெண்டா\S*",
        r"\bthird\b|\b3rd\b|\bt[ei]e?sr[aei]\b|\bmoo?na+v[ae][dt]h?u\b|तीसर[ाेी]|மூன்றா\S*|மூணா\S*"]
_NUMBER = re.compile(r"\W*(?:(?:option|number|no|choice)\W*)?([1-3])\W*(?:wala|please|pls|ok|okay)?\W*", re.I)


def _found(text: str, today: date) -> tuple[set[date], set[str]]:
    days = set()
    for number in _DATE.findall(text):
        days |= {day for n in range(28) if (day := today + timedelta(days=n)).day == int(number)}
    for kind, number, words in _DAYS:
        if re.search(words, text, re.I):
            days.add(today + timedelta(days=number if kind == "in" else (number - today.weekday()) % 7))
            text = re.sub(words, " ", text, flags=re.I)  # so "day after tomorrow" is not also "tomorrow"
    return days, {slot for slot, words in _SLOTS.items() if re.search(words, text, re.I)}


def two_choices(text: str, today: date) -> list[dict]:
    """The choices, or nothing if the message is not clearly "this day and time or that one"."""
    if _NEGATIVE.search(text):
        return []
    choices = []
    for part in _OR.split(text):
        days, slots = _found(part, today)
        if not days and not slots:
            continue
        if len(days) != 1 or len(slots) != 1:
            return []
        choice = {"date": days.pop().isoformat(), "slot": slots.pop()}
        if choice not in choices:
            choices.append(choice)
    return choices if 2 <= len(choices) <= 3 else []


def pick(text: str, choices: list[dict], today: date) -> dict | None:
    """Which one they mean by "the second one", "2" or "Wednesday". None if that is not clear."""
    if _NEGATIVE.search(text):
        return None
    if number := _NUMBER.fullmatch(text):
        nth = {int(number[1]) - 1}
    else:
        nth = {n for n, words in enumerate(_NTH) if re.search(words, text, re.I)}
    days, slots = _found(text, today)
    if not nth and not days and not slots:
        return None
    left = [c for n, c in enumerate(choices) if (not nth or nth == {n})
            and (not days or days == {date.fromisoformat(c["date"])}) and (not slots or slots == {c["slot"]})]
    return left[0] if len(left) == 1 else None
