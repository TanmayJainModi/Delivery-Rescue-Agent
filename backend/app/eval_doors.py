"""The two addresses the graders' program uses. The format is fixed by the brief: keep it
exactly. Off unless EVAL_DOORS=true. Behind them is the same agent customers talk to."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .accounts import Account, Accounts
from .collector import save_event
from .config import Settings
from .models import Conversation, Message, Ndr
from .save_plan import PENDING
from .tms import Priority, TmsAuthError, TmsClient, TmsError, TmsRejected, account_id


class Start(BaseModel):
    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: str = Field(min_length=1, max_length=300, pattern=r"^[!-~]+$", repr=False)


class CustomerMessage(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def create_eval_api(sessions: sessionmaker, accounts: Accounts, settings: Settings) -> APIRouter:
    api = APIRouter(prefix="/api/eval/conversations")

    @api.post("")
    def start(body: Start):
        try:
            account, events = _open(body)
            if not events:
                raise HTTPException(404, "No failed delivery found for this awb")
            newest = max(events, key=lambda e: str(e.get("attempted_at")))
            # Two starts for one parcel must not begin two chats
            with account.agent.lock_for(f"start {account.client.account} {body.awb}"):
                ndr_pk = _prepare(sessions, account, newest)
                account.first_contact.start(ndr_pk, is_test=True, priority=Priority.LIVE, no_reminders=True)
        except TmsAuthError as exc:
            raise HTTPException(401, "The TMS refused this tms_api_key") from exc
        except TmsRejected as exc:
            raise HTTPException(404, "No failed delivery found for this awb") from exc
        except TmsError as exc:
            raise HTTPException(503, "The TMS is not answering. Please try again.") from exc
        except ValueError as exc:
            raise HTTPException(502, "The TMS sent a damaged record") from exc
        with sessions() as db:
            chat_id = db.scalar(select(Conversation.id).where(Conversation.ndr_pk == ndr_pk))
            if not chat_id:
                raise HTTPException(409, "This parcel has no open failed delivery any more")
            sent = db.scalars(select(Message.text).where(Message.conversation_id == chat_id)
                              .order_by(Message.id)).all()
        return {"conversation_id": chat_id, "messages": [{"text": text} for text in sent]}

    def _open(body: Start) -> tuple[Account, list[dict]]:
        """Finds which TMS knows this key, and the parcel's failed deliveries there."""
        known = accounts.get(account_id(body.tms_api_key))
        if known:
            return known, known.client.get_ndrs_for(body.awb)
        places = list(dict.fromkeys(url for url in (settings.eval_tms_url, settings.tms_base_url) if url))
        for url in places:
            client = TmsClient(body.tms_api_key, url)
            try:
                events = client.get_ndrs_for(body.awb)
            except TmsAuthError:
                client.close()
                if url == places[-1]:
                    raise
            except Exception:
                client.close()
                raise
            else:
                return accounts.add(accounts.connect(client)), events
        raise TmsAuthError("No TMS address is set")

    @api.post("/{conversation_id}/messages")
    def customer_writes(conversation_id: str, body: CustomerMessage):
        with sessions() as db:
            chat = db.get(Conversation, conversation_id)
            if not chat or not _is_ours(chat):
                raise HTTPException(404, "Conversation not found")
            account = accounts.get(chat.account)
        if not account:
            raise HTTPException(409, "Our app restarted and no longer has the TMS key. Start the conversation again.")
        # Returns only when everything is done, including the TMS update
        return {"messages": [{"text": reply} for reply in account.agent.handle(conversation_id, body.text)]}

    return api


def _is_ours(chat: Conversation) -> bool:
    return chat.is_test and bool(chat.no_reminders)


def _prepare(sessions: sessionmaker, account: Account, event: dict) -> int:
    """The failed delivery to start a chat for. Asking twice gives the same chat, unless the
    customer already wrote in it: then it is a new test, which must not see the old answers."""
    name = account.client.account
    with sessions() as db:
        last = db.scalar(select(Conversation).where(
            Conversation.account == name, Conversation.awb == event.get("awb"))
            .order_by(Conversation.created_at.desc()).limit(1))
        if last and _is_ours(last) and (last.tms_state == PENDING or not _has_answers(db, last)):
            return last.ndr_pk
        if last:
            copies = db.scalar(select(func.count()).select_from(Ndr).where(
                Ndr.account == name, Ndr.awb == event.get("awb")))
            event = {**event, "ndr_id": f"{event.get('ndr_id')}#{copies + 1}"}
        ndr_pk = save_event(db, name, event)
        # Not "new", so the background worker can't start it as a real customer's chat
        db.get_one(Ndr, ndr_pk).status = "test"
        db.commit()
        return ndr_pk


def _has_answers(db: Session, chat: Conversation) -> bool:
    return db.scalar(select(Message.id).where(
        Message.conversation_id == chat.id, Message.sender == "customer").limit(1)) is not None
