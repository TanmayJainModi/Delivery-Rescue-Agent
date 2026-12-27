"""Makes sure each agreed fix reaches the TMS exactly once.

Every fix is saved in our database with its own request number BEFORE it is sent.
Each retry, even after a restart, reuses that number, so the TMS ignores repeats.
"""
import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, String, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker

from ..db import Base
from .client import WRITE_PATHS, TmsClient
from .errors import TmsError, TmsRejected, TmsUnavailable
from .limiter import Priority

log = logging.getLogger(__name__)

PENDING = "pending"            # not confirmed yet; safe to send again
SUCCEEDED = "succeeded"
REJECTED = "rejected"          # the TMS said no
NEEDS_REVIEW = "needs_review"  # the TMS said yes but shows something else


class DecisionConflict(TmsError):
    """Same decision id, different details. The TMS would silently ignore the
    new details, so we stop here. A changed decision needs a new id."""


class WriteNotConfirmed(TmsError):
    """The TMS accepted the write, but its reply doesn't match what we asked for."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TmsWrite(Base):
    __tablename__ = "tms_writes"
    __table_args__ = (UniqueConstraint("account", "decision_id"),)

    idempotency_key: Mapped[str] = mapped_column(String(36), primary_key=True)
    account: Mapped[str] = mapped_column(String(16))
    decision_id: Mapped[str] = mapped_column(String(200))
    awb: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default=PENDING, index=True)
    result: Mapped[dict | None] = mapped_column(JSON)
    error_status: Mapped[int | None]
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_message: Mapped[str | None] = mapped_column(String(500))
    retries: Mapped[int | None]    # repeats after an error, for the history
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class TmsWriter:
    def __init__(self, client: TmsClient, sessions: sessionmaker):
        self._client = client
        self._sessions = sessions

    # decision_id names one thing the customer agreed to, e.g. "conv42:reattempt:1".

    def schedule_reattempt(self, decision_id: str, awb: str, date: str, slot: str,
                           note: str = "") -> dict:
        return self._write(decision_id, awb, "reattempt",
                           {"date": date, "slot": slot, "note": note})

    def update_address(self, decision_id: str, awb: str, line1: str, landmark: str,
                       city: str, pincode: str) -> dict:
        return self._write(decision_id, awb, "address",
                           {"line1": line1, "landmark": landmark, "city": city,
                            "pincode": pincode})

    def switch_to_prepaid(self, decision_id: str, awb: str) -> dict:
        return self._write(decision_id, awb, "prepaid", {"mode": "prepaid"})

    def confirm_rto(self, decision_id: str, awb: str, reason: str) -> dict:
        return self._write(decision_id, awb, "rto", {"reason": reason})

    def opt_out(self, decision_id: str, awb: str) -> dict:
        return self._write(decision_id, awb, "opt_out", {})

    def is_saved(self, decision_id: str) -> bool:
        with self._sessions() as db:
            return db.scalar(select(TmsWrite.status).where(
                TmsWrite.account == self._client.account, TmsWrite.decision_id == decision_id)) == SUCCEEDED

    def resume_pending(self) -> int:
        """Finish writes that were interrupted. Returns how many are still pending."""
        with self._sessions() as db:
            writes = db.scalars(
                select(TmsWrite)
                .where(TmsWrite.account == self._client.account, TmsWrite.status == PENDING)
                .order_by(TmsWrite.created_at)
            ).all()
        still_pending = 0
        for write in writes:
            try:
                self._send(write, Priority.BACKGROUND)
            except TmsUnavailable:
                still_pending += 1
            except (TmsRejected, WriteNotConfirmed):
                pass  # already saved on the record for staff to see
        return still_pending

    def _write(self, decision_id: str, awb: str, action: str, payload: dict) -> dict:
        write = self._save_first(decision_id, awb, action, payload)
        if (write.awb, write.action, write.payload) != (awb, action, payload):
            raise DecisionConflict(f"Decision {decision_id} was already used for another change")
        if write.status == SUCCEEDED:
            return write.result
        if write.status == REJECTED:
            raise TmsRejected(write.error_status, write.error_code, write.error_message)
        if write.status == NEEDS_REVIEW:
            raise WriteNotConfirmed(write.error_message)
        return self._send(write, Priority.LIVE)

    def _save_first(self, decision_id: str, awb: str, action: str, payload: dict) -> TmsWrite:
        if action not in WRITE_PATHS:
            raise ValueError(f"Unknown action {action}")
        find = select(TmsWrite).where(
            TmsWrite.account == self._client.account, TmsWrite.decision_id == decision_id
        )
        with self._sessions() as db:
            if existing := db.scalar(find):
                return existing
            write = TmsWrite(
                idempotency_key=str(uuid.uuid4()), account=self._client.account,
                decision_id=decision_id, awb=awb, action=action, payload=payload,
            )
            db.add(write)
            try:
                db.commit()
                return write
            except IntegrityError:  # another request saved the same decision just now
                db.rollback()
                return db.scalars(find).one()

    def _send(self, write: TmsWrite, priority: Priority) -> dict:
        retries = []
        try:
            return self._send_once(write, priority, lambda: retries.append(1))
        finally:
            if retries:
                with self._sessions() as db:
                    row = db.get_one(TmsWrite, write.idempotency_key)
                    row.retries = (row.retries or 0) + len(retries)
                    db.commit()

    def _send_once(self, write: TmsWrite, priority: Priority, on_retry: Callable[[], None]) -> dict:
        try:
            result = self._client.send_write(
                write.awb, write.action, write.payload, write.idempotency_key, priority, on_retry
            )
        except TmsRejected as exc:
            self._finish(write, REJECTED, error_status=exc.status, error_code=exc.code,
                         error_message=exc.message[:500])
            raise
        except TmsUnavailable:
            # The write may have been saved even though we never heard back.
            result = self._look_up(write, priority)
            if result is None:
                log.error("TMS write %s is still pending", write.idempotency_key)
                raise
        if not _matches(write.action, write.payload, result):
            message = f"TMS reply does not match the requested {write.action}"
            self._finish(write, NEEDS_REVIEW, result=result, error_message=message)
            log.error("%s (write %s)", message, write.idempotency_key)
            raise WriteNotConfirmed(message)
        self._finish(write, SUCCEEDED, result=result)
        return result

    def _look_up(self, write: TmsWrite, priority: Priority) -> dict | None:
        try:
            shipment = self._client.get_shipment(write.awb, priority)
        except TmsError:
            return None
        return shipment if _matches(write.action, write.payload, shipment) else None

    def _finish(self, write: TmsWrite, status: str, **fields) -> None:
        with self._sessions() as db:
            row = db.get_one(TmsWrite, write.idempotency_key)
            row.status = status
            for name, value in fields.items():
                setattr(row, name, value)
            db.commit()


def _matches(action: str, payload: dict, shipment: dict) -> bool:
    """Does the shipment show the change we asked for?"""
    if action == "reattempt":
        booked = shipment.get("next_attempt") or {}
        return (booked.get("date"), booked.get("slot")) == (payload["date"], payload["slot"])
    if action == "address":
        saved = shipment.get("address") or {}
        return all(
            (saved.get(field) or "").strip() == payload[field].strip()
            for field in ("line1", "landmark", "city", "pincode")
        )
    if action == "prepaid":
        return str(shipment.get("payment_mode")).startswith("PREPAID")
    if action == "rto":
        return str(shipment.get("status")).startswith("RTO")
    return shipment.get("opted_out") is True
