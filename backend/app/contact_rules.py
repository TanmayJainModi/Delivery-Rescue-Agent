"""Decides who we may message, and when."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from .models import Ndr, OptOut, TimelineEvent

IST = timezone(timedelta(hours=5, minutes=30))


def within_hours(now: datetime, start_hour: int, end_hour: int) -> bool:
    """True from start_hour up to, but not including, end_hour, Indian time."""
    return start_hour <= now.astimezone(IST).hour < end_hour


def has_opted_out(db: Session, account: str, phone: str) -> bool:
    return db.get(OptOut, (account, phone)) is not None


def record_opt_out(db: Session, account: str, phone: str, awb: str) -> None:
    """Remember a STOP. Safe to call twice. The caller commits."""
    if not has_opted_out(db, account, phone):
        db.add(OptOut(account=account, phone=phone, awb=awb))
        db.add(TimelineEvent(account=account, awb=awb, event="CUSTOMER_OPTED_OUT"))
        db.flush()


def ready_for_first_message(
    db: Session, account: str, now: datetime, start_hour: int, end_hour: int, limit: int = 50
) -> list[Ndr]:
    """New failed deliveries we may message now. Latest first, because those are the
    ones we can still reach within 30 minutes."""
    if not within_hours(now, start_hour, end_hour):
        return []
    opted_out = exists().where(OptOut.account == Ndr.account, OptOut.phone == Ndr.phone)
    return list(db.scalars(
        select(Ndr)
        .where(Ndr.account == account, Ndr.status == "new", ~opted_out)
        .order_by(Ndr.attempted_at.desc(), Ndr.id)
        .limit(limit)
    ))


def new_but_blocked(db: Session, account: str) -> list[Ndr]:
    return list(db.scalars(
        select(Ndr).join(OptOut, (OptOut.account == Ndr.account) & (OptOut.phone == Ndr.phone))
        .where(Ndr.account == account, Ndr.status == "new")))
