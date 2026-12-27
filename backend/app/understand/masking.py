"""Hides private details before a message goes to the LLM.

"kal aana, 302 Shanti Apt" becomes "kal aana, [ADDRESS_1]". The real values stay in our
database. It works by rules, so it will miss some oddly written addresses; how often is
measured by scripts/check_understanding.py.
"""
import re
import unicodedata
from difflib import get_close_matches
from dataclasses import dataclass

from . import words as w

_LABEL = re.compile(r"\[[A-Z]+(?:_\d+)?\]")
_EMAIL_OR_UPI = re.compile(r"[\w.+-]+@[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?\s?91[\s-]?|0)?[6-9](?:[\s-]?\d){9}(?!\d)")
_LONG_NUMBER = re.compile(r"(?<!\d)\d(?:[\s-]?\d){8,}(?!\d)")
_PIN_AFTER_WORD = re.compile(
    r"(?:pin\s*-?\s*code|pincode|\bpin|पिन\s?कोड|पिन|பின்\s?கோடு|பின்கோட்)[^\d\n]{0,12}(\d(?:[\s-]?\d){2,7})(?!\d)",
    re.I)
_PIN = re.compile(r"(?<!\d)[1-9]\d{2}[\s-]?\d{3}(?!\d)")
_LOOSE_PIN = re.compile(r"(?<![\w-])\d{5,7}(?![\w-])")
_LEFTOVER_DIGITS = re.compile(r"\d{5,}")
_TELLS_NAME = re.compile(
    r"(?:\bmy name is|\bmera naam|\bthis is|\bi am|\bi'm|\bmain|मेरा नाम|என் பெயர்|\ben (?:peyar|peru|per))\s+([^\s,.!?]+)", re.I)
_TOKEN = re.compile(r"[^\s,;!?()\[\]{}\"|।]+")
_NUMBER = re.compile(r"#?(?:[a-z]{1,2}[-/]?)?\d+(?:st|nd|rd|th|[a-z])?(?:[-/][a-z0-9]+)*$")
_NOT_A_HOUSE = re.compile(r"(?:₹.*|.*%|\d{1,2}(?:[:.]\d{2})?(?:am|pm|baje)|\d{1,2}:\d{2}|rs\.?\d+)$")
_DAY = re.compile(r"\d{1,2}(?:st|nd|rd|th)")
_SHORT_FORMS = {"no", "h", "h.no", "st", "rd", "opp", "apt", "bldg", "hno", "rs", "dr"}

SAFE, WORD, NUMBER, UNKNOWN = "safe", "address_word", "number", "unknown"


@dataclass
class Masked:
    text: str
    parts: dict[str, str]  # label -> real value


@dataclass
class _Token:
    start: int
    end: int
    norm: str
    kind: str = SAFE
    gap: str = ""  # what follows: "" (space), "soft" (comma, new line) or "hard" (sentence end)


@dataclass
class _Run:
    first: int
    last: int
    label: str = "WORDS"


def mask(text: str, *, name: str = "", address: dict | None = None,
         safe_words: str = "", expecting_address: bool = False) -> Masked:
    """name/address: what the TMS already holds. safe_words: brand and item names."""
    text = unicodedata.normalize("NFC", text)
    # Someone could type "[ADDRESS_1]" themselves; brackets would confuse our labels.
    text = text.replace("[", "(").replace("]", ")")
    spans: list[tuple[int, int, str]] = []

    def add(start: int, end: int, label: str) -> None:
        if start < end and all(end <= s or start >= e for s, e, _ in spans):
            spans.append((start, end, label))

    for match in _EMAIL_OR_UPI.finditer(text):
        add(*match.span(), "EMAIL")
    for pattern in (_PHONE, _LONG_NUMBER):
        for match in pattern.finditer(text):
            add(*match.span(), "PHONE")
    for match in _PIN_AFTER_WORD.finditer(text):
        add(*match.span(1), "PINCODE")
    for match in _PIN.finditer(text):
        add(*match.span(), "PINCODE")
    if expecting_address:
        for match in _LOOSE_PIN.finditer(text):
            add(*match.span(), "PINCODE")

    address = address or {}
    for known in (address.get("line1"), address.get("landmark")):
        if known:
            for match in re.finditer(re.escape(known), text, re.I):
                add(*match.span(), "OLDADDRESS")
    for part in name.split():
        if len(part) >= 3:
            for match in re.finditer(rf"(?<!\w){re.escape(part)}(?!\w)", text, re.I):
                add(*match.span(), "NAME")
    for match in _TELLS_NAME.finditer(text):
        word = _normalise(match.group(1))
        if word not in w.SAFE and word not in w.ADDRESS_WORDS and not _NUMBER.match(word):
            add(*match.span(1), "NAME")

    extra_safe = {_normalise(t) for t in _TOKEN.findall(safe_words)}
    for start, end, label in _address_spans(text, spans, extra_safe, expecting_address):
        add(start, end, label)

    return _render(text, spans)


def _render(text: str, spans: list[tuple[int, int, str]]) -> Masked:
    out, parts, counts, position = [], {}, {}, 0
    for start, end, kind in sorted(spans):
        value = text[start:end].strip()
        label = next((k for k, v in parts.items()
                      if v.casefold() == value.casefold() and k.startswith(kind)), None)
        if label is None:
            counts[kind] = counts.get(kind, 0) + 1
            label = f"{kind}_{counts[kind]}"
            parts[label] = _plain_digits(value) if kind in ("PINCODE", "PHONE") else value
        out += [text[position:start], f"[{label}]"]
        position = end
    out.append(text[position:])
    # Last line of defence: no long number leaves, whatever it is.
    pieces = re.split(f"({_LABEL.pattern})", "".join(out))
    safe = "".join(p if _LABEL.fullmatch(p) else _LEFTOVER_DIGITS.sub("[NUMBER]", p) for p in pieces)
    return Masked(safe, parts)


def _plain_digits(value: str) -> str:
    return "".join(str(unicodedata.digit(c)) for c in value if c.isdigit())


def _normalise(token: str) -> str:
    return token.casefold().strip(".'’‘-:*_~").replace("'", "").replace("’", "")


def _address_spans(text, taken, extra_safe, expecting):
    tokens = _tokenise(text, taken, extra_safe)
    if not tokens:
        return []
    runs = _find_runs(tokens)
    runs = _mark_landmarks(tokens, runs)

    has_pincode = any(label == "PINCODE" for _, _, label in taken)
    odd = sum(t.kind in (UNKNOWN, NUMBER) for t in tokens)
    looks_like_address = (
        has_pincode
        or any(r.label in ("ADDRESS", "LANDMARK") for r in runs)
        or (expecting and (any(t.kind == NUMBER for t in tokens) or odd * 2 >= len(tokens)))
    )
    cities = [(t.start, t.end, "CITY") for t in tokens if t.norm in w.CITIES and t.kind == SAFE]
    if not looks_like_address:
        return cities

    for run in runs:  # a lone number only counts when we asked for an address
        if run.label == "WORDS" and any(t.kind == NUMBER for t in tokens[run.first:run.last + 1]):
            run.label = "ADDRESS"
    _join_neighbours(tokens, runs)
    return cities + [(tokens[r.first].start, tokens[r.last].end, r.label) for r in runs]


def _tokenise(text, taken, extra_safe) -> list[_Token]:
    tokens = []
    for match in _TOKEN.finditer(text):
        start, end = match.span()
        if any(start < e and end > s for s, e, _ in taken):
            # Hidden already, but it still separates what is around it
            if tokens:
                tokens[-1].gap = tokens[-1].gap or "soft"
            continue
        raw = match.group()
        core = raw.rstrip(".:'’-*")
        norm = _normalise(raw)
        if not norm:
            continue
        gap = "hard" if raw.endswith(".") and norm not in _SHORT_FORMS else ""
        tokens.append(_Token(start, start + max(1, len(core)), norm, gap=gap))
    for i, token in enumerate(tokens):
        between = text[token.end: tokens[i + 1].start] if i + 1 < len(tokens) else ""
        if re.search(r"[!?।]", between):
            token.gap = "hard"
        elif not token.gap and re.search(r"[,;\n()|]", between):
            token.gap = "soft"

    for i, token in enumerate(tokens):
        following = tokens[i + 1].norm if i + 1 < len(tokens) and not token.gap else ""
        previous = tokens[i - 1].norm if i and not tokens[i - 1].gap else ""
        if _NOT_A_HOUSE.match(token.norm):
            token.kind = SAFE
        elif _DAY.fullmatch(token.norm) and following not in w.ADDRESS_WORDS and previous not in w.ADDRESS_WORDS \
                and (not following or following in w.SAFE or following in w.MONTHS):
            token.kind = SAFE  # "send it on 30th"
        elif _NUMBER.match(token.norm):
            after_that = tokens[i + 2].norm if following and i + 2 < len(tokens) and not tokens[i + 1].gap else ""
            date_or_amount = following in w.AFTER_NUMBER or _is_money(following, after_that) or (
                previous in w.BEFORE_NUMBER and previous not in w.ADDRESS_WORDS)
            token.kind = SAFE if date_or_amount else NUMBER
        elif token.norm in w.ADDRESS_WORDS:
            token.kind = WORD
        elif (token.norm in w.SAFE or token.norm in extra_safe or token.norm in w.CITIES
              or token.norm in w.MONTHS or token.norm in w.AFTER_NUMBER
              or tokens[i - 1].kind == SAFE and _NUMBER.match(previous) and _is_money(token.norm, following)
              or token.norm in w.LANDMARK_BEFORE or token.norm in w.LANDMARK_AFTER
              or token.norm in {side for _, side in w.LANDMARK_AFTER_2}
              or not any(c.isalnum() for c in token.norm)):
            token.kind = SAFE
        else:
            token.kind = UNKNOWN
    for name, area in zip(tokens, tokens[1:]):
        if (name.norm in w.NAME_WORDS or name.norm in w.CITIES) and area.norm in w.AREA_WORDS and not name.gap:
            name.kind = UNKNOWN
    return tokens


def _is_money(word: str, following: str) -> bool:
    """ "300 dollars", also misspelt as "dolalrs". But 300 Dollars Colony is a place."""
    if following in w.ADDRESS_WORDS or following in w.AREA_WORDS:
        return False
    return word in w.MONEY or len(word) >= 5 and bool(get_close_matches(word, ("dollars", "dollar", "rupees", "rupaye"), 1, .8))


def _find_runs(tokens) -> list[_Run]:
    """Stretches of address words, numbers and unknown words within one phrase."""
    for i in range(1, len(tokens) - 1):
        if (tokens[i].norm in w.CAN_BE_INSIDE and tokens[i].kind == SAFE
                and tokens[i - 1].kind != SAFE and tokens[i + 1].kind != SAFE
                and not tokens[i - 1].gap and not tokens[i].gap):
            tokens[i].kind = WORD
    runs, start = [], None
    for i, token in enumerate(tokens):
        if token.kind != SAFE and start is None:
            start = i
        if start is not None and (token.kind == SAFE or token.gap or i == len(tokens) - 1):
            last = i - 1 if token.kind == SAFE else i
            kinds = [t.kind for t in tokens[start:last + 1]]
            if NUMBER in kinds or UNKNOWN in kinds:  # "house no is missing" has neither
                run = _Run(start, last)
                house = any(
                    kinds[j] == NUMBER and kinds[j + 1] == UNKNOWN
                    and len(tokens[start + j].norm) >= 2
                    for j in range(len(kinds) - 1))
                if WORD in kinds or house:
                    run.label = "ADDRESS"
                runs.append(run)
            start = None
    return runs


def _mark_landmarks(tokens, runs) -> list[_Run]:
    result = []
    for run in runs:
        nxt = [t.norm for t in tokens[run.last + 1: run.last + 4]]
        if nxt and nxt[0] == "ji":  # "sharma ji ke bagal mein"
            nxt.pop(0)
        nxt = nxt[:2]
        after = not tokens[run.last].gap and nxt and (
            nxt[0] in w.LANDMARK_AFTER or tuple(nxt) in w.LANDMARK_AFTER_2)
        if after:
            # "302 shanti apt SBI ATM ke paas": only what follows the address is the landmark
            split = max((i for i in range(run.first, run.last)
                         if tokens[i].kind in (WORD, NUMBER)), default=None)
            if split is not None and tokens[run.last].kind == UNKNOWN:
                result.append(_Run(run.first, split, "ADDRESS"))
                run = _Run(split + 1, run.last)
            elif (result and run.first == result[-1].last + 2 and tokens[run.first - 1].norm in w.OF_WORDS
                    and not tokens[run.first - 1].gap and not tokens[run.first - 2].gap
                    and all(t.kind == UNKNOWN for t in tokens[result[-1].first:result[-1].last + 1])):
                run = _Run(result.pop().first, run.last)  # "पानी की टंकी के पास"
            run.label = "LANDMARK"
        else:
            i = run.first - 1
            while i >= 0 and not tokens[i].gap and tokens[i].norm in ("is", "hai", "the", "है", "a", "actually", "now", "ab", "अब"):
                i -= 1
            if i >= 0 and not tokens[i].gap and (
                    tokens[i].norm in w.LANDMARK_BEFORE
                    or (i and (tokens[i - 1].norm, tokens[i].norm) in w.LANDMARK_BEFORE_2)):
                run.label = "LANDMARK"
        result.append(run)
    return result


def _join_neighbours(tokens, runs) -> None:
    """'Flat 302, Shanti Apartments, Sector 21' is one address, not three."""
    def touching(a, b):
        return b.first == a.last + 1 and tokens[a.last].gap != "hard"

    changed = True
    while changed:
        changed = False
        for a, b in zip(runs, runs[1:]):
            if touching(a, b) and {a.label, b.label} == {"ADDRESS", "WORDS"}:
                a.label = b.label = "ADDRESS"
                changed = True
    i = 0
    while i + 1 < len(runs):
        if touching(runs[i], runs[i + 1]) and runs[i].label == runs[i + 1].label == "ADDRESS":
            runs[i].last = runs.pop(i + 1).last
        else:
            i += 1
