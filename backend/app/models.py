import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(moment: datetime) -> datetime:
    """SQLite forgets the time zone; everything we store is UTC."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


class Ndr(Base):
    """One failed delivery, copied from the TMS. `account` is the TMS key it came from."""
    __tablename__ = "ndrs"
    __table_args__ = (UniqueConstraint("account", "ndr_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account: Mapped[str] = mapped_column(String(16))
    ndr_id: Mapped[str] = mapped_column(String(64))
    awb: Mapped[str] = mapped_column(String(64), index=True)
    brand: Mapped[str] = mapped_column(String(120))
    reason_code: Mapped[str] = mapped_column(String(60))
    courier_remark: Mapped[str] = mapped_column(String(500))
    attempt_no: Mapped[int]
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    payment_mode: Mapped[str] = mapped_column(String(30))
    cod_amount: Mapped[float]
    customer_name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(20))
    language: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[dict] = mapped_column(JSON)
    items: Mapped[list] = mapped_column(JSON)
    # "new" until the first message is sent
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class OptOut(Base):
    """A customer who said STOP. Applies to all their parcels in the same account."""
    __tablename__ = "opt_outs"

    account: Mapped[str] = mapped_column(String(16), primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), primary_key=True)
    awb: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class TimelineEvent(Base):
    """Everything that happens to a parcel, in order."""
    __tablename__ = "timeline_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    account: Mapped[str] = mapped_column(String(16))
    awb: Mapped[str] = mapped_column(String(64), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    event: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(500), default="")


class SyncState(Base):
    __tablename__ = "sync_state"

    account: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_full_sync_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Conversation(Base):
    """One chat about one failed delivery. The id is a random secret, used in the chat link."""
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
                                    default=lambda: str(uuid.uuid4()))
    # Unique, so one failed delivery can never start two chats
    ndr_pk: Mapped[int] = mapped_column(ForeignKey("ndrs.id"), unique=True)
    account: Mapped[str] = mapped_column(String(16))
    awb: Mapped[str] = mapped_column(String(64), index=True)
    language: Mapped[str] = mapped_column(String(20))
    # Test deliveries from the sandbox all share one phone number, so in test chats
    # a STOP covers only that parcel.
    is_test: Mapped[bool] = mapped_column(default=False)
    opted_out: Mapped[bool] = mapped_column(default=False)
    # The customer asked for this language, so don't follow their typing any more
    language_locked: Mapped[bool | None]
    # What we last asked, e.g. "ask_slot". Empty means the first message's question.
    asked: Mapped[str | None] = mapped_column(String(20))
    # What the customer has chosen so far, before it is confirmed
    draft: Mapped[dict | None] = mapped_column(JSON)
    # What the customer has clearly said yes to
    agreed: Mapped[dict | None] = mapped_column(JSON)
    agreed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Agreed changes still to be saved in the TMS, and whether that is "pending" or needs
    # a person ("review"). Both empty: everything is saved.
    tms_jobs: Mapped[list | None] = mapped_column(JSON)
    tms_state: Mapped[str | None] = mapped_column(String(20), index=True)
    # Someone said they are not the customer: share no order details
    details_locked: Mapped[bool | None]
    # Every open reason why staff should look: [{"reason": ..., "since": ...}], and since
    # when the oldest is waiting. Change them with flag_for_staff and clear_flags.
    staff_reasons: Mapped[list | None] = mapped_column(JSON)
    needs_staff_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # The staff member in charge. The agent stays silent until they give the chat back.
    taken_by: Mapped[str | None] = mapped_column(String(40))
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # First fix saved in the TMS; and first clear result, which includes a return
    rescued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When we sent the one reminder
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The voice call on the website: when it last rang, and ringing, answered, declined or ended
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    call_state: Mapped[str | None] = mapped_column(String(10))
    # For the graders' chats, where an unexpected message would confuse the check
    no_reminders: Mapped[bool | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    ndr: Mapped[Ndr] = relationship(lazy="joined")

    @property
    def staff_flag(self) -> str | None:
        """The newest open reason."""
        return self.staff_reasons[-1]["reason"] if self.staff_reasons else None


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    sender: Mapped[str] = mapped_column(String(10))  # agent, customer or staff
    text: Mapped[str] = mapped_column(Text)
    # Customer messages only: what the LLM saw, the real values behind its labels,
    # and what we understood
    masked_text: Mapped[str | None] = mapped_column(Text)
    parts: Mapped[dict | None] = mapped_column(JSON)
    understood: Mapped[dict | None] = mapped_column(JSON)
    # Agent messages only: staff said this reply was wrong. {"by", "note", "at"}
    wrong: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class LlmCall(Base):
    """What each LLM call used, to work out the cost per rescue."""
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(36), index=True)
    model: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
