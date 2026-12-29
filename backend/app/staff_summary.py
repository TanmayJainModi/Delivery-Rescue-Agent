"""What staff need to know about a chat at a glance. Written by our own code from what is
already stored, so it costs nothing and can't make anything up."""
from datetime import date

from .agent import CLAIMS, NOTE, OPT_OUT_WAITING, QUESTION, UNREADABLE
from .decide import ANGRY, CHANGE, CONFUSED, FRUSTRATED, NO_PINCODE, NOT_SERVED, NOT_UNDERSTOOD, STUCK, TOO_FAR
from .messaging import BLOCKED, NO_REPLY, UNKNOWN_REASON
from .models import Conversation, Message
from .save_plan import WAITING

ASKED_FOR_PERSON = "Customer asked for a person"
# Someone is upset, or money or the parcel itself is in doubt
URGENT = (ANGRY, ASKED_FOR_PERSON, *CLAIMS.values())

INTENTS = {
    "new_slot": "wants it delivered", "fix_address": "gives or corrects the address",
    "address_ok": "says the address is correct", "pay_online": "wants to pay online",
    "pay_cash": "will pay cash", "already_paid": "says they already paid",
    "already_received": "says they already have the parcel", "return_parcel": "doesn't want it any more",
    "not_ordered": "says they didn't order it", "keep_order": "still wants the order", "yes": "says yes", "no": "says no",
    "question": "asks a question", "discount_or_refund": "asks for a discount or refund", "greeting": "says hello",
    "how_are_you": "asks how we are", "thanks": "says thank you", "friendly": "says something friendly, or goodbye",
    "off_topic": "talks about something else", "cannot_do": "asks for something the agent can't do", "abuse": "is angry", "frustrated": "is not happy with our replies", "opt_out": "wants no more messages",
    "wrong_person": "says they are not the customer", "want_human": "wants to talk to a person",
    "confused": "doesn't understand us", "no_pincode": "doesn't know the pincode",
    "are_you_there": "asks if we can help", "language_problem": "wants another language",
    "delivery_note": "has a wish for the courier", "explains": "explains why it failed",
    "not_now": "will answer later", "unclear": "not clear",
}
SMALL = {"yes", "no", "greeting", "how_are_you", "thanks", "friendly", "off_topic", "are_you_there", "not_now", "unclear"}
QUESTIONS = {
    "which_order": "which order this is", "returns": "how a return works", "amount": "how much to pay", "why_failed": "why it failed",
    "when_attempted": "when we tried", "address_on_file": "which address we have", "parcel_number": "the parcel number",
    "when_delivery": "when it will come", "who_are_you": "who we are", "summary": "all order details",
    "other": "something we have no answer for",
}
WRITTEN = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish", "ta": "Tamil",
           "tamil_roman": "Tamil in English letters", "other": "a language we don't support"}
OPEN = {
    "ask_slot": "a delivery day and time", "ask_day": "a delivery day", "ask_time": "a time of day", "ask_which": "which of their choices",
    "ask_saved": "whether the address we have is right",
    "ask_address": "the address, landmark and pincode", "ask_line1": "the house number and street",
    "ask_house": "the house or flat number", "ask_landmark": "a landmark", "ask_pincode": "the pincode",
    "ask_city": "the right city", "ask_which_city": "the city", "ask_payment": "online payment or cash",
    "ask_keep": "whether they still want it", "ask_open": "whether they still want it",
    "ask_change": "what to change in the plan", "confirm": "a yes to the plan",
}
NEXT = {
    ANGRY: "Apologise and ask how you can help. Don't promise money back.",
    ASKED_FOR_PERSON: "Take over and say hello. They asked for a person.",
    CLAIMS["already_paid"]: "Check the payment with the brand before anyone asks for cash again.",
    CLAIMS["already_received"]: "Check with the courier whether it was delivered. Don't book a new delivery before that.",
    QUESTION: "Answer their question.",
    NOTE: "Pass their wish on to the courier. The TMS has no field for it.",
    NO_PINCODE: "Find the pincode for their area, then save the address.",
    NOT_SERVED: "Ask for another address in an area we serve, or offer a return.",
    TOO_FAR: "Offer a day within the next 3 days, or agree what to do with the parcel.",
    CONFUSED: "Explain in simple words what we need.",
    NOT_UNDERSTOOD: "Read their last messages and answer them.",
    NO_REPLY: "They didn't answer our reminder. Decide whether to try another way or return the parcel.",
    UNKNOWN_REASON: "Find out from the courier why the delivery failed.",
    UNREADABLE: "The AI was not available. Read their last message and answer it.",
    FRUSTRATED: "Read the chat and answer what the agent missed.",
    STUCK: "Read the chat and ask in your own words.",
    CHANGE:
        "It is already booked. Ask the TMS team how to change it. Don't book a second delivery.",
    "A message was blocked because it sounded like a promise": "Read the chat and write the answer yourself.",
    "Customer said no after confirming": "It is already booked. Ask them what should change, then check with the TMS team.",
    "Wrong person": "Get the right phone number from the brand. Share no order details in this chat.",
    BLOCKED: "Don't message them. Decide with the brand what to do with the parcel.",
    "Wrote again after opting out": "Don't message them. Check whether the parcel needs a decision.",
    OPT_OUT_WAITING: "Nothing yet. We keep telling the TMS. If this stays, tell the TMS team.",
    WAITING: "Nothing yet. We keep trying to save it. If this stays, tell the TMS team.",
}
STATE = {"rebooked": "Delivery booked", "returned": "Return saved", "closed": "Closed"}


def _first_big(words: str) -> str:
    return words[:1].upper() + words[1:]


def _plan(plan: dict | None) -> str:
    plan, parts = plan or {}, []
    if plan.get("rto"):
        parts.append("return the parcel")
    if plan.get("line1"):
        parts.append("address: " + ", ".join(plan[k] for k in ("line1", "landmark", "city", "pincode") if plan.get(k)))
    if plan.get("prepaid"):
        parts.append("online payment")
    if plan.get("date"):
        slot = plan.get("slot")
        parts.append(f"delivery on {date.fromisoformat(plan['date']):%A %d %B}" + (f", {slot}" if slot else ""))
    elif plan.get("slot") in ("morning", "afternoon", "evening"):
        parts.append(f"delivery in the {plan['slot']}")
    return _first_big("; ".join(parts))


def _change(chat: Conversation) -> str | None:
    if not any(r["reason"] == CHANGE for r in chat.staff_reasons or []):
        return None
    return _plan({"rto": None, **((chat.draft or {}).get("change") or {})}) or None


def read_as(understood: dict | None) -> list[str]:
    """What the agent took from one message, in plain words."""
    form = understood or {}
    if not form.get("intents"):
        return []
    lines = ["The customer " + ", ".join(INTENTS.get(i, i) for i in form["intents"] if i != "unclear") + "."
             if set(form["intents"]) != {"unclear"} else "The agent could not tell what they want."]
    if form.get("date"):
        lines.append(f"Day: {date.fromisoformat(form['date']):%A %d %B}")
    elif form.get("day"):
        lines.append("Day: " + form["day"].replace("_", " "))
    if form.get("slot"):
        lines.append(f"Time: {form['slot']}")
    if form.get("questions"):
        lines.append("Asked about: " + ", ".join(QUESTIONS.get(q, q) for q in form["questions"]))
    if form.get("language_written") in WRITTEN:
        lines.append(f"Written in: {WRITTEN[form['language_written']]}")
    return lines


def next_step(reason: str) -> str:
    if reason.startswith("The TMS refused an update") or reason == "The parcel was already changed in the TMS":
        return "Check the parcel in the TMS, then tell the customer what happens now."
    return NEXT.get(reason, "Read the chat and decide.")


def summarize(chat: Conversation, messages: list[Message]) -> dict:
    wants = None
    for message in reversed(messages):
        intents = [i for i in (message.understood or {}).get("intents", []) if i not in SMALL]
        if message.sender == "customer" and intents:
            wants = {"what": _first_big(", ".join(INTENTS.get(i, i) for i in intents)), "text": message.text[:200]}
            break
    reasons = [r["reason"] for r in chat.staff_reasons or []]
    reasons.sort(key=lambda r: r not in URGENT)  # the order stays the same within each group
    done = chat.ndr.status in STATE
    open_question = None if done or chat.opted_out or chat.details_locked else OPEN.get(chat.asked or "")
    return {
        "wants": wants,
        "agreed": _plan(chat.agreed) or None,
        # Not confirmed by the customer yet, so staff must not treat it as agreed
        "discussed": _change(chat) if done else _plan(chat.draft) or None,
        "tms": STATE.get(chat.ndr.status, "Nothing booked yet"),
        "missing": open_question,
        "next": [next_step(r) for r in dict.fromkeys(reasons)],
    }
