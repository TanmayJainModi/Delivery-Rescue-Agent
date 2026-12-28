"""When a customer goes quiet: one reminder about our last open question, then a person.

A failed delivery gets one reminder ever. Customers who are finished, angry, blocked, the
wrong person, or already waiting for staff get none."""
import logging
import threading
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from .ask import ASK
from .contact_rules import IST, record_opt_out, within_hours
from .decide import Decider, Decision
from .first_messages import order_name
from .messaging import NO_REPLY, UNKNOWN_REASON, flag_for_staff, is_blocked, send_to_customer
from .models import Conversation, Message, Ndr, TimelineEvent, as_utc
from .replies import first_question
from .tms import Priority, TmsClient, TmsError, TmsRejected
from .understand.llm import Form

log = logging.getLogger(__name__)
NOTHING_NEW = Form(intents=["unclear"], day=None, day_of_month=None, slot=None, address=[], landmark=None,
                   pincode=None, questions=[], language_written="neutral", language_requested=None)


def open_question(chat: Conversation, now: datetime) -> Decision:
    """What we still need from them, asked again."""
    return Decider(NOTHING_NEW, {}, chat.asked or first_question(chat.ndr), chat.draft, chat.ndr,
                   chat.language, now, lambda _: None, agreed=chat.agreed).remind()


def build_reminder(chat: Conversation, now: datetime) -> tuple[str, str, dict]:
    """(text, question now open, draft). Repeats only what is still missing, and offers
    new days if the slot they never confirmed has passed."""
    text, ndr = ASK[chat.language], chat.ndr
    decision = open_question(chat, now)
    name = next(iter((ndr.customer_name or "").split()), "")
    lines = [text["remind"].format(name=name, order=order_name(ndr)) if name
             else text["remind_no_name"].format(order=order_name(ndr))]
    if (chat.agreed or {}).get("line1"):
        lines.append(text["remind_address"])
    if (chat.agreed or {}).get("prepaid"):
        lines.append(text["remind_prepaid"])
    return "\n\n".join([*lines, *decision.lines]), decision.asked, decision.draft


class FollowUp:
    def __init__(self, sessions: sessionmaker, client: TmsClient,
                 lock_for: Callable[[str], AbstractContextManager], *,
                 remind_after: timedelta, hand_over_after: timedelta, start_hour: int, end_hour: int,
                 only_test_chats: bool = False, ring: Callable[[Session, Conversation], None] | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(IST)):
        """lock_for: the agent's lock for one chat, so a reminder can't cross a reply.
        ring: starts a voice call on their page, if calls are switched on."""
        self._ring = ring
        self._sessions, self._client, self._lock_for, self._clock = sessions, client, lock_for, clock
        self._remind_after, self._hand_over_after = remind_after, hand_over_after
        self._hours = (start_hour, end_hour)
        self._only_test_chats = only_test_chats

    def check(self, limit: int = 10) -> int:
        """Handles the next few quiet chats, longest wait first. Returns how many."""
        now = self._clock().astimezone(timezone.utc)
        with self._sessions() as db:
            due = [(chat.id, last.id, chat.awb, chat.reminded_at is None)
                   for chat, last in self._quiet_chats(db, now)][:limit]
        for chat_id, last_id, awb, needs_reminder in due:
            shipment = None
            if needs_reminder:
                # Before taking the lock, so a slow TMS can't hold up a customer's message
                try:
                    shipment = self._client.get_shipment(awb, Priority.BACKGROUND)
                except TmsRejected as exc:
                    log.error("Parcel for a reminder not found: %s", exc.code)
                    continue
            with self._lock_for(chat_id), self._sessions() as db:
                chat = db.get_one(Conversation, chat_id)
                newest = db.scalar(select(func.max(Message.id)).where(Message.conversation_id == chat_id))
                if chat.taken_by or newest != last_id or (chat.reminded_at is None) != needs_reminder:
                    continue  # they wrote in the meantime
                if needs_reminder:
                    self._remind(db, chat, shipment, now)
                else:
                    # The team gets it now, as agreed. The one call may still solve it for them
                    flag_for_staff(db, chat, NO_REPLY)
                    if self._ring and not chat.called_at and (chat.is_test or within_hours(now, *self._hours)):
                        self._ring(db, chat)
                db.commit()
        return len(due)

    def _quiet_chats(self, db: Session, now: datetime) -> list[tuple[Conversation, Message]]:
        newest = select(func.max(Message.id)).group_by(Message.conversation_id)
        query = (
            select(Conversation, Message)
            .join(Message, Message.conversation_id == Conversation.id)
            .join(Ndr, Ndr.id == Conversation.ndr_pk)
            .where(Conversation.account == self._client.account, Message.id.in_(newest),
                   # If the customer wrote last, or staff did, it is not our turn to remind
                   Message.sender == "agent",
                   Message.created_at <= now - min(self._remind_after, self._hand_over_after),
                   Conversation.opted_out.is_(False), Conversation.details_locked.is_not(True),
                   Conversation.taken_by.is_(None),
                   or_(Conversation.handled_at.is_(None), Conversation.handled_at < Message.created_at),
                   Conversation.no_reminders.is_not(True), Conversation.tms_state.is_(None),
                   or_(Conversation.asked.is_(None), Conversation.asked != "agreed"),
                   Ndr.status == "contacted")
            .order_by(Message.created_at))
        if self._only_test_chats:
            query = query.where(Conversation.is_test.is_(True))
        return [(chat, last) for chat, last in db.execute(query) if self._is_due(chat, last, now)]

    def _is_due(self, chat: Conversation, last: Message, now: datetime) -> bool:
        if {r["reason"] for r in chat.staff_reasons or []} - {UNKNOWN_REASON}:
            return False  # already with staff: we owe them an answer, not the other way round
        if (chat.draft or {}).get("closed"):
            return False  # we told an angry customer we wouldn't trouble them
        waited = now - as_utc(last.created_at)
        if chat.reminded_at is not None:
            return waited >= self._hand_over_after
        # Practice chats may be reminded at any hour
        return waited >= self._remind_after and (chat.is_test or within_hours(now, *self._hours))

    def _remind(self, db: Session, chat: Conversation, shipment: dict, now: datetime) -> None:
        if shipment.get("opted_out") or is_blocked(db, chat):
            if not chat.is_test:
                record_opt_out(db, chat.account, chat.ndr.phone, chat.awb)
            chat.opted_out, chat.ndr.status = True, "opted_out"
            return
        if shipment.get("status") != "NDR":
            chat.ndr.status = "closed"  # fixed elsewhere
            return
        text, chat.asked, chat.draft = build_reminder(chat, now)
        send_to_customer(db, chat, text)
        chat.reminded_at = now
        db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="REMINDER_SENT", detail=chat.asked))

    def run(self, stop: threading.Event, every_seconds: float = 15) -> None:
        while not stop.is_set():
            try:
                self.check()
            except TmsError as exc:
                log.warning("Reminders paused, TMS problem: %s", type(exc).__name__)
            except Exception as exc:
                log.error("Following up failed: %s", type(exc).__name__)
            stop.wait(every_seconds)
