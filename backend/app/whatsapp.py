"""Practice chats on WhatsApp, through Twilio's test number. The same agent answers.

Twilio calls /api/whatsapp for every message. We only answer people who write first. Off
unless the two Twilio keys are set and the practice pages are on. The phone number stays in
our own database and is never logged or shown to the AI.
"""
import base64
import hashlib
import hmac
import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TooSlow
from urllib.parse import parse_qsl
from xml.sax.saxutils import escape

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import String, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from starlette.concurrency import run_in_threadpool

from .accounts import Accounts
from .config import Settings
from .db import Base
from .models import Conversation, Message

log = logging.getLogger(__name__)
ANSWER_WITHIN = 11  # seconds. Twilio hangs up after 15; a later answer is sent separately
LONGEST = 1500  # WhatsApp through Twilio allows 1600 letters
NEW_PARCEL = {"new", "new parcel", "restart"}
ONLY_TEXT = "I can only read text messages here. Please type your answer."
TRY_AGAIN = "Sorry, our parcel system is not answering. Please write again in a minute."


class WhatsAppChat(Base):
    """Which chat a phone is in, and the last of our messages it was sent."""
    __tablename__ = "whatsapp_chats"

    phone: Mapped[str] = mapped_column(String(40), primary_key=True)
    our_number: Mapped[str] = mapped_column(String(40))
    conversation_id: Mapped[str] = mapped_column(String(36), index=True)
    last_sent: Mapped[int] = mapped_column(default=0)


def signature(token: str, url: str, fields: list[tuple[str, str]]) -> str:
    """Twilio's proof that a request is theirs: the address and all fields, signed with our token."""
    text = url + "".join(name + value for name, value in sorted(set(fields)))
    return base64.b64encode(hmac.new(token.encode(), text.encode(), hashlib.sha1).digest()).decode()


class WhatsApp:
    def __init__(self, sessions: sessionmaker, accounts: Accounts, settings: Settings,
                 start_chat: Callable[[], str], transport: httpx.BaseTransport | None = None):
        self._sessions, self._accounts, self._settings, self._start_chat = sessions, accounts, settings, start_chat
        self._http = httpx.Client(base_url="https://api.twilio.com", timeout=10, transport=transport,
                                  auth=(settings.twilio_account_sid, settings.twilio_auth_token))
        self._pool = ThreadPoolExecutor(8, thread_name_prefix="whatsapp")
        self._lock = threading.Lock()
        self._busy: dict[str, int] = {}  # phones being answered right now
        self._phone_locks: dict[str, threading.Lock] = {}
        self._seen: OrderedDict[str, None] = OrderedDict()  # message ids, in case Twilio repeats one

    def api(self) -> APIRouter:
        api = APIRouter()

        @api.post("/api/whatsapp", include_in_schema=False)
        async def incoming(request: Request):
            fields = parse_qsl((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
            host = request.headers.get("host", "")
            scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
            query = f"?{request.url.query}" if request.url.query else ""
            wanted = signature(self._settings.twilio_auth_token, f"{scheme}://{host}{request.url.path}{query}", fields)
            if not hmac.compare_digest(wanted.encode(), request.headers.get("x-twilio-signature", "").encode()):
                log.warning("WhatsApp: a request without Twilio's signature was refused")
                raise HTTPException(403, "Not signed by Twilio")
            answers = await run_in_threadpool(self.receive, dict(fields))
            inside = "".join(f"<Message>{escape(text)}</Message>" for text in answers)
            return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{inside}</Response>',
                            media_type="application/xml")

        return api

    def receive(self, fields: dict[str, str]) -> list[str]:
        phone, ours, message_id = fields.get("From", ""), fields.get("To", ""), fields.get("MessageSid", "")
        if not phone.startswith("whatsapp:") or not ours:
            return []
        with self._lock:
            if message_id in self._seen:
                return []
            self._seen[message_id] = None
            if len(self._seen) > 2000:
                self._seen.popitem(last=False)
            self._busy[phone] = self._busy.get(phone, 0) + 1
            one_at_a_time = self._phone_locks.setdefault(phone, threading.Lock())
        text = fields.get("Body", "").strip()[:2000]
        work = self._pool.submit(self._answer, phone, ours, text, one_at_a_time)
        try:
            extra = work.result(timeout=ANSWER_WITHIN)
        except TooSlow:
            return []  # send_waiting delivers it once it is ready
        except Exception as exc:
            log.error("WhatsApp: answering failed: %s", type(exc).__name__)
            extra = [TRY_AGAIN]
        else:
            extra = extra or self._unsent(phone)
        finally:
            with self._lock:
                self._busy[phone] -= 1
                if not self._busy[phone]:
                    del self._busy[phone]
        return extra

    def _answer(self, phone: str, ours: str, text: str, one_at_a_time: threading.Lock) -> list[str]:
        """Lets the agent answer. Returns only what is not part of the saved chat."""
        with one_at_a_time:
            with self._sessions() as db:
                chat = db.get(WhatsAppChat, phone)
                known = chat and db.get(Conversation, chat.conversation_id)
            if not known or text.casefold().strip(" .!") in NEW_PARCEL:
                chat_id = self._start_chat()
                with self._sessions() as db:
                    db.merge(WhatsAppChat(phone=phone, our_number=ours, conversation_id=chat_id, last_sent=0))
                    db.commit()
                return []
            if not text:
                return [] if known.opted_out or known.taken_by else [ONLY_TEXT]
            self._accounts.main.agent.handle(known.id, text)
            return []

    def _unsent(self, phone: str) -> list[str]:
        """Our messages this phone has not had. They count as sent from here, so never twice."""
        with self._lock, self._sessions() as db:
            chat = db.get(WhatsAppChat, phone)
            if not chat:
                return []
            new = db.scalars(select(Message).where(
                Message.conversation_id == chat.conversation_id, Message.sender != "customer",
                Message.id > chat.last_sent).order_by(Message.id)).all()
            if new:
                chat.last_sent = new[-1].id
                db.commit()
            whole = "\n\n".join(message.text for message in new)
            return [whole[i:i + LONGEST] for i in range(0, len(whole), LONGEST)]

    def send_waiting(self) -> None:
        """Slow answers, reminders and what staff write. Only for the chats on WhatsApp."""
        with self._sessions() as db:
            phones = db.execute(select(WhatsAppChat.phone, WhatsAppChat.our_number).where(
                select(Message.id).where(Message.conversation_id == WhatsAppChat.conversation_id,
                                         Message.sender != "customer",
                                         Message.id > WhatsAppChat.last_sent).exists())).all()
        for phone, ours in phones:
            with self._lock:
                if phone in self._busy:
                    continue
            for text in self._unsent(phone):
                answer = self._http.post(
                    f"/2010-04-01/Accounts/{self._settings.twilio_account_sid}/Messages.json",
                    data={"From": ours, "To": phone, "Body": text})
                if answer.status_code >= 300:
                    log.error("WhatsApp: Twilio refused a message (%s)", answer.status_code)

    def run(self, stop: threading.Event, every_seconds: float = 3) -> None:
        while not stop.wait(every_seconds):
            try:
                self.send_waiting()
            except Exception as exc:
                log.error("WhatsApp: sending failed: %s", type(exc).__name__)
