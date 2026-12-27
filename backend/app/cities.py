"""Works out which city a customer means and which city a pincode belongs to, so the two can
be compared. Our own code does this: the LLM never sees the address or the pincode."""
import re
from difflib import get_close_matches

# The first 3 digits of a pincode. Only the 10 pilot cities.
PIN_CITY = {"110": "Delhi", "400": "Mumbai", "411": "Pune", "560": "Bengaluru", "500": "Hyderabad",
            "600": "Chennai", "641": "Coimbatore", "226": "Lucknow", "302": "Jaipur", "800": "Patna"}

SPELLINGS = {
    "Delhi": "delhi|new delhi|dilli|दिल्ली|नई दिल्ली|டெல்லி",
    "Mumbai": "mumbai|bombay|mumbay|मुंबई|मुम्बई|மும்பை",
    "Pune": "pune|poona|पुणे|पूना|புனே",
    "Bengaluru": "bengaluru|bangalore|banglore|bengalore|bangaluru|blr|बेंगलुरु|बेंगलुरू|बैंगलोर|பெங்களூரு|பெங்களூர்",
    "Hyderabad": "hyderabad|hydrabad|hyd|हैदराबाद|ஹைதராபாத்",
    "Chennai": "chennai|chenai|madras|चेन्नई|சென்னை",
    "Coimbatore": "coimbatore|kovai|cbe|कोयंबटूर|கோயம்புத்தூர்|கோவை",
    "Lucknow": "lucknow|lakhnau|लखनऊ|லக்னோ",
    "Jaipur": "jaipur|जयपुर|ஜெய்ப்பூர்",
    "Patna": "patna|पटना|பாட்னா",
}
NAMES = {spelling: city for city, spellings in SPELLINGS.items() for spelling in spellings.split("|")}
_LONG = [name for name in NAMES if len(name) >= 7]


def city_named(text: str) -> str | None:
    """The pilot city this text is the name of, also with a small typo."""
    name = " ".join(re.sub(r"[.\-–]", " ", text).casefold().split())
    if name in NAMES:
        return NAMES[name]
    close = get_close_matches(name, _LONG, n=1, cutoff=0.86) if len(name) >= 7 else []
    return NAMES[close[0]] if close else None


def take_out_city(line: str) -> tuple[str, str | None]:
    """"84 street, banglore, shima mall" becomes "84 street, shima mall" and "Bengaluru". Only
    a city on its own or at the end of a part counts, so "Delhi Road" stays a road."""
    kept, found = [], None
    for part in (p.strip() for p in line.split(",")):
        words = part.split()
        for size in (2, 1):
            if len(words) >= size and (city := city_named(" ".join(words[-size:]))):
                found, words = city, words[:-size]
                break
        if words:
            kept.append(" ".join(words) if len(words) < len(part.split()) else part)
    return (", ".join(kept), found) if kept else (line, found)
