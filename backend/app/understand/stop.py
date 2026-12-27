"""Spots a clear opt-out without the LLM, so it works even when the LLM is down.

Only whole messages count: "STOP" is an opt-out, "don't stop my delivery" is not.
Less obvious wording is left to the LLM.
"""
import re
import unicodedata

_MSG = r"(?:messages?|msgs?|messaging|texts?|texting)"
_HMSG = r"(?:messages?|msgs?|sms)"
# "anuppadheenga", "anuppa vendam" and other spellings
_DONT_SEND = (r"((anupp?a|pann?a)(dh|th|d|t)(ee|i|e)nga(l)?|(anupp?a ?)?v[ae]nd?aa?m)")
_PATTERNS = {
    None: [r"stop( stop)*", r"unsubscribe", r"opt ?out"],
    "en": [
        r"(please |pls |plz )?stop( please| pls| plz)?",
        rf"(please |pls |plz )?stop (sending |the |these |your |all )*{_MSG}( me| us)?( please| pls)?",
        rf"(please |pls )?(do not|dont|never) (message|msg|text|contact)( me)?( again| anymore)?( please)?",
        rf"(please |pls )?(do not|dont) send( me)?( any| more| any more| these)* {_MSG}( again| anymore)?",
        rf"no more {_MSG}( please)?",
        rf"i (want|would like) to (stop|opt out|unsubscribe)( {_MSG})?",
    ],
    "hinglish": [
        rf"(please |pls )?(mujhe |humein |aage se |ab |dobara |phir se )*{_HMSG} (mat|na) (karo|kro|karna|kijiye|bhejo|bhejna|bhejiye)( please| pls)?",
        rf"(please |pls )?(mujhe |ab )*(mat|na) (bhejo|bhejna|karo) {_HMSG}",
        rf"(please |pls )?(stop )?(yeh |ye |ab )*({_HMSG} )?(bhejna |karna )?(bandh?) (karo|kro|kar do|kardo|kijiye)( {_HMSG})?",
    ],
    "hi": [
        r"स्टॉप", r"स्टाप",
        r"(कृपया |प्लीज़ |प्लीज )?(मुझे |अब |आगे से |दोबारा )*(मैसेज|मेसेज|संदेश|एसएमएस) (मत|न|ना) (भेजो|भेजना|भेजिए|भेजिये|भेजें|करो|करना|करें|कीजिए|कीजिये)",
        r"(कृपया |प्लीज़ |प्लीज )?(मुझे |अब |ये |यह )*(मैसेज|मेसेज|संदेश) (भेजना |करना )?(बंद|बन्द) (करो|कर दो|करें|कीजिए|कीजिये|कर दीजिए)",
    ],
    "tanglish": [
        rf"(please )?((enakku|ini|inime|inimey|inimel) )*{_HMSG} {_DONT_SEND}( please)?",
        rf"(please )?{_HMSG} (anupp?ura(dh|th)a )?niru(th|tt?h)unga",
    ],
    "ta": [
        r"ஸ்டாப்", r"நிறுத்து", r"நிறுத்துங்கள்", r"நிறுத்தவும்",
        r"(தயவுசெய்து )?(எனக்கு |இனி |இனிமேல் )*(மெசேஜ்|மெசேஜை|செய்தி|செய்திகள்|செய்தியை|குறுஞ்செய்தி) (அனுப்பாதீர்கள்|அனுப்பாதே|அனுப்ப வேண்டாம்|அனுப்பவேண்டாம்|பண்ணாதீங்க|வேண்டாம்)",
        r"(தயவுசெய்து )?(மெசேஜ்|செய்தி|செய்திகள்) (அனுப்புவதை )?(நிறுத்துங்கள்|நிறுத்தவும்|நிறுத்து)",
    ],
}
# "band karo" alone could mean "cancel it", so the LLM decides that one.
_UNCLEAR = re.compile(r"(please |pls |yeh |ye |ab )*(bandh?) (karo|kro|kar do|kardo|kijiye)")
_COMPILED = [(lang, re.compile(p)) for lang, patterns in _PATTERNS.items() for p in patterns]


def find_stop(text: str) -> tuple[bool, str | None]:
    """(is it an opt-out, the language it shows or None)"""
    text = unicodedata.normalize("NFC", text).casefold().replace("'", "").replace("’", "")
    kept = "".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in text)
    clean = " ".join(kept.split())
    if _UNCLEAR.fullmatch(clean):
        return False, None
    for language, pattern in _COMPILED:
        if pattern.fullmatch(clean):
            return True, language
    return False, None
