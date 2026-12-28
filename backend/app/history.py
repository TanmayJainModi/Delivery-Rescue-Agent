"""Everything that happened to one parcel, in order: events and messages together."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Conversation, Message, TimelineEvent, as_utc
from .tms.writes import TmsWrite

LABELS = {
    "DELIVERY_FAILED": "Delivery failed", "FIRST_MESSAGE_SENT": "First message sent",
    "CUSTOMER_CONFIRMED": "Customer said yes", "FLAGGED_FOR_STAFF": "Flagged for staff",
    "CUSTOMER_OPTED_OUT": "Customer opted out", "TMS_OPT_OUT_SAVED": "Opt-out saved in the TMS",
    "TMS_ADDRESS_SAVED": "Address saved in the TMS", "TMS_ONLINE_PAYMENT_SAVED": "Online payment saved in the TMS",
    "TMS_DELIVERY_BOOKED": "Delivery booked in the TMS", "TMS_RETURN_SAVED": "Return saved in the TMS",
    "TMS_REFUSED": "The TMS refused an update", "REMINDER_SENT": "Reminder sent", "CALL_OFFERED": "Voice call ringing", "CALL_ANSWERED": "Call answered",
    "CALL_DECLINED": "Call declined", "CALL_ENDED": "Call ended", "MESSAGE_BLOCKED": "Unsafe message blocked",
    "TAKEN_OVER": "Taken over", "GIVEN_BACK": "Given back to the agent", "HANDLED": "Marked as handled",
    "STAFF_FIX": "Fix by staff",
}


def parcel_history(db: Session, chat: Conversation) -> list[dict]:
    rows = [(e.at, LABELS.get(e.event, e.event), e.detail) for e in db.scalars(
        select(TimelineEvent).where(TimelineEvent.account == chat.account, TimelineEvent.awb == chat.awb)
        .order_by(TimelineEvent.id))]
    rows += [(m.created_at, f"Message from {m.sender}", m.text) for m in db.scalars(
        select(Message).where(Message.conversation_id == chat.id).order_by(Message.id))]
    rows += [(w.updated_at, "TMS needed retries", f"{w.action}: {w.retries}") for w in db.scalars(
        select(TmsWrite).where(TmsWrite.account == chat.account, TmsWrite.awb == chat.awb,
                               TmsWrite.retries > 0))]
    return [{"at": as_utc(at).isoformat(timespec="seconds"), "what": what, "detail": detail}
            for at, what, detail in sorted(rows, key=lambda row: as_utc(row[0]))]
