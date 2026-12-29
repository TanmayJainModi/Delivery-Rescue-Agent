"""Handles one customer message, from start to finish.

understand (LLM) -> decide (fixed rules) -> save in the TMS -> reply. The agent works out a
plan with the customer, and only a clear yes to it changes the TMS.
"""
import logging
import re
import threading
from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .ask import ASK, saved_address
from .contact_rules import IST, record_opt_out
from .decide import ADDRESS_QUESTIONS, ANGRY, CHANGE, FIXES, NOT_UNDERSTOOD, Decider, Decision, open_days, plan_of, waiting_line
from .messaging import NO_REPLY, clear_flags, flag_for_staff, is_blocked, save_from_customer, send_to_customer
from .models import Conversation, LlmCall, Message, TimelineEvent, utc_now
from .replies import REPLIES, answer, first_question
from .save_plan import PENDING, REVIEW, PlanSaver
from .tms import TmsClient, TmsError, TmsWriter
from .understand.choices import pick, two_choices
from .understand.language import in_unsupported_script, next_language, script_of
from .understand.llm import QUESTION_MEANING, BackupReader, Form, GeminiReader, LlmFailed, resolve_day
from .understand.masking import mask
from .understand.simple import read_simple
from .understand.spot import (asks_about_returns, asks_what_is_the_matter, asks_who, asks_why_we_write, has_no_landmark, introduced_name, is_in_a_hurry, is_someone_else, only_a_name, only_says_bye, only_says_they_have_a_question,
                              prefers_cash, wants_money, wants_other_product, wants_our_help)
from .understand.stop import find_stop
from .understand.words import ADDRESS_WORDS, AREA_WORDS, LANDMARK_WORDS

log = logging.getLogger(__name__)


class _AddressHidden:
    """The parcel as we may talk about it with someone who is not the customer."""
    address: dict = {}

    def __init__(self, ndr):
        self._ndr = ndr

    def __getattr__(self, name):
        return getattr(self._ndr, name)


OPT_OUT_WAITING = "Opt-out not confirmed by the TMS yet"
QUESTION = "Customer asked something the agent can't answer"
PRIVATE = "Someone who may not be the customer asked for their details"
DAY_FROM_TODAY = {0: "today", 1: "tomorrow", 2: "day_after_tomorrow", 3: "in_3_days"}
NOTE = "Customer left a wish for the courier"
CANNOT_DO = "Customer asked for something the agent can't do"
CLAIMS = {"already_paid": "Customer says they already paid",
          "already_received": "Customer says they already have the parcel"}
EARLIER_MESSAGES = 6  # of the customer's, with what we said to each
_LABEL_NUMBER = re.compile(r"(?<=[A-Z])_\d+(?=\])")  # old labels must not look like new ones
UNREADABLE = "The agent could not read a message"
# A clock time, such as "2 pm" or "5 baje"
CLOCK_TIME = re.compile(
    r"\d\s*(?:am|pm|a\.m|p\.m|o'?clock|baje|bje|bajey|mani|बजे|மணி)(?![a-z])|\d:\d\d", re.I)
# "I want to change the delivery time" names no new time, and the LLM only sees a new slot
CHANGE_WORDS = re.compile(
    r"\bchang|\bresched|\bpostpon|\bprepon|\binstead\b|\b(?:different|another|other|new) (?:day|time|date|slot)"
    r"|\bbadal|\bbadl|\bmaath|\bmaatr|बदल|மாற்ற|மாத்த", re.I)
TIME_WORDS = re.compile(r"\b(?:time|timing|day|date|slot|delivery|din|samay|neram|naal|theth?i)\b|दिन|समय|टाइम|डिलीवरी|நேர|நாள|டெலிவரி", re.I)
# Between midnight and 5 am. The LLM would call it evening, which is not what they asked for
NIGHT = re.compile(r"\bmid ?night\b|(?<![\d:.])(?:12|0?[1-4])(?:[:.]\d\d)?\s*a\.?m\b|\ba?adhi raa?t\b|\bnalliravu\b"
                   r"|\braa?t (?:ko |ke )?(?:12|[1-4])\b|आधी रात|நள்ளிரவு", re.I)
_PLACE = r"(?:\W+\w+)?\W+(?:add?ress?|adrs|pata|pate|place|location|jagah|vilasam|पत[ाे]|जगह|முகவரி|இட)"
ANOTHER = re.compile(r"(?:\b(?:an)?other|\bdifferent|\bnew|\bd[ou]o?sr\w+|\balag|\bnay[ae]|\bvera|\bpudhu|दूसर\w+|दूसरे|अलग|नया|नए|வேற|வேறு|புதிய)" + _PLACE, re.I)
# "Use the old address": the LLM often takes this for a new one
OLD_ADDRESS = re.compile(r"(?:\b(?:old|previous|earlier|same|existing|saved|original|puran[aei]|puraan[aei]|wahi|pazhaya|pazhe|adhe)"
                         r"|\bpehle ?wal[aei]|पुरान[ाेी]|पहले वाल[ाेी]|वही|பழைய|அதே)" + _PLACE
                         + r"|\badd?ress? (?:that )?you (?:already )?have\b", re.I)
NOT_THERE = re.compile(r"\bnot\b|n'?t\b|\bwrong|\bgalat|\bchang|\bbadal|\bbadl|\bmoved|\bshift|\bno longer|\b(?:pe|par) (?:nahi|mat)|\bthappu"
                       r"|गलत|ग़लत|बदल|पर नहीं|पर मत|தவற|மாற்ற|வேண்டாம்\s*$|\?|\d", re.I)
TANGLISH = re.compile(r"\b(?:anupp\w+|venum|vendaam?|venaam|naan|neenga|unga\w*|enga|enna|eppo|pannu\w*|irukk?\w+|sollu\w*|vaanga|varum|illa(?:na)?|naalai\w*|kodu\w*)\b", re.I)
HINDI = re.compile(r"\b(?:hai|ho|kya|nahi|haan|karo|kar|bhej\w*|ko|ka|ki|mein|aap|mera|mujhe|kal|raha|gaya|bhai)\b", re.I)
FOR_SOMEONE = re.compile(r"\b(?:madam|maam|sir|boss|maid|kaamwali|servant|helper|on behalf|for (?:my|her|him)|(?:her|his|their) (?:\w+)|wife|husband|son|daughter|mother|father|mom|dad|brother|sister|neighbou?r|roommate)\b"
                         r"|मैडम|साहब|कामवाली|नौकर|के घर से|की (?:माँ|पत्नी|बहन|बेटी)|का (?:भाई|बेटा|पति)|ke ghar se|ki (?:wife|behan|beti|maa)|ka (?:bhai|beta|pati)"
                         r"|மேடம்|சார்|அம்மா|மகன்|மகள்|மனைவி|கணவர்|தம்பி|அக்கா", re.I)
NOT_THEIRS = re.compile(r"\bwrong|\bgalat|\bnumber|\bno such|don'?t know|nahi jaant|गलत|ग़लत|नंबर|नहीं जानत|நம்பர்|தப்பா|தவற|தெரியாது|thappu|theriyaadh?u", re.I)
SCAM = re.compile(r"\bscam|\bfraud|\bfake\b|\bproof\b|\bgenuine|\bdhokha|फ्रॉड|धोखा|மோசடி", re.I)
SAD_NEWS = re.compile(r"passed away|\bdeath\b|\bfuneral|\bdehant|\bguzar ga|\badmit(?:ted)?\b|\baccident\b|मृत्यु|देहांत|निधन|गुज़?र ग|एडमिट|एक्सीडेंट|இறந்து|காலமான|விபத்து|\biranth?dhu|\bsaavu", re.I)
# (?!\w), not \b: Hindi and Tamil words often end in a vowel sign, where \b does not work
YES_WORD = re.compile(r"^\W*(?:yes|yeah|yep|ok|okay|haan|ha|han|ji|aama\w*|seri|sari|हाँ|हां|जी|ஆம்|ஆமா\w*|சரி)(?!\w)|\b(?:confirm(?:ed)?|pakka|fix|final|done)\b|पक्का|कन्फर्म|உறுதி", re.I)
BUT = re.compile(r"\b(?:no|not|nahi|nahin|mat|but|lekin|par|if|agar|only if|wait|instead|change|illa|aana|don'?t|vend[a]+m)\b|\?|नहीं|मत|लेकिन|अगर|பில்லை|இல்லை|வேண்டாம்|ஆனா", re.I)
# Only a day or a time. After "Shall I confirm?" the LLM calls this a yes, but it may be a half-heard answer
ONLY_WHEN = re.compile(r"(?:[\s.,!।]|\b(?:in|the|on|at|to|ko|mein)\b|को|में|(?:today|tomorrow|morning|afternoon|evening|(?:mon|tues|wednes|thurs|fri|satur)day"
                       r"|aaj|kal|parso|subah|dopahar|shaam|sham|naalai\w*|naalaikku|kaalai\w*|madhiyam|maalai\w*|saayangaalam"
                       r"|आज|कल|परसों|सुबह|दोपहर|शाम|சோமவார\S*|இன்று|இன்னைக்கு|நாளை|நாளைக்கு|காலை|காலையில|மதியம்|மாலை|சாயங்காலம்)(?!\w))+", re.I)
INSULT = re.compile(r"\bidiots?\b|\bstupid|\buseless|\bdumb\b|\bbakwas|\bbewa?kuf|\bbewa?koof|\bgadh[ae]\b|\bmuttaal|बेवकूफ|बकवास|முட்டாள்", re.I)
ASKS_WHICH = re.compile(r"\bwh(?:at|ich)\b|\bkaun ?s|\bkya hai|\bendha\b|\benna\b|कौन|क्या है|எந்த|என்ன", re.I)
# What to say about a confirmed plan, by its state in the TMS
SETTLED = {None: "saved_already", PENDING: "saving", REVIEW: "team_checking"}


class Agent:
    def __init__(self, sessions: sessionmaker, client: TmsClient, writer: TmsWriter,
                 reader: GeminiReader | BackupReader, ops_contact: str = "",
                 clock: Callable[[], datetime] = lambda: datetime.now(IST)):
        self._client = client
        self._ops_contact = ops_contact
        self._clock = clock
        self._sessions = sessions
        self._writer = writer
        self._reader = reader
        self._saver = PlanSaver(client, writer)
        # Messages in one chat are handled one at a time, in order.
        self._locks = [threading.Lock() for _ in range(64)]

    def handle(self, conversation_id: str, text: str) -> list[str]:
        """Returns the replies, once everything they need has been done."""
        with self.lock_for(conversation_id):
            with self._sessions() as db:
                chat = db.get_one(Conversation, conversation_id)
                message = save_from_customer(db, chat, text)
                db.commit()  # show it at once, even if the LLM is slow

                if is_blocked(db, chat):
                    # After a STOP we stay silent. Staff can see what they wrote.
                    flag_for_staff(db, chat, "Wrote again after opting out")
                    db.commit()
                    return []
                stop, language = find_stop(text)
                if stop:
                    chat.language = language or script_of(text) or chat.language
                    message.understood = {"intents": ["opt_out"], "found_by": "our code"}
                    return self.opt_out(db, chat)
                if chat.taken_by:
                    return []  # a person is answering
                return self._understand(db, chat, message)

    def _understand(self, db: Session, chat: Conversation, message: Message) -> list[str]:
        ndr = chat.ndr
        asked = chat.asked or first_question(ndr)
        masked = mask(
            message.text, name=ndr.customer_name, address=ndr.address,
            safe_words=" ".join([ndr.brand, *(str(i.get("name", "")) for i in ndr.items or [])]),
            expecting_address=asked in ADDRESS_QUESTIONS or (
                asked in ("confirm", "ask_change") and bool((chat.draft or {}).get("fixing_address"))),
        )
        message.masked_text, message.parts = masked.text, masked.parts
        earlier = _earlier(db, chat, message)
        before = [u.get("language_written", "neutral") for u in db.scalars(select(Message.understood).where(
            Message.conversation_id == chat.id, Message.sender == "customer", Message.id < message.id)
            .order_by(Message.id)) if u]
        db.commit()  # so the database is not kept waiting while the LLM thinks
        usage: list[tuple[str, int, int]] = []
        simple = read_simple(message.text)
        try:
            form = simple or self._reader.read(
                masked.text, set(masked.parts), asked, ndr.reason_code,
                on_usage=lambda *used: usage.append(used), earlier=earlier)
        except LlmFailed:
            form = None
        for model, tokens_in, tokens_out in usage:
            db.add(LlmCall(conversation_id=chat.id, model=model,
                           input_tokens=tokens_in, output_tokens=tokens_out))
        if form is None:
            flag_for_staff(db, chat, UNREADABLE)
            if asked == "confirm":  # it may have said "no wait", so the next yes must see the plan again
                chat.draft = {**(chat.draft or {}), "unread": True}
            return self._reply(db, chat, [REPLIES[script_of(message.text) or chat.language]["llm_down"]])
        if not simple:
            clear_flags(chat, {UNREADABLE})  # working again

        now = self._clock()
        form = _tidy(form, message.text, asked)
        if asks_who(message.text, ndr.customer_name or "") and "opt_out" not in form.intents:
            form = form.model_copy(update={"intents": ["wrong_person"], "questions": []})
        today = now.astimezone(IST).date()
        choices = two_choices(message.text, today)
        if choices or asked == "ask_which" and (chosen := pick(message.text, (chat.draft or {}).get("choices") or [], today)):
            day = None if choices else DAY_FROM_TODAY.get((date.fromisoformat(chosen["date"]) - today).days)
            form = form.model_copy(update={"day": day, "day_of_month": None, "slot": None if choices else chosen["slot"], "intents": [
                "new_slot", *(i for i in form.intents if i not in ("new_slot", "yes", "no", "unclear", "confused"))]})
        wanted = resolve_day(form, today)
        message.understood = {**form.model_dump(), "date": wanted.isoformat() if wanted else None}
        if choices:
            message.understood["choices"] = choices
        if simple:
            message.understood["found_by"] = "our code"
        chat.language, chat.language_locked, unsupported = next_language(
            chat.language, bool(chat.language_locked), form, masked.text,
            next((written for written in reversed(before) if written != "neutral"), None))
        if in_unsupported_script(message.text) and not chat.language_locked:
            chat.language, unsupported = "en", True
        if "opt_out" in form.intents:
            return self.opt_out(db, chat)
        return self._reply(db, chat, self._choose_reply(
            db, chat, message, form, masked.parts, asked, unsupported, now))

    def _choose_reply(self, db: Session, chat: Conversation, message: Message, form: Form, parts: dict[str, str],
                      asked: str, unsupported: bool, now: datetime) -> list[str]:
        text, text_for = REPLIES[chat.language], ASK[chat.language]
        someone_else = any(is_someone_else(words) for words in db.scalars(select(Message.text).where(
            Message.conversation_id == chat.id, Message.sender == "customer")))
        ndr = _AddressHidden(chat.ndr) if someone_else else chat.ndr
        if "wrong_person" in form.intents or chat.details_locked:
            # We may be talking to a stranger: share nothing more about the order.
            first_time = not chat.details_locked
            chat.details_locked = True
            flag_for_staff(db, chat, "Wrong person")
            return [text["wrong_person"]] if first_time else []
        if "want_human" in form.intents:
            flag_for_staff(db, chat, "Customer asked for a person")
            return [text["person"]]
        if only_says_they_have_a_question(message.text):
            return [text_for["ask_away"]]  # nothing to look up yet, and nothing for staff
        claims = [reason for intent, reason in CLAIMS.items() if intent in form.intents]
        for reason in claims:  # only the team can check these
            flag_for_staff(db, chat, reason)
        if claims and not FIXES & set(form.intents):
            return [text_for["check_team"]]  # asking "which day?" now would sound deaf
        if unsupported and "language_problem" in form.intents:  # we say below which ones we have
            form = form.model_copy(update={"intents": ["confused"]})
        lines = [text_for["check_team"]] if claims else []
        if unsupported and not self._already_sent(db, chat, REPLIES["en"]["languages"]):
            lines.append(REPLIES["en"]["languages"])
        draft = chat.draft
        at_night = bool(form.slot and NIGHT.search(message.text))
        if at_night:
            lines.append(text_for["no_night"])
            form = form.model_copy(update={"slot": None})
            draft = {k: v for k, v in (draft or {}).items() if k != "slot"}
        if _not_an_address(form, parts, message.text, asked):
            form = form.model_copy(update={"address": [], "landmark": None, "intents": [i for i in form.intents if i != "fix_address"] or ["unclear"]})
        if form.address and not form.landmark and (missed := _missed_landmark(form, parts, message.masked_text or "")):
            form = form.model_copy(update={"landmark": missed})
        form, wants_another = _about_the_address(form, message.text, chat.agreed or {},
                                                  (chat.ndr.address or {}).get("line1", ""))
        form = _repeats_another_address(form, parts, message.text, asked, draft or {})
        if (draft or {}).get("prepaid") and not {"pay_cash", "pay_online"} & set(form.intents) and prefers_cash(message.text):
            form = form.model_copy(update={"intents": ["pay_cash", *(i for i in form.intents if i not in ("no", "yes", "unclear"))]})
        if has_no_landmark(message.text) and not form.landmark and (form.address or (draft or {}).get("fixing_address")):
            draft = {**(draft or {}), "landmark": ""}
        use_old = "address_ok" in form.intents and bool(OLD_ADDRESS.search(message.text))
        says_yes = bool(YES_WORD.search(message.text)) and not BUT.search(message.text)
        if SAD_NEWS.search(message.text) and not self._already_sent(db, chat, text_for["sorry_to_hear"]):
            lines.append(text_for["sorry_to_hear"])
        if wants_another:
            lines.append(text_for["can_change"])
        if set(form.intents) <= {"unclear", "fix_address"} and INSULT.search(message.text) and not any(c.isdigit() for c in message.text):
            form = form.model_copy(update={"intents": ["abuse"], "address": [], "landmark": None})
        exact_time = bool(form.slot and CLOCK_TIME.search(message.text) and (
            "?" in message.text or not self._already_sent(db, chat, text_for["exact_time"])))
        if exact_time:
            lines.append(text_for["exact_time"])
        change_open = any(r["reason"] == CHANGE for r in chat.staff_reasons or [])
        wants_change = bool(CHANGE_WORDS.search(message.text)
                            and ("new_slot" in form.intents or TIME_WORDS.search(message.text)))
        if "question" in form.intents or form.questions:
            asked_about = list(dict.fromkeys(form.questions or ["other"]))
            if {"confused", "no_pincode", "are_you_there", "language_problem"} & set(form.intents) and "other" in asked_about:
                asked_about.remove("other")  # answered by the decision below
            if someone_else and {"address_on_file", "summary", "amount", "parcel_number"} & set(asked_about):
                asked_about = [q for q in asked_about if q not in ("address_on_file", "summary", "amount", "parcel_number")]
                lines.append(text_for["private"])
                flag_for_staff(db, chat, PRIVATE)
            if exact_time:  # answered just above
                asked_about = [q for q in asked_about if q not in ("when_delivery", "other")]
            if "pay_online" in form.intents and "other" in asked_about:
                asked_about.remove("other")  # "can I pay online?" is answered by the plan
            if asked in ("ask_address", "ask_saved") and not FIXES & set(form.intents) and saved_address(ndr):
                asked_about = [q for q in asked_about if q != "address_on_file"]  # our next question shows it
            if "summary" in asked_about:  # it holds all of these
                asked_about = [q for q in asked_about if q in ("summary", "other", "other_again", "why_failed", "who_are_you")]
            if wants_change and (chat.agreed or {}).get("date"):
                asked_about = [q for q in asked_about if q not in ("when_delivery", "other")]
            if {"delivery_note", "cannot_do"} & set(form.intents) and "other" in asked_about:
                asked_about.remove("other")
            if "other" in asked_about:
                if any(r["reason"] == QUESTION for r in chat.staff_reasons or []):
                    asked_about[asked_about.index("other")] = "other_again"
                flag_for_staff(db, chat, QUESTION)
                if "frustrated" in form.intents:  # one apology is enough
                    asked_about = [q for q in asked_about if q not in ("other", "other_again")]
            waiting = waiting_line((chat.draft or {}).get("change"), chat.agreed, chat.language,
                                   not chat.tms_state) if change_open else ""
            for q in asked_about:
                if waiting and q == "when_delivery":
                    lines.append(waiting)
                    continue
                lines.append(ASK[chat.language][SETTLED[chat.tms_state]]
                             if q == "when_delivery" and chat.tms_state
                             else answer(q, ndr, chat.language, chat.agreed))
                if waiting and q == "summary":
                    lines.append(waiting)
        if "cannot_do" in form.intents:
            told = any(r["reason"] == CANNOT_DO for r in chat.staff_reasons or [])
            if "abuse" not in form.intents:  # an insult gets its own reply
                lines.append(text["other_again"] if told else text_for["cannot_do"])
            flag_for_staff(db, chat, CANNOT_DO)
        if "delivery_note" in form.intents:
            if not self._already_sent(db, chat, text_for["note_team"]):
                lines.append(text_for["note_team"])
            flag_for_staff(db, chat, NOTE)
        # "2 pm, can you do that?" asks for something; it is not a yes to our plan
        asks_more = exact_time or ("?" in message.text and (
            "question" not in form.intents or bool(FIXES & set(form.intents))))
        decision = Decider(form, parts, asked, draft, ndr, chat.language, now,
                           self.check_pincode, self._ops_contact, chat.agreed,
                           SETTLED[chat.tms_state], asks_more, wants_change, change_open, use_old, says_yes,
                           message.understood.get("choices"),
                           form.intents == ["confused"] and is_in_a_hurry(message.text)).run()
        chat.asked, chat.draft = decision.asked, decision.draft
        message.understood = {**message.understood, "we_replied": _what_we_said(decision, now)}
        if decision.cooperating:
            clear_flags(chat, {ANGRY, NOT_UNDERSTOOD, NO_REPLY})
        if decision.flag:
            flag_for_staff(db, chat, decision.flag)
        if decision.confirmed:
            plan = plan_of(decision.draft)
            # The message id makes the request number the same however often we try
            self._saver.add(chat, f"{chat.id}:{message.id}", plan, bool(decision.draft.get("refused")))
            chat.agreed, chat.agreed_at = {**(chat.agreed or {}), **plan}, utc_now()
            # Remember that they checked the address, in case we need another slot
            chat.draft = {k: v for k, v in decision.draft.items() if k == "address_ok"}
            # Names of the changes only: the timeline must not hold the address
            changes = [name for key, name in (("rto", "return"), ("line1", "address"),
                                              ("prepaid", "pay online"), ("date", "delivery slot"))
                       if key in plan]
            db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="CUSTOMER_CONFIRMED",
                                 detail=", ".join(changes)))
            lines += self._saver.save(db, chat, now)
            if chat.tms_state == PENDING:
                lines.append(ASK[chat.language]["saving"])
        name = next(iter((chat.ndr.customer_name or "").split()), "")
        said_name = introduced_name(message.text)
        if name and said_name and name.casefold() not in said_name and form.intents == ["greeting"] and asked != "agreed":
            lines.append(text_for["for_name"].format(name=name))  # a relative may answer, so we go on
            decision.lines = [line for line in decision.lines if line != text_for["hello"]]
        lines += decision.lines
        return ["\n\n".join(lines)] if lines else []

    def finish_updates(self) -> None:
        """Saves what the TMS could not take earlier, also after a restart, and tells the
        customer once it is done."""
        with self._sessions() as db:
            for chat in db.scalars(select(Conversation).where(
                    Conversation.account == self._client.account, Conversation.opted_out.is_(True),
                    Conversation.needs_staff_since.is_not(None))):
                if self._writer.is_saved(f"{chat.id}:opt_out"):
                    clear_flags(chat, {OPT_OUT_WAITING})
            db.commit()
            waiting = db.scalars(select(Conversation.id).where(
                Conversation.account == self._client.account,
                Conversation.tms_state == PENDING)).all()
        for conversation_id in waiting:
            with self.lock_for(conversation_id), self._sessions() as db:
                chat = db.get_one(Conversation, conversation_id)
                if chat.tms_state != PENDING:
                    continue  # finished while we waited for our turn
                lines = self._saver.save(db, chat, self._clock())
                if lines and not is_blocked(db, chat) and not chat.details_locked:
                    self._reply(db, chat, ["\n\n".join(lines)])

    def now(self) -> datetime:
        return self._clock().astimezone(IST)

    def save_for_staff(self, db: Session, chat: Conversation, job_id: str, plan: dict) -> str | None:
        """A fix chosen by staff: same checks, saved once, and the customer is told.
        Returns the problem, if there is one. The caller holds the chat's lock."""
        before, open_question = dict(chat.agreed or {}), (chat.asked, chat.draft)
        self._saver.add(chat, job_id, plan, refused_before=True)
        chat.agreed = {**before, **plan}
        chat.asked, chat.draft = ("agreed", {}) if {"date", "rto"} & plan.keys() \
            else ("ask_slot", {"wants_slot": True})
        lines = self._saver.save(db, chat, self._clock())
        if chat.tms_state == REVIEW:
            chat.tms_state, chat.agreed = None, before
            chat.asked, chat.draft = open_question
            db.commit()
            return f"Not saved. {chat.staff_flag}."
        if lines and not is_blocked(db, chat) and not chat.details_locked:
            send_to_customer(db, chat, "\n\n".join(lines))
        db.commit()
        if chat.tms_state == PENDING:
            return "The TMS is not answering. We will keep trying and tell the customer once it is saved."
        return None

    def lock_for(self, conversation_id: str) -> threading.Lock:
        return self._locks[hash(conversation_id) % len(self._locks)]

    def _already_sent(self, db: Session, chat: Conversation, text: str) -> bool:
        sent = db.scalars(select(Message.text).where(
            Message.conversation_id == chat.id, Message.sender == "agent"))
        return any(text in message for message in sent)

    def check_pincode(self, pincode: str) -> bool | None:
        try:
            return bool(self._client.check_pincode(pincode).get("serviceable"))
        except TmsError:
            return None

    def opt_out(self, db: Session, chat: Conversation) -> list[str]:
        """No "are you sure?". Blocked on our side first, then the TMS is told."""
        reply = REPLIES[chat.language]["opted_out"]
        send_to_customer(db, chat, reply)
        chat.opted_out = True
        if not chat.is_test:
            record_opt_out(db, chat.account, chat.ndr.phone, chat.awb)
        else:
            db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="CUSTOMER_OPTED_OUT"))
        chat.ndr.status = "opted_out"
        db.commit()
        try:
            self._writer.opt_out(f"{chat.id}:opt_out", chat.awb)
            db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="TMS_OPT_OUT_SAVED"))
        except TmsError as exc:
            # The customer is blocked either way. A pending write is retried in the background.
            log.error("Opt-out not confirmed by the TMS yet: %s", type(exc).__name__)
            flag_for_staff(db, chat, OPT_OUT_WAITING)
        db.commit()
        return [reply]

    def _reply(self, db: Session, chat: Conversation, replies: list[str]) -> list[str]:
        sent = [send_to_customer(db, chat, reply).text for reply in replies]
        db.commit()
        return sent


_ADDRESS_HINT = re.compile(r"add?ress?|adrs|\bpata\b|pin ?code|landmark|\bhouse|\bflat|\bghar\b|shift|moved|street|road|gali|wrong|galat|thappu|vilasam|veedu"
                           r"|पता|पते|घर|गलत|ग़लत|முகவரி|அட்ரஸ்|வீடு|வீட்ட|தவற", re.I)


def _not_an_address(form: Form, parts: dict[str, str], text: str, asked: str) -> bool:
    """The privacy step also hides odd words, and the LLM can't see that they are not an
    address. If we asked for something else, they must look like one: "300 xyz" does not."""
    if not form.address and not form.landmark:
        return False
    if in_unsupported_script(text) and not form.pincode:
        return True
    if asked in ADDRESS_QUESTIONS or form.pincode or form.city or _ADDRESS_HINT.search(text):
        return False
    if form.landmark and form.landmark.startswith("LANDMARK"):
        return False
    hidden = " ".join(parts.get(label, "") for label in form.address)
    has_word = any(word.strip(".,'") in ADDRESS_WORDS or word.strip(".,'") in AREA_WORDS for word in hidden.casefold().split())
    return not (any(c.isdigit() for c in hidden) and (has_word or "," in hidden))


def _repeats_another_address(form: Form, parts: dict[str, str], text: str, asked: str, draft: dict) -> Form:
    """ "Yes, save 10 Hill Road" when our plan says another street: a correction, not a yes."""
    if asked != "confirm" or not draft.get("line1") or "yes" not in form.intents or form.address:
        return form
    words = lambda value: set(re.findall(r"[^\W_]+", value.casefold()))  # noqa: E731
    known = words(" ".join(str(draft.get(k) or "") for k in ("line1", "landmark", "city", "pincode")))
    for label, part in parts.items():
        new = words(part)
        if (label.startswith("ADDRESS") and any(c.isdigit() for c in part) and new & (ADDRESS_WORDS | AREA_WORDS) and new - known):
            pincode = next((p for p in parts if p.startswith("PINCODE")), None)
            return form.model_copy(update={"address": [label], "pincode": form.pincode or pincode, "intents": [
                "fix_address", *(i for i in form.intents if i not in ("yes", "address_ok", "fix_address"))]})
    return form


def _missed_landmark(form: Form, parts: dict[str, str], masked: str) -> str | None:
    """ "84 street, bangalore, shima mall, 560034": the LLM sometimes leaves the mall out. Only when
    the message is nothing but labels, because in a sentence they may be saying it is wrong."""
    if any(c.isalpha() for c in re.sub(r"\[[A-Z]+_\d+\]", "", masked)):
        return None
    for label, words in parts.items():
        found = words.casefold().split()
        if label.startswith("WORDS") and label not in form.address and len(found) >= 2 and found[-1] in LANDMARK_WORDS:
            return label
    return None


def _tidy(form: Form, text: str, asked: str) -> Form:
    """Small corrections the LLM needs now and then."""
    changes: dict = {}
    intents = list(form.intents)
    if form.language_written == "hinglish" and TANGLISH.search(text) and not HINDI.search(text):
        changes["language_written"] = "tamil_roman"
    if "wrong_person" in intents and FOR_SOMEONE.search(text) and not NOT_THEIRS.search(text):
        intents = [i for i in intents if i != "wrong_person"] or ["are_you_there"]  # a helper or relative
    if SCAM.search(text) and not {"return_parcel", "not_ordered", "opt_out"} & set(intents):
        intents = ["question", *(i for i in intents if i not in ("question", "abuse", "unclear", "off_topic", "frustrated"))]
        changes["questions"] = list(dict.fromkeys(["who_are_you", "which_order", *(q for q in form.questions if q != "other")]))
    if {"who_are_you", "why_failed"} <= set(form.questions):  # "why are you here?": the order is part of the reason
        changes["questions"] = ["who_are_you", "which_order", *(q for q in form.questions if q not in ("who_are_you", "which_order", "other"))]
    if asks_why_we_write(text) and not {"abuse", "opt_out"} & set(intents):
        intents = ["question", *(i for i in intents if i not in ("question", "frustrated", "are_you_there", "unclear", "confused"))]
        reasons = ["who_are_you"] if asked == "agreed" else ["who_are_you", "which_order", "why_failed"]
        changes["questions"] = [*reasons, *(q for q in form.questions if q not in (*reasons, "which_order", "why_failed", "other"))]
    elif asks_what_is_the_matter(text) and not {"abuse", "opt_out", "confused"} & set(intents):
        intents = ["question", *(i for i in intents if i not in ("question", "frustrated", "are_you_there", "unclear"))]
        reasons = ["which_order", "when_delivery" if asked == "agreed" else "why_failed"]
        changes["questions"] = [*reasons, *(q for q in form.questions if q not in (*reasons, "why_failed", "other"))]
    if asks_about_returns(text) and not {"abuse", "opt_out"} & set(intents):
        # At "Shall I confirm?" a question about returning must never count as a yes to the return
        intents = ["question", *(i for i in intents if i not in ("question", "unclear", "cannot_do", "yes")
                                 and not (asked == "confirm" and i == "return_parcel"))]
        changes["questions"] = ["returns", *(q for q in form.questions if q != "other")]
    if (is_in_a_hurry(text) and not set(changes.get("questions", form.questions)) - {"other"}
            and set(intents) <= {"frustrated", "unclear", "question", "confused", "are_you_there", "off_topic", "explains", "not_now"}):
        intents, changes["questions"] = ["confused"], []  # the short version, not an apology
    if "want_human" in intents and wants_our_help(text):
        intents = ["are_you_there" if i == "want_human" else i for i in intents]
    if asked == "confirm" and only_says_bye(text):
        intents = ["friendly"]
    if "cannot_do" in intents and "return_parcel" not in intents and wants_other_product(text):
        intents.append("return_parcel")  # they may not want this one, so we ask
    if wants_money(text):
        # Never a yes, a refusal or an address, whatever the LLM made of it
        changes.update(address=[], landmark=None)
        intents = [i for i in intents if i in ("abuse", "want_human", "new_slot", "question", "frustrated")] + ["discount_or_refund"]
    elif only_a_name(text) and not {"opt_out", "want_human"} & set(intents):
        changes.update(address=[], landmark=None, questions=[])
        intents = ["greeting"]  # a relative may be answering, so another name is not a wrong number
    if "cannot_do" in intents and "fix_address" not in intents:
        changes.update(address=[], landmark=None)  # hidden words here are part of the request
    if asked == "confirm" and "yes" in intents and ONLY_WHEN.fullmatch(text):
        intents = ["new_slot" if i == "yes" else i for i in intents]
    if form.day == "day_of_month" and re.fullmatch(r"\W*[1-3]\W*", text) and asked in ("ask_slot", "ask_day"):
        intents, changes["day"], changes["day_of_month"] = ["unclear"], None, None  # "2" may be a day, a time or a choice
    return form.model_copy(update={**changes, "intents": intents})


def _about_the_address(form: Form, text: str, agreed: dict, saved: str = "") -> tuple[Form, bool]:
    """Two requests the LLM mixes up: "use the old address", and "can you deliver to another
    address?", which wants a yes and not the address we have. The second value is that yes."""
    if {"line1", "rto"} & agreed.keys() or form.pincode or {"return_parcel", "not_ordered"} & set(form.intents):
        return form, False
    intents = [i for i in form.intents if i not in ("fix_address", "address_ok")]
    if OLD_ADDRESS.search(text) and not NOT_THERE.search(re.sub(re.escape(saved), "", text, flags=re.I) if saved else text):
        return form.model_copy(update={"address": [], "landmark": None, "city": None, "intents":
                                       ["address_ok", *(i for i in intents if i not in ("no", "unclear", "keep_order"))]}), False
    if "?" in text and ANOTHER.search(text) and not ASKS_WHICH.search(text) and not form.address and not form.landmark:
        left = [q for q in form.questions if q not in ("address_on_file", "other")]
        return form.model_copy(update={"questions": left, "intents": [
            "fix_address", *(i for i in intents if i not in ("yes", "unclear", "question") or i == "question" and left)]}), True
    return form, False


def _earlier(db: Session, chat: Conversation, newest: Message) -> list[dict]:
    """The chat so far, safe for the LLM: the customer's words with private details hidden,
    and for our side only a description, because our replies can hold an address or a name."""
    before = db.scalars(select(Message).where(
        Message.conversation_id == chat.id, Message.sender == "customer", Message.id < newest.id)
        .order_by(Message.id.desc()).limit(EARLIER_MESSAGES)).all()
    lines = []
    for message in reversed(before):
        if message.masked_text is None:
            continue  # written while a person was answering
        lines.append({"customer": _LABEL_NUMBER.sub("", message.masked_text)})
        if said := (message.understood or {}).get("we_replied"):
            lines.append({"we": said})
    return lines


def _what_we_said(decision: Decision, now: datetime) -> str:
    draft = decision.draft
    if decision.confirmed or decision.asked == "confirm":
        plan = [f"delivery on {date.fromisoformat(draft['date']):%A}, {draft['slot']}".lower()] if draft.get("date") else []
        plan += [name for key, name in (("line1", "a new address"), ("prepaid", "online payment"), ("rto", "a return"))
                 if draft.get(key)]
        return ("confirmed: " if decision.confirmed else "asked them to confirm: ") + " and ".join(plan)
    if decision.asked == "ask_which":
        return "asked which one: " + ", ".join(
            f"{n}. {date.fromisoformat(c['date']):%A} {c['slot']}".lower() for n, c in enumerate(draft["choices"], 1))
    if decision.asked == "ask_day":
        return "asked which day: " + ", ".join(f"{day:%A}".lower() for day in open_days(now.astimezone(IST)))
    return f"asked: {QUESTION_MEANING.get(decision.asked, decision.asked)}"
