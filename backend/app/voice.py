"""A voice call on the website, for a customer who doesn't answer our messages.

Their page rings. If they answer: speech -> text -> the same agent as in the chat -> our
prepared reply -> speech. So all rules stay the same, and every word is also in the chat.

The speech service hears whatever the customer says; sound can't be masked like text. So the
call only agrees simple things, sends people to the chat for an address, and never speaks a
phone number or address. It first asks for the customer by first name, and says nothing about
the order until they confirm. Off unless VOICE_CALLS=true.
"""
import logging
import re
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import httpx
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from .accounts import Accounts
from .config import Settings
from .agent import FOR_SOMEONE, YES_WORD
from .contact_rules import IST
from .decide import ADDRESS_QUESTIONS
from .follow_up import open_question
from .messaging import flag_for_staff, is_blocked, save_from_customer, send_to_customer
from .models import Conversation, TimelineEvent, as_utc, utc_now
from .understand.stop import find_stop

log = logging.getLogger(__name__)
RINGS_FOR = timedelta(seconds=45)
MAX_TURNS, MAX_AUDIO, CALLS_PER_CHAT, MAX_AT_ONCE = 12, 2_000_000, 5, 10
FORGET_AFTER = 900  # seconds
SPOKEN_AS = {"hinglish": "hi", "tanglish": "ta"}  # voices need the real script
VOICES = {"en": ("en-IN", "sunny_enhi_customer"), "hi": ("hi-IN", "aditya_hi_conversational"),
          "ta": ("ta-IN", "arun_ta_customer")}
LINES = {
    "en": {
        "hello": "Hello, this is Dellivery's automated assistant.",
        "who": "Am I speaking with {name}?",
        "who_again": "Sorry, I didn't get that. Am I speaking with {name}? Please say yes or no.",
        "other": "Sorry for the trouble. Please ask {name} to check the chat. Goodbye!",
        "about": "I'm calling about your {brand} order. We couldn't deliver it.",
        "in_chat": "Please type the address in the chat, so we get it exactly right. I'll wait for you there. Goodbye!",
        "private": "I've written the details in your chat. Please check them and answer there. Goodbye!",
        "not_heard": "Sorry, I didn't hear you. Could you say that again?",
        "give_up": "I still can't hear you. Please answer in the chat. Goodbye!",
        "bye": "Thank you. Goodbye!", "link": "the link is in your chat", "parcel": "your parcel",
    },
    "hi": {
        "hello": "नमस्ते, मैं Dellivery का ऑटोमेटेड असिस्टेंट बोल रहा हूँ।",
        "who": "क्या मेरी बात {name} जी से हो रही है?",
        "who_again": "माफ़ कीजिए, मैं समझ नहीं पाया। क्या मेरी बात {name} जी से हो रही है? कृपया हाँ या नहीं बोलें।",
        "other": "तकलीफ़ के लिए माफ़ कीजिए। कृपया {name} जी से कहें कि वे चैट देख लें। नमस्ते!",
        "about": "मैं आपके {brand} ऑर्डर के बारे में कॉल कर रहा हूँ। हम उसे डिलीवर नहीं कर पाए।",
        "in_chat": "कृपया पता चैट में लिख दें, ताकि कोई गलती न हो। मैं वहीं मिलूँगा। नमस्ते!",
        "private": "मैंने जानकारी आपकी चैट में लिख दी है। कृपया वहाँ देखकर जवाब दें। नमस्ते!",
        "not_heard": "माफ़ कीजिए, मुझे सुनाई नहीं दिया। क्या आप फिर से बोलेंगे?",
        "give_up": "मुझे अभी भी आवाज़ नहीं आ रही। कृपया चैट में जवाब दें। नमस्ते!",
        "bye": "धन्यवाद। नमस्ते!", "link": "लिंक आपकी चैट में है", "parcel": "पार्सल",
    },
    "ta": {
        "hello": "வணக்கம், நான் Dellivery-யின் தானியங்கி உதவியாளர்.",
        "who": "நான் {name} கிட்ட பேசுறேனா?",
        "who_again": "மன்னிக்கவும், புரியவில்லை. நான் {name} கிட்ட பேசுறேனா? ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.",
        "other": "தொந்தரவுக்கு மன்னிக்கவும். சாட்டைப் பார்க்கும்படி {name} கிட்ட சொல்லுங்கள். நன்றி!",
        "about": "உங்கள் {brand} ஆர்டர் பற்றி அழைக்கிறேன். அதை டெலிவரி செய்ய முடியவில்லை.",
        "in_chat": "தவறு வராமல் இருக்க, முகவரியை சாட்டில் எழுதுங்கள். நான் அங்கே இருப்பேன். நன்றி!",
        "private": "விவரங்களை உங்கள் சாட்டில் எழுதியுள்ளேன். அங்கே பார்த்து பதில் சொல்லுங்கள். நன்றி!",
        "not_heard": "மன்னிக்கவும், கேட்கவில்லை. மீண்டும் சொல்ல முடியுமா?",
        "give_up": "இன்னும் எனக்கு கேட்கவில்லை. தயவுசெய்து சாட்டில் பதில் சொல்லுங்கள். நன்றி!",
        "bye": "நன்றி. வணக்கம்!", "link": "லிங்க் உங்கள் சாட்டில் உள்ளது", "parcel": "பார்சல்",
    },
}


# Answers to "Am I speaking with Ananya?"
IS_THEM = re.compile(r"\b(?:speaking|that'?s me|it'?s me|correct|right|sure|bol rah[ai])\b|बोल रह[ाी]|सही|பேசுற|பேசறேன்|நான் ?தான்", re.I)
NOT_THEM = re.compile(r"\b(?:no|nope|not|wrong|isn'?t|nahi|nahin|galat|illai?|thappu)\b|नहीं|नही|गलत|ग़लत|रॉन्ग|இல்ல|தப்பு|தவற", re.I)
LEAVE_ME = re.compile(r"\bstop\b|\b(?:don'?t|do not|never) (?:call|message|contact)|\bband\b|मत |बंद|நிறுத்த|வேண்டா|கூப்பிடாத", re.I)


class SpeechFailed(Exception):
    pass


class Speech:
    """Sarvam's speech service. Nothing that was said is logged."""

    def __init__(self, key: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url="https://api.sarvam.ai", timeout=20, transport=transport,
                                  headers={"api-subscription-key": key})

    def _ask(self, path: str, **request) -> dict:
        for last in (False, True):
            try:
                answer = self._http.post(path, **request)
            except httpx.HTTPError as exc:
                problem = type(exc).__name__
            else:
                if answer.status_code == 200:
                    return answer.json()
                problem = str(answer.status_code)
                if answer.status_code < 500:
                    break
            if not last:
                time.sleep(.4)
        log.error("Speech service failed on %s: %s", path, problem)
        raise SpeechFailed(problem)

    def hear(self, audio: bytes, kind: str) -> str:
        name = "speech." + ("mp4" if "mp4" in kind else "ogg" if "ogg" in kind else "wav" if "wav" in kind else "webm")
        return (self._ask("/speech-to-text", files={"file": (name, audio, kind.split(";")[0])},
                          data={"model": "saaras:v4", "mode": "transcribe", "language_code": "unknown"})
                .get("transcript") or "").strip()

    def say(self, text: str, language: str) -> str:
        code, speaker = VOICES[language]
        return "".join(self._ask("/text-to-speech", json={
            "text": text[:2400], "language_code": code, "speaker": speaker, "model": "bulbul:v4-flash",
            "output_audio_codec": "mp3"})["audios"])


@dataclass
class Call:
    chat_id: str
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    turns: int = 0
    silences: int = 0
    asked_who: int = 0  # how often we asked for the customer by name. 0: that is settled
    ended: bool = False
    touched: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)


def ring(db: Session, chat: Conversation) -> None:
    """Makes the customer's page ring. The caller commits."""
    chat.called_at, chat.call_state = utc_now(), "ringing"
    db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="CALL_OFFERED"))


def is_ringing(chat: Conversation) -> bool:
    return chat.call_state == "ringing" and utc_now() - as_utc(chat.called_at) < RINGS_FOR


def can_call(db: Session, chat: Conversation) -> bool:
    return not (is_blocked(db, chat) or chat.taken_by or chat.details_locked or chat.asked == "agreed"
                or (chat.draft or {}).get("closed"))


def speakable(text: str, language: str) -> str:
    """Our written reply, without what nobody wants to hear: parcel numbers, links and slashes."""
    lines = LINES[language]
    text = re.sub(r"(?:\b(?:your )?parcel|पार्सल|பார்சல்)\s+DLV\w+", lines["parcel"], text, flags=re.I)
    text = re.sub(r"\bDLV\w+", "", text)
    text = re.sub(r"https?://\S+", lines["link"], text)
    text = re.sub(r"\s+", " ", text.replace(" / ", ", ")).strip()
    return re.sub(r"(^|[.!?] )([a-z])", lambda m: m[1] + m[2].upper(), text)


def is_customer(answer: str, name: str) -> bool | None:
    """Their answer to "Am I speaking with ...?". None: not clear. A relative counts as no,
    because we share nothing about the order with anyone else on the phone."""
    if NOT_THEM.search(answer) or FOR_SOMEONE.search(answer):
        return False
    if YES_WORD.search(answer) or IS_THEM.search(answer) or name.casefold() in answer.casefold():
        return True
    return None


def has_private(text: str, chat: Conversation) -> bool:
    """Names, phones and addresses must not reach the speech service from our side."""
    ndr, found = chat.ndr, []
    found += (ndr.customer_name or "").split()
    found += [ndr.phone or ""]
    for place in (ndr.address, chat.draft, chat.agreed):
        found += [str((place or {}).get(k) or "") for k in ("line1", "line2", "landmark", "pincode")]
    low = text.casefold()
    return any(len(value) >= 3 and value.casefold() in low for value in found)


def _first_name(chat: Conversation) -> str:
    return next(iter((chat.ndr.customer_name or "").split()), "")


class VoiceCalls:
    def __init__(self, sessions: sessionmaker, accounts: Accounts, settings: Settings,
                 transport: httpx.BaseTransport | None = None):
        self._sessions, self._accounts, self._settings = sessions, accounts, settings
        self._speech = Speech(settings.sarvam_api_key, transport)
        self._calls: dict[str, Call] = {}
        self._per_chat: Counter[str] = Counter()
        self._today, self._made_today = None, 0
        self._lock = threading.Lock()

    def _chat(self, db: Session, chat_id: str) -> Conversation:
        if chat := db.get(Conversation, chat_id):
            return chat
        raise HTTPException(404, "Chat not found")

    def _new_call(self, chat_id: str) -> Call:
        """Limits, because the pages are public and every call costs money."""
        with self._lock:
            now, today = time.monotonic(), datetime.now(IST).date()
            self._calls = {k: c for k, c in self._calls.items() if not c.ended and now - c.touched < FORGET_AFTER}
            if today != self._today:
                self._today, self._made_today = today, 0
                self._per_chat.clear()
            if self._made_today >= self._settings.voice_calls_per_day or len(self._calls) >= MAX_AT_ONCE:
                raise HTTPException(429, "Too many calls right now. Please answer in the chat.")
            if self._per_chat[chat_id] >= CALLS_PER_CHAT:
                raise HTTPException(429, "This chat has had enough calls. Please answer in the chat.")
            self._made_today += 1
            self._per_chat[chat_id] += 1
            call = Call(chat_id)
            self._calls[call.id] = call
            return call

    def _answer(self, call: Call, text: str, language: str, heard: str = "") -> dict:
        """If the voice fails, the page still shows the words."""
        try:
            audio = self._speech.say(text, language)
        except SpeechFailed:
            audio = None
        return {"call": call.id, "heard": heard, "text": text, "audio": audio, "ended": call.ended}

    def _end(self, db: Session, chat: Conversation, call: Call) -> None:
        if not call.ended:
            call.ended, chat.call_state = True, "ended"
            db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="CALL_ENDED"))

    # ---- what the page asks for ----

    def start_ringing(self, chat_id: str) -> dict:
        with self._sessions() as db:
            chat = self._chat(db, chat_id)
            if not can_call(db, chat):
                raise HTTPException(409, "There is nothing left to call about.")
            ring(db, chat)
            db.commit()
        return {"ok": True}

    def decline(self, chat_id: str) -> dict:
        with self._sessions() as db:
            chat = self._chat(db, chat_id)
            if chat.call_state == "ringing":
                chat.call_state = "declined"
                db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="CALL_DECLINED"))
                db.commit()
        return {"ok": True}

    def answer(self, chat_id: str) -> dict:
        with self._sessions() as db:
            account = self._accounts.get(self._chat(db, chat_id).account)
        if not account:
            raise HTTPException(409, "This test chat has ended. Please start it again.")
        with account.agent.lock_for(chat_id), self._sessions() as db:
            chat = self._chat(db, chat_id)
            if not is_ringing(chat):
                raise HTTPException(409, "This call has ended. Please answer in the chat.")
            if not can_call(db, chat):
                raise HTTPException(409, "There is nothing left to call about.")
            call = self._new_call(chat_id)
            chat.call_state = "answered"
            db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="CALL_ANSWERED"))
            chat.language = SPOKEN_AS.get(chat.language, chat.language)
            language, lines, name = chat.language, LINES[chat.language], _first_name(chat)
            if name:
                call.asked_who = 1
                spoken = f"{lines['hello']} {lines['who'].format(name=name)}"
                send_to_customer(db, chat, spoken)
            else:
                spoken = f"{lines['hello']} {self._about(db, chat, call, lines['hello'])}"
            db.commit()
        return self._answer(call, spoken, language)

    def _about(self, db: Session, chat: Conversation, call: Call, before: str = "") -> str:
        """Why we call, and our open question. Writes it in the chat and returns what to say."""
        language, lines = chat.language, LINES[chat.language]
        decision = open_question(chat, datetime.now(IST))
        chat.asked, chat.draft = decision.asked, decision.draft
        about, question = lines["about"].format(brand=chat.ndr.brand), "\n\n".join(decision.lines)
        send_to_customer(db, chat, f"{before} {about}\n\n{question}".strip())
        spoken = speakable(question, language)
        if decision.asked in ADDRESS_QUESTIONS or has_private(spoken, chat):
            spoken = lines["in_chat" if decision.asked in ADDRESS_QUESTIONS else "private"]
            self._end(db, chat, call)
        return f"{about} {spoken}"

    def _who(self, account, call: Call, heard: str) -> dict:
        with account.agent.lock_for(call.chat_id), self._sessions() as db:
            chat = self._chat(db, call.chat_id)
            chat.language = SPOKEN_AS.get(chat.language, chat.language)
            language, lines, name = chat.language, LINES[chat.language], _first_name(chat)
            save_from_customer(db, chat, heard)
            them = is_customer(heard, name)
            if them:
                call.asked_who = 0
                spoken = self._about(db, chat, call)
            elif them is None and call.asked_who < 2:
                call.asked_who += 1
                spoken = lines["who_again"].format(name=name)
                send_to_customer(db, chat, spoken)
            else:
                spoken = lines["other"].format(name=name)
                send_to_customer(db, chat, spoken)
                flag_for_staff(db, chat, "Someone else answered our call")
                self._end(db, chat, call)
            db.commit()
        return self._answer(call, spoken, language, heard)

    def say(self, chat_id: str, call_id: str, audio: bytes, kind: str) -> dict:
        call = self._calls.get(call_id)
        if not call or call.chat_id != chat_id or call.ended:
            raise HTTPException(409, "This call has ended. Please answer in the chat.")
        with call.lock:
            call.turns, call.touched = call.turns + 1, time.monotonic()
            heard = ""
            if audio:
                try:
                    heard = self._speech.hear(audio, kind)[:1000]
                except SpeechFailed:
                    pass  # the same as not hearing them: ask again, then move to the chat
            if not re.search(r"\w", heard):
                return self._not_heard(call)
            call.silences = 0
            with self._sessions() as db:
                account = self._accounts.get(self._chat(db, chat_id).account)
            if not account:
                raise HTTPException(409, "This test chat has ended. Please start it again.")
            if call.asked_who and not find_stop(heard)[0] and not LEAVE_ME.search(heard):
                return self._who(account, call, heard)
            call.asked_who = 0  # an opt-out counts, whoever says it
            replies = account.agent.handle(chat_id, heard)
            with self._sessions() as db:
                chat = self._chat(db, chat_id)
                language = SPOKEN_AS.get(chat.language, chat.language)
                lines = LINES[language]
                spoken = speakable("\n".join(replies), language)
                person = any("asked for a person" in r["reason"] for r in chat.staff_reasons or [])
                if chat.opted_out or chat.details_locked:
                    self._end(db, chat, call)
                elif chat.asked in ADDRESS_QUESTIONS:
                    spoken = lines["in_chat"]
                    self._end(db, chat, call)
                elif has_private(spoken, chat):
                    spoken = lines["private"]
                    self._end(db, chat, call)
                elif (chat.asked == "agreed" or chat.taken_by or person or not replies
                      or (chat.draft or {}).get("closed") or call.turns >= MAX_TURNS):
                    spoken = f"{spoken} {lines['bye']}".strip()
                    self._end(db, chat, call)
                db.commit()
            return self._answer(call, spoken or lines["bye"], language, heard)

    def _not_heard(self, call: Call) -> dict:
        call.silences += 1
        with self._sessions() as db:
            chat = self._chat(db, call.chat_id)
            language = SPOKEN_AS.get(chat.language, chat.language)
            if call.silences >= 2 or call.turns >= MAX_TURNS:
                self._end(db, chat, call)
            db.commit()
        return self._answer(call, LINES[language]["give_up" if call.ended else "not_heard"], language)

    def hang_up(self, chat_id: str, call_id: str) -> dict:
        call = self._calls.get(call_id)
        if call and call.chat_id == chat_id:
            with self._sessions() as db:
                self._end(db, self._chat(db, chat_id), call)
                db.commit()
        return {"ok": True}

    def api(self) -> APIRouter:
        api = APIRouter(prefix="/api/voice/{chat_id}")
        if self._settings.demo_page:  # with real customers only our follow-up may ring
            api.post("/ring")(self.start_ringing)
        api.post("/decline")(self.decline)
        api.post("/answer")(self.answer)
        api.post("/hang-up")(lambda chat_id, call: self.hang_up(chat_id, call))

        @api.post("/say")
        async def say(chat_id: str, call: str, request: Request):
            audio = b""
            async for piece in request.stream():
                audio += piece
                if len(audio) > MAX_AUDIO:
                    raise HTTPException(413, "That was too long. Please say it in fewer words.")
            return await run_in_threadpool(self.say, chat_id, call, audio, request.headers.get("content-type", "audio/webm"))

        return api
