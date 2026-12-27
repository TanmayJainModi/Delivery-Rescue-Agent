"""Sends what the customer agreed to the TMS, and says truthfully how it went.

The agreed plan waits in the chat (`tms_jobs`) from the moment of the yes, and each part is
removed once it is saved. If the TMS or our app goes down halfway, the rest is finished
later, and TmsWriter makes sure nothing is saved twice."""
import logging
from datetime import date, datetime

from sqlalchemy.orm import Session

from .ask import ASK, SLOT_NAMES, day_name, first_or_ask
from .decide import ANGRY, CONFUSED, FRUSTRATED, NO_PINCODE, NOT_SERVED, NOT_UNDERSTOOD, STUCK, TOO_FAR, open_days
from .messaging import NO_REPLY, clear_flags, flag_for_staff
from .models import Conversation, TimelineEvent, utc_now
from .tms import TmsAuthError, TmsClient, TmsError, TmsRejected, TmsUnavailable, TmsWriter

log = logging.getLogger(__name__)
PENDING, REVIEW = "pending", "review"
WAITING = "A TMS update is not confirmed yet"
SOLVED_BY_A_FIX = {WAITING, NO_REPLY, ANGRY, NOT_UNDERSTOOD, CONFUSED, FRUSTRATED, STUCK, NO_PINCODE, TOO_FAR, NOT_SERVED}
# The address goes first: a new slot for a wrong address would only fail again.
PARTS = {"rto": ("rto",), "line1": ("line1", "landmark", "city", "pincode"),
         "prepaid": ("prepaid",), "date": ("date", "slot")}
# Refusals the customer can solve: what to ask, and what to forget
FIXABLE = {"SUNDAY": ("ask_day", ("date", "slot")), "BAD_DATE": ("ask_day", ("date", "slot")),
           "BAD_SLOT": ("ask_day", ("date", "slot")), "NOT_SERVICEABLE": ("ask_pincode", ("pincode", "city")),
           "BAD_ADDRESS": ("ask_line1", ("line1",))}


class PlanSaver:
    def __init__(self, client: TmsClient, writer: TmsWriter):
        self._client, self._writer = client, writer

    def add(self, chat: Conversation, job_id: str, plan: dict, refused_before: bool) -> None:
        """The caller commits this together with the customer's yes."""
        job = {"id": job_id, "plan": plan, "refused": refused_before,
               # After our own booking the parcel is no longer open, and that is fine
               "checked": bool((chat.agreed or {}).get("date"))}
        chat.tms_jobs = [*(chat.tms_jobs or []), job]
        chat.tms_state = PENDING

    def save(self, db: Session, chat: Conversation, now: datetime) -> list[str]:
        """Returns what to tell the customer. If `chat.tms_state` is still PENDING, the
        rest could not be saved yet. Commits before each TMS call, so nothing is lost."""
        text, lines = ASK[chat.language], []
        while chat.tms_jobs:
            job = chat.tms_jobs[0]
            part = next((p for p in PARTS if p in job["plan"]), None)
            if part is None:
                chat.tms_jobs = chat.tms_jobs[1:]
                continue
            db.commit()
            try:
                if not job["checked"]:
                    if self._client.get_shipment(chat.awb).get("status") != "NDR":
                        return lines + self._to_person(db, chat, "The parcel was already changed in the TMS")
                    job = self._update_job(chat, {**job, "checked": True})
                    db.commit()
                result = self._write(f"{job['id']}:{part}", chat.awb, part, job["plan"])
            except (TmsUnavailable, TmsAuthError) as exc:
                log.error("Agreed plan not saved yet: %s", type(exc).__name__)
                flag_for_staff(db, chat, WAITING)
                db.commit()
                return lines
            except TmsRejected as exc:
                db.add(TimelineEvent(account=chat.account, awb=chat.awb, event="TMS_REFUSED",
                                     detail=exc.code))
                if exc.code in FIXABLE and not job["refused"]:
                    return lines + self._ask_again(db, chat, job["plan"], exc.code, now)
                return lines + self._to_person(db, chat, f"The TMS refused an update: {exc.code}")
            except TmsError as exc:
                return lines + self._to_person(db, chat, f"A TMS update looks wrong: {type(exc).__name__}")
            line = self._record(db, chat, part, job["plan"], result)
            lines.append(line if lines else f"{text['done']} {line}")
            self._update_job(chat, {**job, "plan": {
                k: v for k, v in job["plan"].items() if k not in PARTS[part]}})
            db.commit()

        chat.tms_state = None
        clear_flags(chat, SOLVED_BY_A_FIX)
        agreed = chat.agreed or {}
        if chat.asked == "agreed" and not agreed.get("date") and not agreed.get("rto"):
            # A new address or payment alone doesn't bring the courier back
            chat.asked, chat.draft = "ask_slot", {**(chat.draft or {}), "wants_slot": True}
            lines.append(first_or_ask("ask_slot", chat.language))
        db.commit()
        return lines

    def _write(self, decision_id: str, awb: str, part: str, plan: dict) -> dict:
        if part == "rto":
            return self._writer.confirm_rto(decision_id, awb, plan["rto"])
        if part == "line1":
            return self._writer.update_address(decision_id, awb, plan["line1"], plan.get("landmark", ""),
                                               plan.get("city", ""), plan["pincode"])
        if part == "prepaid":
            return self._writer.switch_to_prepaid(decision_id, awb)
        return self._writer.schedule_reattempt(decision_id, awb, plan["date"], plan["slot"])

    @staticmethod
    def _update_job(chat: Conversation, job: dict) -> dict:
        chat.tms_jobs = [job, *chat.tms_jobs[1:]]  # a new list, so the database sees the change
        return job

    @staticmethod
    def _record(db: Session, chat: Conversation, part: str, plan: dict, result: dict) -> str:
        """Our copy, the history, and the sentence for the customer."""
        text, ndr, detail = ASK[chat.language], chat.ndr, ""
        if part == "rto":
            event, line = "TMS_RETURN_SAVED", text["did_rto"]
            ndr.status = "returned"
        elif part == "line1":
            event, line = "TMS_ADDRESS_SAVED", text["did_address"]
            ndr.address = {**(ndr.address or {}), **{k: plan.get(k, "") for k in PARTS["line1"]}}
        elif part == "prepaid":
            event = "TMS_ONLINE_PAYMENT_SAVED"
            line = text["did_prepaid_link" if result.get("payment_link") else "did_prepaid"]
            ndr.payment_mode = result["payment_mode"]
        else:
            event, line, detail = "TMS_DELIVERY_BOOKED", text["did_slot"], f"{plan['date']} {plan['slot']}"
            ndr.status = "rebooked"
        db.add(TimelineEvent(account=chat.account, awb=chat.awb, event=event, detail=detail))
        chat.resolved_at = chat.resolved_at or utc_now()
        chat.rescued_at = None if part == "rto" else chat.rescued_at or utc_now()
        booked = plan if part == "date" else None
        return line.format(
            awb=chat.awb, link=result.get("payment_link"),
            address=", ".join(plan[k] for k in PARTS["line1"] if plan.get(k)),
            day=booked and day_name(date.fromisoformat(plan["date"]), chat.language),
            slot=booked and SLOT_NAMES[chat.language][plan["slot"]])

    @staticmethod
    def _to_person(db: Session, chat: Conversation, reason: str) -> list[str]:
        chat.tms_jobs, chat.tms_state, chat.asked, chat.draft = [], REVIEW, "agreed", {}
        flag_for_staff(db, chat, reason)
        db.commit()
        return [ASK[chat.language]["person_check"]]

    @staticmethod
    def _ask_again(db: Session, chat: Conversation, left: dict, code: str, now: datetime) -> list[str]:
        """What was not saved becomes an open draft again, without the refused detail."""
        text = ASK[chat.language]
        question, forget = FIXABLE[code]
        chat.agreed = {k: v for k, v in (chat.agreed or {}).items() if k not in left}
        draft = {**(chat.draft or {}), **{k: v for k, v in left.items() if k not in forget}, "refused": True}
        if "date" in left:
            draft["wants_slot"] = True
        if "line1" in left:
            draft["fixing_address"] = True
        chat.tms_jobs, chat.tms_state, chat.asked, chat.draft = [], None, question, draft
        db.commit()
        if question == "ask_day":
            days = " / ".join(day_name(d, chat.language) for d in open_days(now))
            return [text["slot_refused"], text["ask_day"].format(days=days)]
        why = text["not_served"].format(pincode=left["pincode"]) if question == "ask_pincode" \
            else text["address_refused"]
        return [why, text[question]]
