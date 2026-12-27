"""Starts the chat for a failed delivery."""
import logging
import threading

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .contact_rules import has_opted_out, new_but_blocked, ready_for_first_message, record_opt_out
from .first_messages import KNOWN_REASONS, build_first_message, choose_language
from .messaging import BLOCKED, UNKNOWN_REASON, flag_for_staff, send_to_customer
from .models import Conversation, Ndr, TimelineEvent, utc_now
from .tms import Priority, TmsClient, TmsError

log = logging.getLogger(__name__)


class FirstContact:
    def __init__(self, client: TmsClient, sessions: sessionmaker):
        self._client = client
        self._sessions = sessions

    def start(self, ndr_pk: int, *, is_test: bool = False,
              priority: Priority = Priority.BACKGROUND, no_reminders: bool = False) -> str | None:
        """Send the first message. Returns the chat id, or None if we shouldn't write.
        Calling it again returns the same chat and sends nothing."""
        find = select(Conversation.id).where(Conversation.ndr_pk == ndr_pk)
        with self._sessions() as db:
            if existing := db.scalar(find):
                return existing
            awb = db.get_one(Ndr, ndr_pk).awb

        # Our copy may be old: the parcel could have been fixed or opted out elsewhere.
        shipment = self._client.get_shipment(awb, priority)

        with self._sessions() as db:
            ndr = db.get_one(Ndr, ndr_pk)
            if shipment.get("opted_out"):
                if not is_test:
                    record_opt_out(db, ndr.account, ndr.phone, ndr.awb)
                return self._leave_to_staff(db, ndr, is_test, no_reminders)
            if shipment.get("status") != "NDR":
                ndr.status = "closed"
                db.commit()
                return None
            if not is_test and has_opted_out(db, ndr.account, ndr.phone):
                return self._leave_to_staff(db, ndr, is_test)

            conversation = Conversation(
                ndr=ndr, account=ndr.account, awb=ndr.awb,
                language=choose_language(ndr), is_test=is_test, no_reminders=no_reminders,
            )
            try:
                db.add(conversation)
                db.flush()
            except IntegrityError:  # another request started this chat just now
                db.rollback()
                return db.scalar(find)
            if ndr.reason_code not in KNOWN_REASONS:
                flag_for_staff(db, conversation, UNKNOWN_REASON)
            send_to_customer(db, conversation, build_first_message(ndr, conversation.language))
            db.add(TimelineEvent(account=ndr.account, awb=ndr.awb, event="FIRST_MESSAGE_SENT",
                                 detail=conversation.language))
            ndr.status = "contacted"
            db.commit()
            return conversation.id

    @staticmethod
    def _leave_to_staff(db: Session, ndr: Ndr, is_test: bool, no_reminders: bool = False) -> None:
        """They said STOP, so we send nothing. The empty chat puts the parcel on the staff
        list, and its block stops everyone, staff too, from messaging."""
        ndr.status = "opted_out"
        chat = Conversation(ndr=ndr, account=ndr.account, awb=ndr.awb, language=choose_language(ndr),
                            is_test=is_test, no_reminders=no_reminders, opted_out=True)
        try:
            db.add(chat)
            flag_for_staff(db, chat, BLOCKED)
            db.commit()
        except IntegrityError:  # another request did this just now
            db.rollback()

    def list_blocked(self) -> None:
        """New failed deliveries of customers who said STOP go straight to staff."""
        with self._sessions() as db:
            for ndr in new_but_blocked(db, self._client.account):
                self._leave_to_staff(db, ndr, False)

    def send_due(self, start_hour: int, end_hour: int, limit: int = 10) -> int:
        """Start the next few chats, if the hour allows. Returns how many were sent."""
        with self._sessions() as db:
            due = [n.id for n in ready_for_first_message(
                db, self._client.account, utc_now(), start_hour, end_hour, limit)]
        return sum(self.start(ndr_pk) is not None for ndr_pk in due)

    def run(self, stop: threading.Event, start_hour: int, end_hour: int,
            every_seconds: float = 5) -> None:
        while not stop.is_set():
            try:
                self.list_blocked()
                self.send_due(start_hour, end_hour)
            except TmsError as exc:
                log.warning("First messages paused, TMS problem: %s", type(exc).__name__)
            except Exception as exc:
                log.error("Sending first messages failed: %s", type(exc).__name__)
            stop.wait(every_seconds)
