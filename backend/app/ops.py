"""The staff screen's API: the chat list, one chat, taking over, fixes and the numbers."""
import hashlib
import hmac
import logging
import statistics
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from .accounts import Accounts
from .agent import Agent
from .config import Settings
from .contact_rules import IST
from .decide import PIN_CITY, SLOTS, open_days, open_slots
from .history import parcel_history
from .messaging import PromiseBlocked, clear_flags, is_blocked, send_to_customer
from .models import Conversation, LlmCall, Message, Ndr, TimelineEvent, as_utc, utc_now
from .save_plan import PENDING
from .staff_summary import URGENT, read_as, summarize

log = logging.getLogger(__name__)
SESSION_HOURS = 12
WRONG_TRIES_PER_MINUTE = 5
# US dollars per million tokens, in and out. The 3.8 price doubles on 1 January 2027.
PRICES = {"gemini-3.1-flash-lite": (0.25, 1.50), "gemini-3.5-flash-lite": (0.30, 2.50),
          "gemini-3.8-flash": (0.75, 3.75), "openai/gpt-oss-120b": (0.33, 0.71)}
# The same in rupees, before GST. An offer that ends with 2026: check again in January.
PRICES_INR = {"deepseekv4.1-flash-1214": (14, 55)}

STATUS = case(
    (Conversation.taken_by.is_not(None), "with_person"),
    (Conversation.needs_staff_since.is_not(None), "needs_person"),
    (Conversation.opted_out.is_(True), "opted_out"),
    (Ndr.status == "rebooked", "fixed"),
    (Ndr.status == "returned", "returned"),
    (Ndr.status == "closed", "closed"),
    else_="waiting")
# The reasons are stored as a JSON list, so look for the words in it
URGENT_FIRST = case((or_(*(cast(Conversation.staff_reasons, String).contains(r, autoescape=True)
                           for r in URGENT)), 0), else_=1)
Period = Literal["today", "week", "all"]


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=40, pattern=r"\S")
    password: str = Field(max_length=200)


class StaffMessage(BaseModel):
    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class WrongReply(BaseModel):
    wrong: bool = True  # False takes the mark away
    note: str = Field(default="", max_length=300)


class SlotFix(BaseModel):
    date: date
    slot: str = Field(pattern=f"^({'|'.join(SLOTS)})$")


class AddressFix(BaseModel):
    line1: str = Field(min_length=3, max_length=200, pattern=r"\S")
    landmark: str = Field(default="", max_length=200)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")


class Sessions:
    """Signed logins, so nothing needs to be stored. A new password logs everyone out."""

    def __init__(self, password: str):
        self._password = password
        self._key = hashlib.scrypt(password.encode(), salt=b"dellivery-ops", n=2 ** 14, r=8, p=1)
        self._wrong: list[float] = []

    def log_in(self, name: str, password: str) -> str:
        now = time.monotonic()
        self._wrong = [t for t in self._wrong if now - t < 60]
        if len(self._wrong) >= WRONG_TRIES_PER_MINUTE:
            raise HTTPException(429, "Too many wrong passwords. Wait a minute, then try again.")
        if not hmac.compare_digest(password.encode(), self._password.encode()):
            self._wrong.append(now)
            raise HTTPException(401, "Wrong password")
        return self._sign(f"{int(time.time()) + SESSION_HOURS * 3600}:{name.strip().encode().hex()}")

    def _sign(self, value: str) -> str:
        return f"{value}:{hmac.new(self._key, value.encode(), 'sha256').hexdigest()}"

    def name_of(self, token: str | None) -> str | None:
        value = (token or "").rpartition(":")[0]
        if not value or not hmac.compare_digest(self._sign(value).encode(), token.encode()):
            return None
        expires, _, name = value.partition(":")
        return bytes.fromhex(name).decode() if int(expires) > time.time() else None


def create_ops_api(sessions: sessionmaker, accounts: Accounts, settings: Settings) -> APIRouter:
    api = APIRouter(prefix="/api/ops")
    logins = Sessions(settings.ops_password) if settings.ops_password else None

    def staff(ops_login: str | None = Cookie(default=None)) -> str:
        name = logins.name_of(ops_login) if logins else None
        if not name:
            raise HTTPException(401, "Please log in")
        return name

    @api.post("/login")
    def log_in(body: Login, request: Request, response: Response):
        if not logins:
            raise HTTPException(503, "The staff screen is off. Set OPS_PASSWORD in .env and restart.")
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie("ops_login", logins.log_in(body.name, body.password), httponly=True,
                            samesite="strict", secure=secure, max_age=SESSION_HOURS * 3600)
        return {"name": body.name.strip()}

    @api.post("/logout")
    def log_out(response: Response):
        response.delete_cookie("ops_login")
        return {}

    @api.get("/me")
    def me(name: str = Depends(staff)):
        return {"name": name, "practice": settings.demo_page}

    # ---- looking ----

    @api.get("/chats")
    def list_chats(status: str = "", brand: str = "", reason: str = "", language: str = "",
                   search: str = "", practice: bool = False, limit: int = 60, _: str = Depends(staff)):
        base = select(Conversation, STATUS.label("status")).join(Ndr, Ndr.id == Conversation.ndr_pk)
        if not practice:
            base = base.where(Conversation.is_test.is_(False))
        everything = base.subquery()
        for column, value in ((Ndr.brand, brand), (Ndr.reason_code, reason), (Conversation.language, language)):
            if value:
                base = base.where(column == value)
        if words := search.strip():
            base = base.where(or_(Conversation.awb.icontains(words, autoescape=True),
                                  Ndr.customer_name.icontains(words, autoescape=True)))
        last = select(func.max(Message.id)).where(
            Message.conversation_id == Conversation.id).correlate(Conversation).scalar_subquery()
        with sessions() as db:
            matching = base.subquery()
            counts = dict(db.execute(select(matching.c.status, func.count()).group_by(matching.c.status)).all())
            query = base.add_columns(last.label("last_id"))
            if status:
                query = query.where(STATUS == status)
            rows = db.execute(query.order_by(
                case((STATUS == "needs_person", 0), else_=1),
                case((STATUS == "needs_person", URGENT_FIRST)),  # then the longest wait
                case((STATUS == "needs_person", Conversation.needs_staff_since)),
                func.coalesce(last, 0).desc(), Conversation.created_at.desc()).limit(min(max(limit, 1), 300))).all()
            newest = {m.id: m for m in db.scalars(select(Message).where(
                Message.id.in_([r.last_id for r in rows if r.last_id])))}
            ndrs = select(Ndr.brand, Ndr.reason_code, everything.c.language).join(
                everything, everything.c.ndr_pk == Ndr.id).distinct()
            seen = db.execute(ndrs).all()
            return {"chats": [_summary(r[0], r.status, newest.get(r.last_id)) for r in rows],
                    "counts": counts,
                    "options": {"brand": sorted({s[0] for s in seen}), "reason": sorted({s[1] for s in seen}),
                                "language": sorted({s[2] for s in seen})}}

    @api.get("/chats/{chat_id}")
    def read_chat(chat_id: str, _: str = Depends(staff)):
        with sessions() as db:
            return _details(db, chat_id)

    @api.get("/numbers")
    def numbers(practice: bool = False, period: Period = "all", _: str = Depends(staff)):
        with sessions() as db:
            return _numbers(db, practice, settings.usd_inr, _start_of(period, datetime.now(IST)))

    @api.get("/wrong-replies")
    def wrong_replies(practice: bool = False, _: str = Depends(staff)):
        query = select(Message, Conversation).join(Conversation, Conversation.id == Message.conversation_id).where(
            Message.wrong.is_not(None))
        if not practice:
            query = query.where(Conversation.is_test.is_(False))
        with sessions() as db:
            return [_wrong_reply(db, message, chat)
                    for message, chat in db.execute(query.order_by(Message.id.desc()).limit(100))]

    # ---- acting ----

    def act(chat_id: str, name: str, do, must_have_taken: bool = True):
        """One action at a time per chat, and never while the agent is answering."""
        with sessions() as db:
            account = accounts.get(_find(db, chat_id).account)
        if not account:
            raise HTTPException(409, "This test chat used another TMS key, which we no longer have. "
                                     "You can read it but not change it.")
        with account.agent.lock_for(chat_id), sessions() as db:
            chat = _find(db, chat_id)
            if must_have_taken and chat.taken_by != name:
                raise HTTPException(409, f"{chat.taken_by} has taken over this chat" if chat.taken_by
                                    else "Take over the chat first")
            do(db, chat, account.agent)
            db.commit()
            return _details(db, chat_id)

    @api.post("/chats/{chat_id}/take")
    def take(chat_id: str, name: str = Depends(staff)):
        def do(db, chat, agent: Agent):
            if chat.taken_by != name:
                chat.taken_by, chat.taken_at = name, utc_now()
                _event(db, chat, "TAKEN_OVER", name)
        return act(chat_id, name, do, must_have_taken=False)

    @api.post("/chats/{chat_id}/give-back")
    def give_back(chat_id: str, name: str = Depends(staff)):
        def do(db, chat, agent: Agent):
            _give_back(db, chat)
            _event(db, chat, "GIVEN_BACK", name)
        return act(chat_id, name, do)

    @api.post("/chats/{chat_id}/handled")
    def handled(chat_id: str, name: str = Depends(staff)):
        def do(db, chat, agent: Agent):
            if chat.taken_by not in (None, name):
                raise HTTPException(409, f"{chat.taken_by} has taken over this chat")
            reasons = [r["reason"] for r in chat.staff_reasons or []]
            clear_flags(chat, set(reasons))
            chat.handled_at = utc_now()
            _event(db, chat, "HANDLED", ": ".join([name, "; ".join(reasons)]) if reasons else name)
            if chat.taken_by:
                _give_back(db, chat)
        return act(chat_id, name, do, must_have_taken=False)

    @api.post("/chats/{chat_id}/messages")
    def write(chat_id: str, body: StaffMessage, name: str = Depends(staff)):
        def do(db, chat, agent: Agent):
            _may_message(db, chat)
            try:
                send_to_customer(db, chat, body.text.strip(), "staff")
            except PromiseBlocked:
                db.commit()  # keep the note in the history
                raise HTTPException(422, "Not sent: this sounds like a promise of a refund, discount or "
                                         "free delivery. Please reword it.") from None
        return act(chat_id, name, do)

    @api.post("/chats/{chat_id}/messages/{message_id}/wrong")
    def mark_wrong(chat_id: str, message_id: int, body: WrongReply, name: str = Depends(staff)):
        """Only a note for us. The customer sees nothing, so nobody needs to take the chat over."""
        with sessions() as db:
            message = db.get(Message, message_id)
            if not message or message.conversation_id != chat_id or message.sender != "agent":
                raise HTTPException(404, "Reply not found")
            message.wrong = {"by": name, "note": body.note.strip(), "at": _time(utc_now())} if body.wrong else None
            db.commit()
            return _details(db, chat_id)

    def fix(chat_id: str, name: str, what: str, plan_for):
        def do(db, chat, agent: Agent):
            if chat.tms_state == PENDING:
                raise HTTPException(409, "An earlier update is still being saved. Please wait for it.")
            if chat.ndr.status != "contacted" and not (chat.opted_out and not _booked_or_returned(db, chat)):
                raise HTTPException(409, "This parcel is already booked, returned or closed. "
                                         "Please check with the TMS team.")
            plan, detail = plan_for(chat, agent)
            _event(db, chat, "STAFF_FIX", f"{name}: {detail}")
            if problem := agent.save_for_staff(db, chat, f"{chat.id}:staff:{uuid.uuid4()}", plan):
                raise HTTPException(502, problem)
        return act(chat_id, name, do)

    @api.post("/chats/{chat_id}/fix/slot")
    def fix_slot(chat_id: str, body: SlotFix, name: str = Depends(staff)):
        def plan(_, agent: Agent):
            if body.slot not in open_slots(body.date, agent.now()):
                raise HTTPException(422, "Choose an open slot: today to 3 days ahead, not a Sunday.")
            return {"date": body.date.isoformat(), "slot": body.slot}, f"book {body.date} {body.slot}"
        return fix(chat_id, name, "slot", plan)

    @api.post("/chats/{chat_id}/fix/address")
    def fix_address(chat_id: str, body: AddressFix, name: str = Depends(staff)):
        def plan(chat, agent: Agent):
            if agent.check_pincode(body.pincode) is False:
                raise HTTPException(422, f"We don't deliver to pincode {body.pincode}.")
            city = PIN_CITY.get(body.pincode[:3]) or (chat.ndr.address or {}).get("city", "")
            return {"line1": body.line1.strip(), "landmark": body.landmark.strip(), "city": city,
                    "pincode": body.pincode}, "change the address"
        return fix(chat_id, name, "address", plan)

    @api.post("/chats/{chat_id}/fix/online-payment")
    def fix_payment(chat_id: str, name: str = Depends(staff)):
        def plan(chat, agent: Agent):
            if chat.ndr.payment_mode != "COD":
                raise HTTPException(409, "This parcel is already set to online payment.")
            return {"prepaid": True}, "switch to online payment"
        return fix(chat_id, name, "prepaid", plan)

    @api.post("/chats/{chat_id}/fix/return")
    def fix_return(chat_id: str, name: str = Depends(staff)):
        return fix(chat_id, name, "return", lambda *_: ({"rto": "Return confirmed by the NDR desk"}, "return the parcel"))

    @api.post("/chats/{chat_id}/opt-out")
    def opt_out(chat_id: str, name: str = Depends(staff)):
        def do(db, chat, agent: Agent):
            _may_message(db, chat)
            _event(db, chat, "STAFF_FIX", f"{name}: opt the customer out")
            agent.opt_out(db, chat)
        return act(chat_id, name, do)

    return api


def _find(db: Session, chat_id: str) -> Conversation:
    if chat := db.get(Conversation, chat_id):
        return chat
    raise HTTPException(404, "Chat not found")


def _event(db: Session, chat: Conversation, event: str, detail: str) -> None:
    db.add(TimelineEvent(account=chat.account, awb=chat.awb, event=event, detail=detail[:500]))


def _may_message(db: Session, chat: Conversation) -> None:
    if is_blocked(db, chat):
        raise HTTPException(409, "This customer said STOP. Nobody may message them.")


def _booked_or_returned(db: Session, chat: Conversation) -> bool:
    return chat.resolved_at is not None and chat.ndr.status != "contacted"


def _give_back(db: Session, chat: Conversation) -> None:
    """The agent goes on. If staff wrote, our old question is no longer the last one, and a
    "yes" to theirs must not confirm the agent's old plan. So the agent starts afresh."""
    wrote = db.scalar(select(Message.id).where(
        Message.conversation_id == chat.id, Message.sender == "staff",
        Message.created_at >= chat.taken_at).limit(1))
    chat.taken_by = chat.taken_at = None
    if wrote and chat.asked != "agreed":
        chat.asked, chat.draft = None, {}
        if (chat.agreed or {}).get("line1") or (chat.agreed or {}).get("prepaid"):
            chat.asked, chat.draft = "ask_slot", {"wants_slot": True}


def _time(moment: datetime | None) -> str | None:
    return as_utc(moment).isoformat(timespec="seconds") if moment else None


def _summary(chat: Conversation, status: str, last: Message | None) -> dict:
    return {"id": chat.id, "name": chat.ndr.customer_name, "awb": chat.awb, "brand": chat.ndr.brand,
            "reason": chat.ndr.reason_code, "language": chat.language, "status": status,
            "practice": chat.is_test, "taken_by": chat.taken_by, "opted_out": chat.opted_out,
            "staff_reasons": chat.staff_reasons or [],
            "urgent": any(r["reason"] in URGENT for r in chat.staff_reasons or []), "waiting_since": _time(chat.needs_staff_since),
            "last": {"sender": last.sender, "text": last.text[:140], "at": _time(last.created_at)} if last else None}


def _details(db: Session, chat_id: str) -> dict:
    row = db.execute(select(Conversation, STATUS.label("status")).join(Ndr, Ndr.id == Conversation.ndr_pk)
                     .where(Conversation.id == chat_id).execution_options(populate_existing=True)).first()
    if not row:
        raise HTTPException(404, "Chat not found")
    chat, ndr = row[0], row[0].ndr
    messages = db.scalars(select(Message).where(Message.conversation_id == chat_id).order_by(Message.id)).all()
    now = datetime.now(IST)
    blocked = is_blocked(db, chat)
    return {
        **_summary(chat, row.status, messages[-1] if messages else None),
        "can_message": not blocked, "saving": chat.tms_state == PENDING,
        "can_fix": chat.tms_state != PENDING and (
            ndr.status == "contacted" or (chat.opted_out and not _booked_or_returned(db, chat))),
        "parcel": {"state": ndr.status, "phone": ndr.phone, "address": ndr.address,
                   "items": [str(i.get("name", "")) for i in ndr.items or []], "amount": ndr.cod_amount,
                   "payment": ndr.payment_mode, "remark": ndr.courier_remark, "attempt": ndr.attempt_no,
                   "failed_at": _time(ndr.attempted_at)},
        "messages": [{"id": m.id, "sender": m.sender, "text": m.text, "at": _time(m.created_at),
                      "understood": {k: v for k, v in (m.understood or {}).items() if v},
                      "read_as": read_as(m.understood), "ai_saw": m.masked_text, "wrong": m.wrong} for m in messages],
        "summary": summarize(chat, messages),
        "history": [e for e in parcel_history(db, chat) if not e["what"].startswith("Message from")],
        "open_slots": {d.isoformat(): open_slots(d, now) for d in open_days(now)},
    }


def _start_of(period: Period, now: datetime) -> datetime | None:
    """Indian days. A week is today and the 6 days before it."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return {"today": midnight, "week": midnight - timedelta(days=6)}.get(period)


def _wrong_reply(db: Session, message: Message, chat: Conversation) -> dict:
    """The reply and what came before it, ready to become a test chat. Private details stay hidden."""
    before = db.scalars(select(Message).where(
        Message.conversation_id == chat.id, Message.sender == "customer", Message.id < message.id)
        .order_by(Message.id)).all()
    # Messages to staff were never checked for private details, so they are left out
    turns = [m.masked_text or (m.text if m.understood else "[written to staff, hidden]") for m in before]
    return {"id": message.id, "chat": chat.id, "name": chat.ndr.customer_name, "reply": message.text,
            "customer": before[-1].text if before else None, **message.wrong,
            "test": {"reason": chat.ndr.reason_code, "lang": chat.language, "turns": turns,
                     "wrong_reply_to_turn": len(turns), "note": message.wrong["note"]}}


def _numbers(db: Session, practice: bool, usd_inr: float, start: datetime | None = None) -> dict:
    """Of the chats that began since `start`, with all their later results and costs."""
    messaged = select(Message.id).where(Message.conversation_id == Conversation.id).exists()
    query = select(Conversation, Ndr).join(Ndr, Ndr.id == Conversation.ndr_pk).where(messaged)
    spent = select(LlmCall.model, func.sum(LlmCall.input_tokens), func.sum(LlmCall.output_tokens)).join(
        Conversation, Conversation.id == LlmCall.conversation_id).group_by(LlmCall.model)
    if not practice:
        query, spent = (q.where(Conversation.is_test.is_(False)) for q in (query, spent))
    if start:
        since = start.astimezone(timezone.utc)  # as stored
        query, spent = (q.where(Conversation.created_at >= since) for q in (query, spent))
    chats = db.execute(query).all()
    rescued = [chat for chat, _ in chats if chat.rescued_at]
    resolved = [chat for chat, _ in chats if chat.resolved_at]
    minutes = [(as_utc(c.resolved_at) - as_utc(c.created_at)) / timedelta(minutes=1) for c in resolved]
    # All chats count, also the ones we did not rescue
    cost, unpriced = 0.0, []
    for model, tokens_in, tokens_out in db.execute(spent):
        if model in PRICES_INR:
            cost += (tokens_in * PRICES_INR[model][0] + tokens_out * PRICES_INR[model][1]) / 1e6
        elif model in PRICES:
            cost += (tokens_in * PRICES[model][0] + tokens_out * PRICES[model][1]) / 1e6 * usd_inr
        else:
            unpriced.append(model)
    by_reason: dict[str, list[int]] = {}
    for chat, ndr in chats:
        row = by_reason.setdefault(ndr.reason_code, [0, 0])
        row[0] += 1
        row[1] += bool(chat.rescued_at)
    return {
        "contacted": len(chats), "resolved": len(resolved), "rescued": len(rescued),
        "rescued_without_day": sum(1 for c in rescued if c.ndr.status != "rebooked"),
        "minutes_to_resolve": round(statistics.median(minutes), 1) if minutes else None,
        "ai_cost": round(cost, 2), "cost_per_rescue": round(cost / len(rescued), 2) if rescued else None,
        "unpriced_models": unpriced,
        "by_reason": [{"reason": r, "contacted": n, "rescued": k} for r, (n, k) in sorted(by_reason.items())],
    }
