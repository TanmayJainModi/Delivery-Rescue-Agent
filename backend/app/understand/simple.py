"""Very simple messages, such as "hi" or "yes", read by our own code. It is instant, costs
nothing and works when the LLMs are down. Only when it is the whole message: "yes but in
the morning" goes to the LLM."""
from .llm import Form

# intent -> how it is written -> the messages
SIMPLE = {
    "confused": {"neutral": "what|huh", "hinglish": "kya|matlab|kya matlab|samjha nahi|samajh nahi aaya", "tamil_roman": "enna|puriyala",
                 "hi": "क्या|मतलब|समझ नहीं आया", "ta": "என்ன|புரியவில்லை"},
    "greeting": {"neutral": "hi|hii|hiii|hello|helo|hey|heyy|yo|yoo|yooo|namaste|namaskar", "tamil_roman": "vanakkam", "hi": "नमस्ते|नमस्कार", "ta": "வணக்கம்"},
    "thanks": {"neutral": "thanks|thank you|thankyou|ok thanks|ok thank you",
               "tamil_roman": "nandri|romba nandri|romba thanks", "hinglish": "shukriya|dhanyavad|dhanyawad", "hi": "धन्यवाद|शुक्रिया", "ta": "நன்றி"},
    "friendly": {"neutral": "bye|ok bye|okay bye|bye bye|good night"},
    "not_now": {"neutral": "wait|one minute|one min|just a minute", "hinglish": "ek minute|ek min|ruko"},
    "want_human": {"neutral": "person|human|agent|talk to a person"},  # we tell them to write "person"
    "yes": {"neutral": "yes|ok|okay|yes please|yes confirm|confirm|go ahead|ok go ahead|okay go ahead|yes go ahead|sure|sure go ahead|yep|yeah|👍", "hinglish": "haan|haan ji|ji haan|haanji",
            "tamil_roman": "aama|aamaa|aamam|aamaam|ama|seri|sari|seringa|seri pannunga",
            "hi": "हाँ|हां|जी हाँ|जी हां|हाँ जी|हां जी", "ta": "ஆம்|ஆமாம்"},
}
_KNOWN = {message: (intent, written) for intent, ways in SIMPLE.items()
          for written, messages in ways.items() for message in messages.split("|")}
_SKIN_TONES = dict.fromkeys(range(0x1F3FB, 0x1F400))


def read_simple(text: str) -> Form | None:
    # A question mark stays: "yes?" is not a yes
    words = " ".join(text.translate(_SKIN_TONES).casefold().split()).strip(" .!,।🙏")
    if _KNOWN.get(words.rstrip("? "), ("",))[0] == "confused":
        words = words.rstrip("? ")
    if words not in _KNOWN:
        return None
    intent, written = _KNOWN[words]
    return Form(intents=[intent], day=None, day_of_month=None, slot=None, address=[], landmark=None,
                pincode=None, questions=[], language_written=written, language_requested=None)
