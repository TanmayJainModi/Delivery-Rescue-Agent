"""Copies new failed deliveries from the TMS into our database.

The TMS adds new ones at the END of its list. A quick check starts at the last page
and stops at the first page with nothing new. The docs don't promise that order, so
we also read the whole list every so often.
"""
import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .models import Ndr, SyncState, TimelineEvent, as_utc, utc_now
from .tms import Priority, TmsClient

log = logging.getLogger(__name__)


class Collector:
    def __init__(self, client: TmsClient, sessions: sessionmaker,
                 full_sync_every: timedelta = timedelta(minutes=30)):
        self._client = client
        self._sessions = sessions
        self._full_sync_every = full_sync_every

    def sync(self, priority: Priority = Priority.BACKGROUND) -> int:
        """Save failed deliveries we haven't seen. Returns how many were new.

        Everything is saved in one go at the end. If we are cut off halfway nothing is
        saved, so the next quick check can't mistake a partly read list for a finished one.
        """
        account = self._client.account
        with self._sessions() as db:
            known = set(db.scalars(select(Ndr.ndr_id).where(Ndr.account == account)))
            state = db.get(SyncState, account)
            full = state is None or utc_now() - as_utc(state.last_full_sync_at) >= self._full_sync_every

        started = utc_now()
        new: dict[str, Ndr] = {}
        for page in self._client.iter_ndr_pages(priority=priority):
            fresh = [e for e in page if e.get("ndr_id") not in known and e.get("ndr_id") not in new]
            for event in fresh:
                if row := _to_row(account, event):
                    new[row.ndr_id] = row
            # An empty page only means the list got shorter while we were reading.
            if page and not fresh and not full:
                break

        with self._sessions() as db:
            for row in new.values():
                _add(db, row)
            if full:
                db.merge(SyncState(account=account, last_full_sync_at=started))
            db.commit()
        log.info("%s check: %d new failed deliveries", "Full" if full else "Quick", len(new))
        return len(new)

    def run(self, stop: threading.Event, every_seconds: float) -> None:
        """Keep checking until told to stop. One bad round never ends the loop."""
        while not stop.is_set():
            try:
                self.sync()
            except Exception as exc:
                # The type only: the message could contain customer details.
                log.error("Checking for failed deliveries failed: %s", type(exc).__name__)
            stop.wait(every_seconds)


def save_event(db: Session, account: str, event: dict) -> int:
    """Save one failed delivery now, without waiting for the next check.
    Returns our row id. The caller commits."""
    existing = db.scalar(select(Ndr.id).where(Ndr.account == account,
                                              Ndr.ndr_id == event.get("ndr_id")))
    if existing:
        return existing
    row = _to_row(account, event)
    if row is None:
        raise ValueError("The TMS sent a damaged record")
    _add(db, row)
    db.flush()
    return row.id


def _add(db: Session, row: Ndr) -> None:
    db.add(row)
    db.add(TimelineEvent(account=row.account, awb=row.awb, at=row.attempted_at,
                         event="DELIVERY_FAILED", detail=row.reason_code))


def _to_row(account: str, event: dict) -> Ndr | None:
    """One damaged record must not block the rest."""
    try:
        customer = event["customer"]
        return Ndr(
            account=account,
            ndr_id=event["ndr_id"],
            awb=event["awb"],
            brand=event["brand"],
            reason_code=event["reason_code"],
            courier_remark=event.get("courier_remark") or "",
            attempt_no=int(event["attempt_no"]),
            attempted_at=as_utc(datetime.fromisoformat(event["attempted_at"])),
            payment_mode=event["payment_mode"],
            cod_amount=float(event["cod_amount"]),
            customer_name=customer["name"],
            phone=normalise_phone(customer["phone"]),
            language=customer.get("preferred_language"),
            address=event["address"],
            items=event.get("items") or [],
        )
    except (KeyError, TypeError, ValueError) as exc:
        log.error("Skipped damaged record %s (%s)", event.get("ndr_id"), type(exc).__name__)
        return None


def normalise_phone(phone: str) -> str:
    """'+91 91670-21521' and '9167021521' are the same customer."""
    return "".join(c for c in str(phone) if c.isdigit())[-10:]


def main() -> None:
    from .config import settings
    from .db import make_session_factory

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not settings.tms_api_key:
        raise SystemExit("Set TMS_API_KEY in .env first")
    client = TmsClient(settings.tms_api_key, settings.tms_base_url)
    collector = Collector(client, make_session_factory(settings.database_url),
                          timedelta(minutes=settings.full_sync_minutes))
    try:
        collector.run(threading.Event(), settings.poll_seconds)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
