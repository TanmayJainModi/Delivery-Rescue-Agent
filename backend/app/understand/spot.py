"""Kinds of message our own code recognises, because the LLM often gets them wrong."""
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
    r"\W*(?:(?:hi+|hello|hey+|namaste|vanakkam|first of all|firstly|actually|by the way|btw|but|no|wait|sorry|listen|arre|pehle toh|pehli baat)\W+)*"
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


def introduced_name(text: str) -> list[str]:
    """The name in "I'm Tanmay" or "First of all I'm Divya", if the message says nothing else."""
    found = _INTRODUCES.fullmatch(text)
    if not found:
        return []
    names = (found["en"] or found["hi"]).casefold().split()
    wrong = any(name in _NOT_A_NAME or name in w.SAFE or name in w.ADDRESS_WORDS or name in w.AREA_WORDS
                or name.endswith("ing") for name in names)
    return names if len(names) <= 3 and not wrong else []


def only_a_name(text: str) -> bool:
    return bool(introduced_name(text))


_WHATS_THE_MATTER = re.compile(
    r"\bwh?[au]?t(?:'?s| is)? (?:the |d )?(?:matter|issue|problem)\b|\bwh?[au]?t (?:has )?happened?\b(?!.*\b(?:pay|paid|money|refund)\w*)|\bwh?[au]?t(?:'?s| is) (?:this|it) (?:about|regarding)\b"
    r"|\bkya (?:baat|hua|ho gaya|matter|problem|masla)\b(?!.*\b(?:pais[ae]|refund)\b)|\benna (?:aa?chu|vishayam|matter|problem)\b|क्या (?:बात|हुआ|हो गया|मामला)|என்ன (?:ஆச்சு|விஷயம்|பிரச்ச)", re.I)


def asks_what_is_the_matter(text: str) -> bool:
    """ "What is the matter? Tell me fast": they want the reason, whatever their mood."""
    return bool(_WHATS_THE_MATTER.search(text))


_RELATIVE = r"(?:husband|wife|brother|sister|son|daughter|father|mother|mom|dad|friend|neighbou?r|roommate|cousin|uncle|aunt|colleague|boss)"
_SOMEONE_ELSE = re.compile(
    rf"\b(?:i am|i['’]?m|this is|myself)\s+(?:(?!at|in|with|near|going|visiting|not|waiting)\w+\s*,?\s+)?(?:\S+['’]s|her|his|their)\s+{_RELATIVE}\b(?!['’]s)"
    r"|\b(?:i am|i['’]?m|this is|myself|calling|also)\s+(?:calling\s+|also\s+)?from\b[^.?!]{0,30}\b(?:audit|team|police|department|head ?office|support|security)\b"
    rf"|\b(?:main?|mai)\b[^.?!]{{0,30}}\bk[aie]\s+(?:{_RELATIVE}|pati|patni|bhai|behe?n|bet[ai]|dost|papa|mummy)\s+(?:hoon|hun|hu|bol)"
    r"|(?<!\w)मैं[^.?!।]{0,30}(?:का|की|के)\s+(?:पति|पत्नी|भाई|बहन|बेटा|बेटी|दोस्त|पिता|माँ)\s+(?:हूँ|हूं|बोल)"
    rf"|\bnaan\b[^.?!]{{0,30}}(?:oda|udaiya)\s+(?:{_RELATIVE}|purushan|manaivi|thambi|anna|akka|nanban)\b"
    r"|நான்[^.?!]{0,30}(?:ஓட|வோட|யோட|உடைய|வின்|யின்|னின்)\s+(?:கணவர்|மனைவி|தம்பி|அண்ணன்|அக்கா|தங்கை|மகன்|மகள்|நண்பர்)", re.I)
_BYE = re.compile(r"\W*(?:(?:ok(?:ay)?|chalo|accha?|theek hai|thik hai|seri|sari|ओके|ठीक है|अच्छा|चलो|சரி|ஓகே)\W+)?"
                  r"(?:bye+(?:\W+bye+)?|tata|good ?night|बाय|बाई|टाटा|பை)(?:\W+(?:take care|ji|bro|bhai|जी))?\W*", re.I)
_PERSON = re.compile(r"\b(?:person|people|human|agent|some(?:one|body)|any(?:one|body)|call|phone|talk|speak|team|manager|staff|care|executive|representative|connect"
                     r"|insaan|aadmi|kisi|baat|yaar(?:aa|ai)\w*|pesa\w*)\b|इंसान|आदमी|किसी|बात|कॉल|फोन|फ़ोन|யாரா|யாரை|பேச|ஆள்|கால்", re.I)
_HELP = re.compile(r"\bhelp\b|\bmada+d\b|\budhav\w*|मदद|உதவ|ஹெல்ப்", re.I)
_WHY_MESSAGE = re.compile(
    r"\bwhy\b[^.?!]{0,20}\b(?:you|u|ya)\b[^.?!]{0,25}(?:\bm[ea]s+a?e?g|\bmsg|\btext|\bcontact|\bhere\b|\bbother|\bdisturb)"
    r"|\bky(?:u|un|on|oon)\b[^.?!]{0,25}(?:message|\bmsg|pareshan|contact|disturb)|(?:message|\bmsg|pareshan)[^.?!]{0,12}\bky(?:u|un|on|oon)\b"
    r"|\b(?:edh?u+k+u|yen|en)\b[^.?!]{0,20}(?:message|\bmsg|disturb)|क्यों[^.?!।]{0,25}(?:मैसेज|मेसेज|परेशान|यहाँ)|(?:मैसेज|मेसेज|परेशान)[^.?!।]{0,12}क्यों"
    r"|(?:ஏன்|எதுக்கு)[^.?!]{0,25}(?:மெசேஜ்|இங்க|தொந்தரவு)", re.I)
_NO_LANDMARK = re.compile(r"\b(?:no|not any|without(?: a| any)?|don'?t have (?:a|any)) (?:near ?by |such |known )?landmarks?\b"
                          r"|\blandmark\W+(?:\w+\W+)?(?:nahi|nahin|illa|illai|kidaiyaadhu)\b|लैंडमार्क (?:\S+ )?नहीं|லேண்ட்மார்க் (?:\S+ )?இல்ல", re.I)
_CASH = re.compile(r"\b(?:cash|cod)\W+(?:(?:is|it|will|be|on|delivery|payment|hi|dhaan)\W+)*(?:fine|ok(?:ay)?|good|better|only|ready|please|theek|thik|de ?dunga|de ?dungi|dunga|dungi|dedunga|karo|rakh\w*|kudu\w*|podhum)\b"
                   r"|\b(?:pay|give|do|prefer|keep|want|by|in)(?: by| in| with)? cash\b|कैश (?:ही |से )?(?:ठीक|दूँगा|दूंगा|दूँगी|दूंगी|रख\S*|रेडी)|(?:கேஷ்|பணமா)\S*\s+(?:குடு|தர|போதும்|ஓகே)\S*", re.I)
_NO_CASH = re.compile(r"\b(?:don'?t|do not|not|can'?t|cannot|won'?t|never)\b[^,.;]{0,20}\bcash\b|\b(?:have|got|with) no cash\b|^\W*no cash\W*$|\bcash (?:nahi|illa)|कैश नहीं|கேஷ் இல்ல", re.I)
_OTHER_PRODUCT = re.compile(
    r"\b(?:another|other|different|wrong|vera|vere|veru|d[ou]o?sr[aie]|alag)\W+(?:\w+\W+)?(?:size|colou?r|product|item|model|design|rang)\b"
    r"|\b(?:size|colou?r|model)\b.*\binstead\b|\binstead of\b|(?:दूसर\S*|अलग)\s+(?:साइज|साइज़|रंग|कलर|प्रोडक्ट|मॉडल)|(?:வேற|வேறு)\s+(?:சைஸ்|கலர்|நிறம்|பொருள்|மாடல்)", re.I)


def is_someone_else(text: str) -> bool:
    """ "I am Priya's husband" or "I'm from the audit team": not who we may show the address to."""
    return bool(_SOMEONE_ELSE.search(text))


def only_says_bye(text: str) -> bool:
    """ "ok bye" ends the chat. It does not agree to anything."""
    return bool(_BYE.fullmatch(text))


def wants_our_help(text: str) -> bool:
    """ "So help me then", with no word about a person."""
    return bool(_HELP.search(text)) and not _PERSON.search(text)


def asks_why_we_write(text: str) -> bool:
    return bool(_WHY_MESSAGE.search(text))


def has_no_landmark(text: str) -> bool:
    return bool(_NO_LANDMARK.search(text))


def prefers_cash(text: str) -> bool:
    """ "No, cash is fine", but not "I don't have cash"."""
    return bool(_CASH.search(text)) and not _NO_CASH.search(text) and "?" not in text


def wants_other_product(text: str) -> bool:
    return bool(_OTHER_PRODUCT.search(text))


_HURRY = re.compile(
    r"\b(?:tell|say|speak|explain|answer)\b[^.?!]{0,15}\b(?:fast|faster|quick|quickly|asap|soon)\b|\b(?:quickly|just|fast) (?:tell|say|explain)\b"
    r"|\b(?:come|get) to the point\b|\b(?:in short|make it (?:short|quick)|be quick|keep it short)\b"
    r"|\bjald[iy]+ (?:se )?(?:bol\w*|bata\w*|kah\w*)|\b(?:bol\w*|bata\w*) jald[iy]\b|\b(?:kaam|mudde) ki baat\b|\bmudde pe\b"
    r"|\bs[ie]+k+iram[ao]? (?:sol+\w*)|\bsol+\w* s[ie]+k+iram|जल्दी (?:से )?(?:बोल|बता|कह)|काम की बात|मुद्दे|சீக்கிரம\S* (?:சொல்|சொன்)\S*", re.I)


def is_in_a_hurry(text: str) -> bool:
    """ "Tell me fast": they want the short version. It is not a complaint about us."""
    return bool(_HURRY.search(text))


_RETURN = r"(?:\breturn(?:s|ed|ing)?\b(?! to\b)|\b[wv]a+pa?s\b|\bthiruppi\b|वापस|रिटर्न|ரிட்டர்ன்|திருப்பி)"
_HOW = (r"(?:\bwhat if\b|\bwhat happens\b|\bprocess\b|\bprocedure\b|\bpolicy\b|\bhow (?:do|does|to|can|will|would|should)\b|\bkaise\b|\bagar\b[^.?!]{0,40}\btoh?\b|\beppadi\b"
        r"|कैसे|प्रोसेस|अगर|எப்படி)")
_ABOUT_RETURNS = re.compile(rf"{_HOW}[^.?!]{{0,50}}{_RETURN}|{_RETURN}[^.?!]{{0,30}}(?:\bprocess\b|\bprocedure\b|\bpolicy\b|\bkaise\b|\beppadi\b|कैसे|प्रोसेस|எப்படி)", re.I)
_LET_ME_ASK = re.compile(
    r"\W*(?:(?:ok(?:ay)?|acc?h?a+|sun[oi]\w*|hey|hi|wait|bhai|bro|अच्छा|सुनो|சரி)\W+)*"
    r"(?:(?:can|may|could) i ask (?:you )?(?:something|a question|one (?:thing|question))|i have (?:a|one) (?:question|doubt|query)|(?:just )?one (?:question|doubt)|tell me one thing"
    r"|ek (?:baat|cheez|sawaa?l|question|doubt)(?: (?:batao|bataiye|bata do|bolo|boliye|poochu|puchu|poochna (?:hai|tha)|puchna (?:hai|tha)|hai))?|oru (?:kelvi|doubt|vishayam)(?: \w+)?"
    r"|एक (?:बात|सवाल)(?: (?:बताओ|बताइए|बताइये|पूछूँ|पूछना है|है))?|ஒரு (?:கேள்வி|சந்தேகம்|விஷயம்)(?: \S+)?)"
    r"(?:\W+(?:please|pls|bhai|bro|na))?\W*", re.I)


def asks_about_returns(text: str) -> bool:
    """ "What if I have to return it?" or "what is the process?": a question, not yet a return."""
    return bool(_ABOUT_RETURNS.search(text))


def only_says_they_have_a_question(text: str) -> bool:
    """ "Ek baat batao": the question itself comes next."""
    return bool(_LET_ME_ASK.fullmatch(text))
