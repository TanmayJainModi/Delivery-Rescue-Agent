"""The only way a message reaches a customer, so the STOP check and the check for promises
can't be skipped."""
import logging
import re
from datetime import datetime

from sqlalchemy.orm import Session

from .ask import ASK
from .contact_rules import has_opted_out
from .models import Conversation, Message, TimelineEvent, utc_now
from .replies import REPLIES

log = logging.getLogger(__name__)
NO_REPLY = "No reply after our reminder"
UNKNOWN_REASON = "Unknown failure reason"
BLOCKED = "New failed delivery, but the customer said STOP. Do not message."
# Nobody may promise money back or anything free. Our replies are prepared, but they can
# repeat what a customer typed, such as an address.
_PROMISE = re.compile(
    r"refund|discount|cash ?back|coupon|voucher|compensat|\bmuft\b|\d ?% off"
    r"|free (?:home )?(?:delivery|shipping)|(?:delivery|shipping) (?:is |will be )?free"
    r"|paisa? wapas|paise wapas|रिफंड|रिफ़ंड|रीफंड|डिस्काउंट|कैशबैक|छूट|मुफ्त|मुफ़्त|पैसे वापस"
    r"|thallupadi|ilavasa|pana(?:m|tha|ththai) thirumba|தள்ளுபடி|இலவச|ரீஃபண்ட்|பணத்தைத் திரும்ப", re.I)
_REFUSALS = [texts["no_discount"] for texts in ASK.values()]


def promises_money(text: str) -> bool:
    for refusal in _REFUSALS:  # "I can't offer a discount or refund" is fine
        text = text.replace(refusal, "")
    return bool(_PROMISE.search(text))


class MessageBlocked(Exception):
    """The customer has opted out."""


class PromiseBlocked(Exception):
    """Staff wrote something that sounds like a refund, discount or free delivery."""


def is_blocked(db: Session, conversation: Conversation) -> bool:
    if conversation.opted_out:
        return True
    return not conversation.is_test and has_opted_out(
        db, conversation.account, conversation.ndr.phone)


def send_to_customer(db: Session, conversation: Conversation, text: str,
                     sender: str = "agent") -> Message:
    """Our channel is a web chat, so saving the message is what delivers it.
    The caller commits."""
    if is_blocked(db, conversation):
        raise MessageBlocked()
    if promises_money(text) and sender == "staff":
        db.add(TimelineEvent(account=conversation.account, awb=conversation.awb, event="MESSAGE_BLOCKED",
                             detail="Written by staff"))
        raise PromiseBlocked()
    if promises_money(text):
        log.error("A message that sounds like a promise was blocked")
        db.add(TimelineEvent(account=conversation.account, awb=conversation.awb, event="MESSAGE_BLOCKED"))
        flag_for_staff(db, conversation, "A message was blocked because it sounded like a promise")
        text = REPLIES[conversation.language]["person"]
    message = Message(conversation_id=conversation.id, sender=sender, text=text)
    db.add(message)
    db.flush()
    return message


def flag_for_staff(db: Session, conversation: Conversation, reason: str) -> None:
    """Adds a reason. It stays until it is solved, whatever else happens."""
    reasons = conversation.staff_reasons or []
    if any(r["reason"] == reason for r in reasons):
        return
    db.add(TimelineEvent(account=conversation.account, awb=conversation.awb,
                         event="FLAGGED_FOR_STAFF", detail=reason))
    _set_reasons(conversation, [*reasons, {"reason": reason, "since": utc_now().isoformat()}])


def clear_flags(conversation: Conversation, solved: set[str]) -> None:
    """The parcel's history still shows them."""
    _set_reasons(conversation, [r for r in conversation.staff_reasons or [] if r["reason"] not in solved])


def _set_reasons(conversation: Conversation, reasons: list[dict]) -> None:
    conversation.staff_reasons = reasons
    conversation.needs_staff_since = datetime.fromisoformat(reasons[0]["since"]) if reasons else None


def save_from_customer(db: Session, conversation: Conversation, text: str) -> Message:
    message = Message(conversation_id=conversation.id, sender="customer", text=text)
    db.add(message)
    db.flush()
    return message
