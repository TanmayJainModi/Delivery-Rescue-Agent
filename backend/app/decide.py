"""Decides what to do with what the customer said. Fixed rules, no LLM and no TMS updates.

It keeps a draft of the fix, asks for whatever is missing, and when the draft is complete
repeats it back ("Shall I confirm?"). Only a clear yes to that exact plan makes it agreed.
Nothing here changes the TMS.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .ask import ASK, day_name, first_or_ask, plan_text, saved_address, slot_names
from .cities import PIN_CITY, city_named, take_out_city
from .contact_rules import IST
from .first_messages import QUESTION, order_name
from .models import Ndr
from .replies import REPLIES, answer
from .understand.llm import WEEKDAYS, Form, resolve_day
from .understand.words import LANDMARK_WORDS

DAYS_AHEAD = 3
# Latest hour (Indian time) to book each slot for the same day. Our assumption: the
# courier needs time to plan the run.
SAME_DAY_CUTOFF = {"morning": 9, "afternoon": 12, "evening": 16}
SLOTS = list(SAME_DAY_CUTOFF)
ADDRESS_QUESTIONS = {"ask_address", "ask_saved", "ask_line1", "ask_house", "ask_landmark", "ask_pincode",
                     "ask_city", "ask_which_city"}
PLAN_KEYS = ("rto", "line1", "landmark", "city", "pincode", "prepaid", "date", "slot")
ANGRY = "Customer is angry"
NOT_UNDERSTOOD = "The agent did not understand the customer twice"
TOO_FAR = "Customer wants a date more than 3 days away"
NOT_SERVED = "We don't deliver to the customer's pincode"
FIXES = {"new_slot", "fix_address", "address_ok", "pay_online", "pay_cash", "keep_order"}
CONFUSED = "Customer does not understand what we need"
NO_PINCODE = "Customer does not know the pincode"
CHANGE = "Customer wants to change a confirmed plan"
FRUSTRATED = "Customer is not happy with the agent's replies"
STUCK = "The agent asked the same question twice without getting further"
ADDRESS_KEYS = ("fixing_address", "line1", "landmark", "city", "said_city", "pincode", "pin_check", "no_pincode",
                "pin_tries", "pin_person", "no_house_number")
# After these the answer alone is enough. They are not a failed try at our question
NOT_AN_ANSWER = {"question", "greeting", "how_are_you", "thanks", "friendly", "off_topic", "are_you_there",
                 "delivery_note", "explains", "discount_or_refund", "cannot_do"}
EXPLAIN = {"ask_slot": "explain_slot", "ask_day": "explain_slot", "ask_time": "explain_slot",
           "ask_payment": "explain_payment", "ask_keep": "explain_keep", "ask_open": "explain_keep",
           "confirm": "explain_confirm"}


@dataclass
class Decision:
    asked: str                 # the question now open
    draft: dict                # what the customer has chosen so far
    lines: list[str] = field(default_factory=list)  # the reply
    flag: str | None = None    # why staff should look
    confirmed: bool = False    # a clear yes to the plan in `draft`
    cooperating: bool = False  # made a real request, so an old "angry" flag can go


def plan_of(draft: dict | None) -> dict:
    """Only what we would actually do, without our own notes."""
    return {k: v for k, v in (draft or {}).items() if k in PLAN_KEYS}


def waiting_line(change: dict | None, agreed: dict | None, language: str, saved: bool = True) -> str:
    """A change is with the team. The old booking still stands, so say that too."""
    text, change, agreed = ASK[language], change or {}, agreed or {}
    what = change_words(change, language)
    if not what or not agreed.get("date") or not saved:
        return text["change_waiting_plain"]
    return text["change_waiting"].format(change=what, slot=slot_names([agreed["slot"]], language),
                                         day=day_name(date.fromisoformat(agreed["date"]), language))


def change_words(change: dict, language: str) -> str:
    day = day_name(date.fromisoformat(change["date"]), language) if change.get("date") else ""
    return ", ".join(filter(None, (day, slot_names([change["slot"]], language) if change.get("slot") else "")))


def open_slots(day: date, now: datetime) -> list[str]:
    if day.weekday() == 6 or not 0 <= (day - now.date()).days <= DAYS_AHEAD:
        return []
    return [s for s in SLOTS if day > now.date() or now.hour < SAME_DAY_CUTOFF[s]]


def open_days(now: datetime) -> list[date]:
    days = [now.date() + timedelta(days=n) for n in range(DAYS_AHEAD + 1)]
    return [d for d in days if open_slots(d, now)]


class Decider:
    def __init__(self, form: Form, parts: dict[str, str], asked: str, draft: dict | None, ndr: Ndr,
                 language: str, now: datetime, check_pincode: Callable[[str], bool | None],
                 contact: str = "", agreed: dict | None = None,
                 settled: str = "saved_already", asks_more: bool = False,
                 wants_change: bool = False, change_open: bool = False,
                 use_old: bool = False, says_yes: bool = False, choices: list[dict] | None = None,
                 hurry: bool = False):
        """check_pincode: True if we deliver there, False if not, None if the TMS didn't answer.
        agreed: what they have already confirmed in this chat.
        settled: what to say if they confirm the same thing again.
        asks_more: the message also asks for something, so it is not a clear yes.
        wants_change: their words ask for a different day or time, perhaps without saying which.
        change_open: the team is still looking at an earlier change.
        choices: they gave two or three days and times, and we must ask which.
        hurry: they only want the short version."""
        self.hurry = hurry
        self.choices = choices or []
        self.wants_change, self.change_open = wants_change, change_open
        self.use_old = use_old  # "forget the new address, use the old one"
        self.says_yes = says_yes  # a yes word next to details, such as "haan, 30 dec evening fix karo"
        self.agreed, self.settled, self.asks_more = agreed or {}, settled, asks_more
        self.form, self.parts, self.asked, self.ndr = form, parts, asked, ndr
        self.draft = dict(draft or {})
        self.text, self.language = ASK[language], language
        self.now = now.astimezone(IST)
        self.check_pincode, self.contact = check_pincode, contact
        self.lines: list[str] = []
        self.fixing = False
        self.got: list[str] = []  # what they gave in this message, to say we have it
        self.reminding = False
        self.question = ""  # what we ask at the end of this reply
        self.flag: str | None = None

    def run(self) -> Decision:
        before, known = plan_of(self.draft), _known(self.draft)
        waiting = self.draft.get("change")
        unread = self.draft.get("unread")  # we could not read a message since we showed the plan
        decision = self._decide()
        decision.cooperating = self.fixing
        if waiting and self.change_open:
            decision.draft.setdefault("change", waiting)  # so we don't forget what they are waiting for
        # "Yes, send the link" or "yes, return it" repeats the plan we asked about: that is
        # a yes. "Yes, but in the morning" changes the plan, so we ask again.
        intents = set(self.form.intents)
        if self.says_yes and plan_of(self.draft) == before and intents <= {"new_slot", "keep_order", "pay_online", "address_ok"}:
            intents |= {"yes"}  # they repeat our plan and agree to it
        if intents == {"address_ok"} and not self.use_old and set(before) <= {"line1", "landmark", "city", "pincode"} and before.get("line1"):
            intents = {"yes"}  # "correct" to a plan that is only a new address
        clear_yes = (
            self.asked == "confirm" and not self.asks_more and not unread and plan_of(self.draft) == before
            and intents & {"yes", "return_parcel", "not_ordered"}
            # "Yes, if you give a discount" and "yes, but the address is wrong" are not a yes
            and not intents & {"no", "unclear", "discount_or_refund", "cannot_do"}
            and not (decision.asked != "confirm" and "fix_address" in intents))
        if not clear_yes:
            return self._not_again(decision, known)
        self.lines = []
        if before.get("date") and before["slot"] not in open_slots(
                date.fromisoformat(before["date"]), self.now):
            # They answered too late, for example the next day
            self.lines.append(self.text["time_passed"])
            self.draft.pop("date")
            self.draft["wants_slot"] = True
            return self._next()
        # The caller sends it to the TMS and adds how that went
        return Decision("agreed", self.draft, confirmed=True, cooperating=True)

    def _not_again(self, decision: Decision, known: dict) -> Decision:
        """Never the same question a third time: a person helps instead."""
        intents, draft = set(self.form.intents), decision.draft
        if (self.hurry or decision.asked != self.asked or decision.asked in ("agreed", "confirm", "ask_pincode") or not self.question
                or _known(draft) != known or intents & {"confused", "no_pincode", "language_problem"}):
            draft.pop("same", None)
            draft.pop("chatting", None)
            return decision
        if intents & NOT_AN_ANSWER:  # small talk is not a failed answer, so it has its own count
            draft["chatting"] = draft.get("chatting", 0) + 1
            answered = bool(intents & {"question", "cannot_do"})  # the caller adds that answer
            if draft["chatting"] >= (2 if answered else 3) and (len(decision.lines) > 1 or answered):
                decision.lines.remove(self.question)
            return decision
        draft["same"] = draft.get("same", 0) + 1
        if draft["same"] >= 2:
            decision.lines = [line for line in decision.lines if line not in (self.question, self.text["choose"])]
            decision.lines.append(self.text["stuck" if draft["same"] == 2 else "still_here"])
            decision.flag = decision.flag or STUCK
        return decision

    def remind(self) -> Decision:
        """Our open question again, for a customer who went quiet."""
        draft, self.reminding = self.draft, True
        if self.asked == "ask_which":
            return self._next()
        if draft.get("date"):
            free = open_slots(date.fromisoformat(draft["date"]), self.now)
            if not free or draft.get("slot", free[0]) not in free:
                self.lines.append(self.text["time_passed"])
                draft.pop("date")
                draft["wants_slot"] = True
                return self._next()
        return self._repeat()

    def _decide(self) -> Decision:
        intents = set(self.form.intents)
        returning = bool(intents & {"return_parcel", "not_ordered"})
        not_this = "cannot_do" in intents and (returning or "no" in intents or self.asked in ("ask_change", "ask_open"))
        if "cannot_do" in intents and returning:
            # "Not the kurta, I want a shoe": we can't, so they must choose what happens to the kurta
            returning = False
            intents -= {"return_parcel", "not_ordered"}
            self.form = self.form.model_copy(update={"intents": [i for i in self.form.intents if i in intents]})
        gave_address = bool(self.form.address or self.form.landmark or self.form.pincode
                            or self.asked in ("ask_city", "ask_which_city") and self._cities())
        fixing = bool(intents & FIXES or self.form.day or self.form.slot or gave_address)
        self.fixing = fixing or returning
        if self.fixing:
            self.draft.pop("closed", None)
            self.draft.pop("unclear", None)
        if self.choices and self.agreed.get("date"):
            self.flag = CHANGE  # staff can read both choices in the chat
            return Decision("agreed", self.draft, [self.text["change_person"]], self.flag)
        if self.agreed and self._changes_agreed_plan(intents, returning, gave_address):
            return self._change_to_team()
        if (self.asked == "agreed" and self.wants_change and self.agreed.get("date")
                and not self.form.day and not self.form.slot and not gave_address):
            return Decision("agreed", self.draft, [self.text["change_which"]], self.flag)
        if self.asked == "agreed" and intents == {"yes"}:
            return Decision("agreed", {}, [self._settled()])  # said again, so they know we saw it
        if self.asked == "agreed" and "no" in intents and not fixing:
            self.flag = "Customer said no after confirming"
            return Decision("agreed", {}, [self.text["change_person"]], self.flag)

        if self.hurry:
            if self.asked != "agreed":
                self.lines.append(self.text["in_short"].format(order=order_name(self.ndr)))
                return self._repeat()
            planned = self.agreed.get("date") and self.settled == "saved_already" and not self.change_open
            return Decision("agreed", self.draft, [answer("when_delivery", self.ndr, self.language, self.agreed)
                                                   if planned else self._settled()], self.flag)
        if "no_pincode" in intents and not returning and not self.form.pincode and self.asked != "agreed":
            return self._help_with_pincode(gave_address)
        if "discount_or_refund" in intents:
            self.lines.append(self.text["no_discount"])
            if not fixing and not returning:
                return self._repeat() if self.asked == "agreed" else self._ask("ask_keep")
        if "cannot_do" in intents and not fixing and "abuse" not in intents:
            # The caller has said that we can't, and told the team
            return self._ask("ask_keep") if not_this and self.asked != "agreed" else self._repeat()
        if returning and self.agreed.get("rto"):
            return Decision("agreed", {}, [self._settled()])
        if returning:
            reason = "Customer says not ordered" if "not_ordered" in intents else "Customer does not want it"
            # Keep the first reason if they are only agreeing to the return
            self.draft = self.draft if self.draft.get("rto") else {"rto": reason}
            return self._plan()
        if not fixing:
            if "abuse" in intents:
                return self._close_politely()
            if "frustrated" in intents:
                return self._not_helpful()
            if "off_topic" in intents:
                self.lines.append(self.text["off_topic"])
                return self._repeat()
            if "language_problem" in intents:
                return self._start_again()
            if "confused" in intents:
                return self._explain()
            if "are_you_there" in intents:
                if self.asked == "agreed":
                    return self._after_booking("here")
                self.lines.append(self.text["here"])
                return self._repeat()
            if "not_now" in intents and "yes" not in intents:
                # Repeating the question would push them. The reminder brings it up again
                return Decision(self.asked, self.draft, [self.text["take_time"]], self.flag)
            if "explains" in intents and not intents & {"yes", "no"}:
                if self.asked != "agreed":
                    self.lines.append(self.text["told_us"])
                return self._repeat()
            small_talk = {"how_are_you": "fine", "greeting": "hello", "thanks": "welcome",
                          "friendly": "warm"}
            for intent, reply in small_talk.items():
                if intent in intents and not intents & {"yes", "no", "question"}:
                    if self.asked == "agreed" and intent == "friendly":  # they are leaving
                        return Decision("agreed", self.draft, [self.text["warm_end"]], self.flag)
                    if self.asked == "agreed" and intent != "thanks":
                        return self._after_booking(reply)
                    self.lines.append(self.text[reply])
                    if self.asked == "confirm":  # the plan is still on their screen
                        return Decision("confirm", self.draft, [*self.lines, self.text["confirm_above"]])
                    return self._repeat()
            if intents >= {"no", "question"} and self.asked in ADDRESS_QUESTIONS:
                return self._repeat()  # they need help, so this is not "I don't want it"
            if "yes" in intents or "no" in intents:
                if done := self._yes() if "yes" in intents else self._no():
                    return done
            elif intents == {"unclear"}:
                self.draft["unclear"] = self.draft.get("unclear", 0) + 1
                if self.draft["unclear"] >= 2:
                    self.flag = NOT_UNDERSTOOD
                self.lines.append(self.text["sorry"])
                return self._repeat()
            elif (self.asked in ("ask_address", "ask_saved") and "address_on_file" in self.form.questions
                  and saved_address(self.ndr)):
                return self._ask("ask_saved")
            elif intents & {"question", "delivery_note"}:
                return self._repeat()

        if self.agreed and self._already_agreed(intents):
            self.lines.append(self._settled())
            return self._repeat()
        if fixing:
            self.draft.pop("rto", None)
        if (self.asked in ("ask_landmark", "ask_house") and intents == {"fix_address"}
                and not gave_address):
            self._no()  # "there is no landmark near me"
        elif "address_ok" in intents and not gave_address and self.asked == "ask_city":
            self.draft["said_city"] = PIN_CITY.get(self.draft.get("pincode", "")[:3])  # "the pincode is right"
            self._settle_city()
        elif "address_ok" in intents and not gave_address and self.asked == "ask_line1" and self._new_address_begun():
            self.draft["line1"] = (self.ndr.address or {}).get("line1", "")  # only the street was right
        elif "address_ok" in intents and not gave_address:
            self._use_saved_address()
        elif "fix_address" in intents or gave_address:
            self._take_address()
        elif self.asked == "ask_saved" and "yes" in intents:  # "yes, and come tomorrow"
            self._use_saved_address()
        if "pay_online" in intents:
            if not self.draft.get("prepaid"):
                self.lines.append(self.text["can_pay"])
            self.draft["prepaid"] = True
            self.draft.pop("cash", None)
        if "pay_cash" in intents:
            self.draft["cash"] = True
            self.draft.pop("prepaid", None)
            self.lines.append(self.text["cash"])
        if self.choices:
            self._take_choices()
        elif self.form.day or self.form.slot:
            self._take_slot()
        elif "new_slot" in intents or "pay_cash" in intents:
            self.draft["wants_slot"] = True
        return self._next()

    # ---- taking in what they said ----

    def _new_address_begun(self) -> bool:
        return any(self.draft.get(k) for k in ("landmark", "pincode"))

    def _use_saved_address(self) -> None:
        """The address we have is right after all, so forget a new one they had started."""
        if self.use_old or self.asked != "confirm":  # there, "correct" is about the plan on their screen
            for key in ADDRESS_KEYS:
                self.draft.pop(key, None)
        self.draft["address_ok"] = True

    def _take_address(self) -> None:
        draft, form = self.draft, self.form
        draft["fixing_address"] = True
        if draft.pop("address_ok", None):
            draft["saved_was_ok"] = True
        address = ", ".join(self.parts[label] for label in form.address if not label.startswith("CITY"))
        landmark = self.parts.get(form.landmark or "", "")
        if self.asked == "ask_landmark" and (whole := self._whole_address()):
            address, landmark = whole, landmark if landmark not in whole else ""
            draft.pop("landmark", None)
        cities = self._cities()
        if self.asked == "ask_city" and len({city_named(c) for c in cities}) > 1:
            return  # they named both, and it is not clear which is right: ask again
        if self.asked == "ask_pincode" and form.pincode and draft.get("line1") and not _has_digit(address):
            address = ""  # "found it, 400050" is not a new address
        if self.asked == "ask_which_city" and address and not cities:
            address, cities = "", [address]
        if self.asked == "ask_landmark" and not self._whole_address() and draft.get("line1") and address and not landmark:
            address, landmark = "", address  # we asked for a landmark, so that is what this is
        saved_line = (self.ndr.address or {}).get("line1", "")
        if address:
            draft.pop("saved_was_ok", None)  # they moved on to another street
        if not address and saved_line and (any(p.startswith("OLDADDRESS") for p in self.parts)
                                           or draft.pop("saved_was_ok", None) and (landmark or form.pincode)):
            draft["line1"] = saved_line  # "77 Purani Haveli is right, only add a landmark"
        if (self.asked in ("ask_landmark", "ask_pincode", "ask_city") and _has_digit(draft.get("line1", ""))
                and not _has_digit(address)):
            address = ""  # a few loose words don't replace a street with a number
        if address:
            if self.asked == "ask_house" and draft.get("line1") and not _has_digit(draft["line1"]):
                address = f"{address}, {draft['line1']}"
            address = _new_number(address, draft.get("line1", "")) or address
            address, city = take_out_city(address)
            cities = cities or [city] * bool(city)
            if not landmark and "landmark" not in draft:
                address, landmark = _find_landmark(address)
            draft["line1"] = address
            self.got.append(address)
        if landmark:
            draft["landmark"] = landmark
            self.got.append(landmark)
        pins = [label for label in self.parts if label.startswith("PINCODE")]
        label = form.pincode or (pins[0] if len(pins) == 1 else None)
        if cities:
            draft["said_city"] = city_named(cities[-1]) or cities[-1].title()
        if label:
            self._take_pincode(self.parts[label])
        elif self.asked == "ask_city" and draft.get("said_city") != PIN_CITY.get(draft.get("pincode", "")[:3]):
            draft.pop("pincode", None)  # the city was right, so the pincode is not
        self._settle_city()

    def _whole_address(self) -> str:
        """We asked only for a landmark, but "84 street, banglore, shima mall, 345679" is a new address."""
        places = [value for label, value in self.parts.items() if label.startswith(("ADDRESS", "WORDS"))]
        more = any(label.startswith(("PINCODE", "CITY")) for label in self.parts)
        return ", ".join(places) if more and places and _has_digit(places[0]) else ""

    def _cities(self) -> list[str]:
        """The cities they named. If the LLM could tell which one is right, only that one."""
        if self.form.city:
            return [self.parts[self.form.city]]
        return [value for label, value in self.parts.items() if label.startswith("CITY")]

    def _settle_city(self) -> None:
        """The city that belongs in the address. Left empty if we have to ask."""
        draft = self.draft
        pincode, said, saved = draft.get("pincode", ""), draft.get("said_city"), self.ndr.address or {}
        by_pincode = PIN_CITY.get(pincode[:3])
        if by_pincode and said in PIN_CITY.values() and said != by_pincode:
            draft.pop("city", None)
            return
        near_old_address = pincode and pincode[:3] == str(saved.get("pincode", ""))[:3]
        if city := said or by_pincode or (saved.get("city") if near_old_address else None):
            draft["city"] = city
        else:
            draft.pop("city", None)

    def _help_with_pincode(self, gave_address: bool) -> Decision:
        draft = self.draft
        self.fixing = True
        if gave_address:
            self._take_address()
        draft["fixing_address"] = True
        draft.pop("address_ok", None)
        if not draft.get("no_pincode"):
            draft["no_pincode"] = True
            draft["pin_tries"] = draft.get("pin_tries", 0) + 1
            self.lines.append(self.text["pin_help"])
        elif draft.get("line1") and "landmark" in draft:
            self._pincode_failed(None)
        return self._next()

    def _start_again(self) -> Decision:
        """They could not read what we wrote, so say it all again in their language."""
        self.lines.append(self.text["lang_ok"])
        self.draft["times"] = {}
        if self.asked != "agreed" and not plan_of(self.draft):
            self.lines += [answer(q, self.ndr, self.language) for q in ("which_order", "why_failed")]
        return self._repeat()

    def _explain(self) -> Decision:
        """They don't understand what we want: say it in simpler words, then ask again."""
        if self.asked == "agreed":
            return self._after_booking("here")
        self.draft["confused"] = self.draft.get("confused", 0) + 1
        if self.draft["confused"] >= 3:
            self.flag = CONFUSED
        if self.asked == "ask_change" and plan_of(self.draft):
            self.asked = "confirm"
        key = EXPLAIN.get(self.asked)
        if self.asked in ADDRESS_QUESTIONS and self.ndr.reason_code == "ADDRESS_ISSUE":
            key = "explain_address"
        if key:
            self.lines.append(self.text[key].format(order=order_name(self.ndr)))
        return self._repeat()

    def _after_booking(self, opening: str) -> Decision:
        """Small talk when everything is done: say once how things stand, then stay brief."""
        hello = self.text[opening]
        if self.draft.get("chatted"):
            reply = hello if opening == "here" else f"{hello} {self.text['how_help']}"
            return Decision("agreed", self.draft, [reply], self.flag)
        self.draft["chatted"] = True
        if self.change_open:
            return Decision("agreed", self.draft, [f"{hello} {self._settled()}"], self.flag)
        if self.settled != "saved_already":
            status = self.text[self.settled]
        elif self.agreed.get("date"):
            status = REPLIES[self.language]["delivery_planned"].format(
                day=day_name(date.fromisoformat(self.agreed["date"]), self.language),
                slot=slot_names([self.agreed["slot"]], self.language))
        else:
            status = self.text["rto_set" if self.agreed.get("rto") else "saved_already"]
        return Decision("agreed", self.draft, [f"{self.text[opening]} {status} {self.text['need_help']}"], self.flag)

    def _take_pincode(self, pincode: str) -> None:
        self.draft.pop("pincode", None)
        if not re.fullmatch(r"[1-9][0-9]{5}", pincode):
            self._pincode_failed(None, self.text["bad_pincode"])
            return
        if self.check_pincode(pincode) is False:
            self._pincode_failed(NOT_SERVED, self.text["not_served"].format(pincode=pincode))
            return
        # If the TMS didn't answer we go on: it checks the pincode again when we save.
        self.draft["pincode"] = pincode
        if self.draft.pop("pin_tries", 0):
            self.draft["pin_check"] = True  # it may be a guess

    def _pincode_failed(self, flag: str | None, problem: str = "") -> None:
        """After two failed tries more guessing doesn't help: a person finds the pincode."""
        self.draft["pin_tries"] = self.draft.get("pin_tries", 0) + 1
        if self.draft["pin_tries"] >= 2:
            self.flag = flag or NO_PINCODE
            if not self.draft.get("pin_person"):
                self.lines.append(self.text["pin_failed" if problem else "pin_person"])
                self.draft["pin_person"] = "new"
                return
        if problem:
            self.lines.append(problem)

    def _open_choices(self) -> list[dict]:
        return [c for c in self.draft.get("choices") or [] if c["slot"] in open_slots(date.fromisoformat(c["date"]), self.now)]

    def _take_choices(self) -> None:
        for key in ("date", "slot", "any_day"):
            self.draft.pop(key, None)
        self.draft["wants_slot"], self.draft["choices"] = True, self.choices
        possible = self._open_choices()
        if len(possible) == 1:  # the other can't be booked, so there is nothing to choose
            self.draft.update(possible[0])
        elif not possible:
            self.lines.append(self.text["time_passed"])

    def _take_slot(self) -> None:
        draft, form = self.draft, self.form
        draft.pop("choices", None)
        draft["wants_slot"] = True
        if form.slot in SLOTS:
            draft["slot"] = form.slot
            if draft.get("any_day") and not form.day and draft.get("date") \
                    and form.slot not in open_slots(date.fromisoformat(draft["date"]), self.now):
                form = form.model_copy(update={"day": "any"})  # we picked that day, not they
        elif form.slot == "any":
            draft["slot"] = "any"
        if not form.day:
            if form.slot in SLOTS:
                self.got.append(slot_names([form.slot], self.language))
            return
        draft.pop("date", None)
        draft["any_day"] = form.day == "any"
        days = open_days(self.now)
        if form.day == "any":
            wanted = draft.get("slot", "any")
            day = next((d for d in days if wanted == "any" or wanted in open_slots(d, self.now)), None)
        else:
            day = resolve_day(form, self.now.date())
            if form.day in WEEKDAYS and day and (day - self.now.date()).days == 7 and self.now.date() in days:
                day = self.now.date()  # "Monday" on a Monday: next week can't be booked, today can
        if form.day == "sunday" and day.weekday() == 6 and day > self.now.date() + timedelta(days=DAYS_AHEAD):
            self.lines.append(self.text["sunday"])  # the real reason, even if it is also too far
        elif form.day == "later" or day is None or (day - self.now.date()).days > DAYS_AHEAD:
            self.lines.append(self.text["too_far"])
            if draft.get("too_far"):
                self.flag = TOO_FAR
            draft["too_far"] = True
        elif day.weekday() == 6:
            self.lines.append(self.text["today_sunday" if day == self.now.date() else "sunday"])
        elif day not in days:
            self.lines.append(self.text["time_passed"])
        else:
            draft["date"] = day.isoformat()
            self.got.append(day_name(day, self.language))

    def _yes(self) -> Decision | None:
        """A Decision if that settles it, None to work out the next question."""
        if self.asked in ("confirm", "ask_house", "ask_payment", "agreed"):
            return self._repeat()  # a yes to the plan is handled in run()
        if self.asked in ("ask_slot", "ask_day", "ask_time"):
            if self.draft.pop("only_yes", None):
                return self._suggest()
            self.draft["only_yes"] = True
            self.lines.append(self.text["choose"])
            return self._repeat()
        if self.asked == "ask_which":
            self.lines.append(self.text["choose"])
            return self._repeat()
        if self.asked == "ask_saved":
            self._use_saved_address()
            return None
        if self.asked == "ask_line1":
            self.draft["line1"] = (self.ndr.address or {}).get("line1", "")
        elif self.asked == "ask_address":
            # Yes to what? The courier may have failed there, so show it and ask
            return self._ask("ask_saved" if saved_address(self.ndr) else "ask_address")
        return None

    def _suggest(self) -> Decision:
        """They only say yes, so offer our earliest time. Nothing is booked before a yes to it."""
        self.form = self.form.model_copy(update={"day": None if self.draft.get("date") else "any",
                                                 "slot": None if self.draft.get("slot") in SLOTS else "any"})
        self._take_slot()
        self.got = []
        decision = self._next()
        if decision.asked == "confirm":
            decision.lines.insert(0, self.text["suggest"])
        return decision

    def _no(self) -> Decision | None:
        if self.asked == "confirm":
            return self._ask("ask_change")
        if self.asked in ("ask_keep", "ask_open"):
            self.draft = {"rto": "Customer does not want it"}
            return self._plan()
        if self.asked == "ask_which":  # neither
            self.draft.pop("choices", None)
            return self._ask("ask_slot")
        if self.asked == "ask_saved":
            self.draft["fixing_address"] = True
            return self._ask("ask_address")
        if self.asked == "ask_landmark":
            self.draft["landmark"] = ""
        elif self.asked == "ask_house":
            self.draft["no_house_number"] = True
        elif self.asked == "ask_payment":
            self.draft["wants_slot"] = True
        elif self.asked in ("ask_line1", "ask_pincode", "ask_change"):
            return self._repeat()
        else:
            return self._ask("ask_keep")
        return None

    # ---- the next question ----

    def _next(self) -> Decision:
        draft = self.draft
        if draft.get("fixing_address"):
            missing = [k for k in ("line1", "landmark", "pincode") if k not in draft]
            if draft.get("no_pincode") and len(missing) > 1 and "pincode" in missing:
                missing.remove("pincode")  # they don't have it, so first the rest
                return self._ask("ask_" + missing[0], *("ask_" + m for m in missing[1:]))
            if len(missing) == 3:
                return self._ask("ask_address")
            if "line1" in missing:
                return self._ask("ask_line1")
            if not _has_digit(draft["line1"]) and not draft.get("no_house_number"):
                return self._ask("ask_house")
            if missing:
                return self._ask("ask_" + missing[0], *("ask_" + m for m in missing[1:]))
            if not draft.get("city"):
                self._settle_city()
            if not draft.get("city"):
                return self._ask("ask_city" if PIN_CITY.get(draft["pincode"][:3]) else "ask_which_city")

        if draft.get("wants_slot"):
            if len(self._open_choices()) > 1:
                return self._ask("ask_which")
            draft.pop("choices", None)
            if not draft.get("date"):
                # We can only offer days on which the chosen time is still open
                return self._ask("ask_day" if draft.get("slot") or draft.get("too_far") or self.lines
                                 else "ask_slot")
            free = open_slots(date.fromisoformat(draft["date"]), self.now)
            if draft.get("slot") == "any" and free:
                draft["slot"] = free[0]
            if draft.get("slot") and draft["slot"] not in free:
                self.lines.append(self.text["time_passed"])
                draft.pop("slot")
            if not draft.get("slot"):
                return self._ask("ask_time" if free else "ask_day")
            if (self.ndr.reason_code == "ADDRESS_ISSUE"
                    and not draft.get("fixing_address") and not draft.get("address_ok")
                    and not self.agreed.get("line1")):
                # A new day alone would fail again, so the address comes first
                self.lines.append(self.text["noted"].format(
                    day=day_name(date.fromisoformat(draft["date"]), self.language),
                    slot=slot_names([draft["slot"]], self.language)))
                return self._ask("ask_address")

        if draft.get("date") or draft.get("line1") or draft.get("prepaid"):
            return self._plan()
        # They want it, but haven't said more: go back to what this delivery needs.
        first = QUESTION.get(self.ndr.reason_code, "ask_open")
        if first in ("ask_keep", "ask_open") or draft.get("address_ok") or self.asked == "ask_payment":
            first = "ask_slot"
        return self._ask(first)

    def _question(self, key: str) -> str:
        # Our first message asked the first question once already
        times = self.draft.setdefault("times", {QUESTION.get(self.ndr.reason_code, "ask_open"): 1})
        times[key] = times.get(key, 0) + 1
        if key == "ask_pincode" and self.draft.get("pin_person"):
            new, self.draft["pin_person"] = self.draft["pin_person"] == "new", "told"
            return "" if new else self.text["pin_waiting"]
        if times[key] > 1 and not self.reminding and (shorter := self.text.get(f"{key}_again")):
            return shorter
        if key == "ask_day":
            slot = self.draft.get("slot")
            days = [d for d in open_days(self.now)
                    if slot not in SLOTS or slot in open_slots(d, self.now)]
            return self.text[key].format(days=" / ".join(day_name(d, self.language) for d in days))
        if key == "ask_time":
            free = open_slots(date.fromisoformat(self.draft["date"]), self.now) \
                if self.draft.get("date") else SLOTS
            return self.text[key].format(slots=slot_names(free, self.language))
        if key == "ask_which":
            return self.text[key].format(choices="\n".join(
                f"{n}. {day_name(date.fromisoformat(c['date']), self.language)}, {slot_names([c['slot']], self.language)}"
                for n, c in enumerate(self._open_choices(), 1)))
        if key == "ask_city":
            pincode = self.draft["pincode"]
            return self.text[key].format(pincode=pincode, pin_city=PIN_CITY[pincode[:3]], city=self.draft["said_city"])
        if key == "ask_saved":
            return self.text[key].format(address=saved_address(self.ndr))
        if key == "ask_line1" and (old := (self.ndr.address or {}).get("line1")):
            return self.text["ask_line1_same"].format(line1=old)
        return first_or_ask(key, self.language)

    def _ask(self, key: str, *also: str) -> Decision:
        if self.got and key in ("ask_line1", "ask_house", "ask_landmark", "ask_pincode", "ask_time", "ask_day"):
            self.lines.insert(0, self.text["got_it"].format(what=", ".join(self.got)))
        questions = "\n".join(filter(None, (self._question(k) for k in (key, *also))))
        self.question = questions
        return Decision(key, self.draft, [*self.lines, *([questions] if questions else [])], self.flag)

    def _plan(self) -> Decision:
        plan = plan_text(self.draft, self.ndr, self.language)
        self.draft.pop("unread", None)  # they see it again now
        if self.draft.get("line1") and self.draft.pop("pin_check", None):
            self.lines.append(self.text["pin_check"].format(pincode=self.draft["pincode"]))
        return Decision("confirm", self.draft, [*self.lines, plan], self.flag)

    def _already_agreed(self, intents: set) -> bool:
        """They only repeat what is confirmed, such as "tomorrow evening, right?"."""
        agreed = self.agreed
        wants_slot = bool(self.form.day or self.form.slot or intents & {"new_slot", "keep_order", "pay_cash"})
        wants_online = "pay_online" in intents
        return bool((wants_slot or wants_online or "address_ok" in intents)
                    and (not wants_slot or agreed.get("date"))
                    and (not wants_online or agreed.get("prepaid"))
                    and "fix_address" not in intents)

    def _changes_agreed_plan(self, intents: set, returning: bool, gave_address: bool) -> bool:
        """Adding something new is fine (a slot after paying online). Changing what they
        already confirmed is not: a second booking could send the courier twice."""
        agreed, form = self.agreed, self.form
        if agreed.get("rto"):
            return self.fixing and not returning
        if returning:
            return True
        if agreed.get("prepaid") and "pay_cash" in intents:
            return True
        if agreed.get("line1") and (gave_address or "fix_address" in intents):
            return True
        if agreed.get("date") and (form.day or form.slot):
            day = resolve_day(form, self.now.date())
            return bool(form.day and (day is None or day.isoformat() != agreed["date"])
                        or form.slot not in (None, "any", agreed["slot"]))
        return False

    def _change_to_team(self) -> Decision:
        """We must not book twice, so a person changes it. We remember what they asked for."""
        self.flag, form = CHANGE, self.form
        old = self.draft.get("change") or {} if self.change_open else {}
        day = resolve_day(form, self.now.date()) if form.day else None
        change = {"date": day.isoformat() if day else None if form.day else old.get("date"),
                  "slot": form.slot if form.slot in SLOTS else old.get("slot")}
        if change["slot"] and not form.day and not change["date"]:
            change["date"] = self.agreed.get("date")  # only another time on the same day
        change = {k: v for k, v in change.items() if v}
        what = change_words(change, self.language) if form.day or form.slot else ""
        line = self.text["change_asked"].format(change=what) if what else self.text["change_person"]
        return Decision("agreed", {"change": change} if change else {}, [line], self.flag)

    def _settled(self) -> str:
        if self.change_open:
            return waiting_line(self.draft.get("change"), self.agreed, self.language, self.settled == "saved_already")
        return self.text[self.settled]

    def _not_helpful(self) -> Decision:
        """Annoyed with us, but not insulting us: own it. The second time, a person takes over."""
        self.draft["frustrated"] = self.draft.get("frustrated", 0) + 1
        if self.draft["frustrated"] >= 2:
            return Decision(self.asked, self.draft, [REPLIES[self.language]["person"]], FRUSTRATED)
        self.lines.append(self.text["not_helpful"])
        return self._repeat()  # so they still know what we need

    def _repeat(self) -> Decision:
        if self.asked == "agreed":  # nothing is open, so there is nothing to repeat
            return Decision("agreed", self.draft, self.lines, self.flag)
        return self._plan() if self.asked == "confirm" else self._ask(self.asked)

    def _close_politely(self) -> Decision:
        """No argument and no change. The apology is said once. After that one short line,
        because silence looks as if the agent is broken."""
        if self.draft.get("closed"):
            return Decision(self.asked, self.draft, [self.text["still_here"]], ANGRY)
        self.draft["closed"] = True
        contact = self.text["contact_at"].format(contact=self.contact) if self.contact \
            else self.text["contact_here"]
        return Decision(self.asked, self.draft, [self.text["abuse"].format(contact=contact)],
                        ANGRY)


def _known(draft: dict) -> dict:
    """What we have learned so far. If this does not change, our question got us nowhere."""
    return {k: draft.get(k) for k in (*PLAN_KEYS, "address_ok", "said_city", "cash", "no_house_number")}


_ONLY_A_NUMBER = re.compile(r"(?:(?:flat|house|plot|door|shop|h)\s*)?(?:no\.?\s*|number\s*)?#?[a-z]?-?\d+[a-z]?(?:[/-]\d+)?", re.I)


def _new_number(new: str, old: str) -> str | None:
    """"House 15, not 5" corrects "House 5, Old Colony": only the number changes."""
    first, comma, rest = old.partition(",")
    if comma and _ONLY_A_NUMBER.fullmatch(new.strip()) and _ONLY_A_NUMBER.fullmatch(first.strip()):
        return f"{new.strip()},{rest}"
    if _ONLY_A_NUMBER.fullmatch(new.strip()) and (street := re.fullmatch(r"\d+[a-z]?(?:[/-]\d+)?(\s+[^\d\W].*)", old.strip(), re.I)):
        return new.strip() + street[1]  # "91, not 19" corrects "19 Park Street"
    return None


def _find_landmark(line1: str) -> tuple[str, str]:
    """"84 street, shima mall" becomes "84 street" and "shima mall"."""
    first, *parts = [p.strip() for p in line1.split(",")]
    for part in reversed(parts):
        words = part.casefold().split()
        if len(words) >= 2 and words[-1] in LANDMARK_WORDS and not _has_digit(part):
            parts.remove(part)
            return ", ".join([first, *parts]), part
    return line1, ""


def _has_digit(value: str) -> bool:
    return any(c.isdigit() for c in value)
