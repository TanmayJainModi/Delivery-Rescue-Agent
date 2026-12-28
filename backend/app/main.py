"""The web app. Run ONE process: uvicorn app.asgi:app"""
import logging
import mimetypes
import threading
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from .accounts import Accounts
from .collector import Collector, save_event
from .config import Settings, settings as default_settings
from .db import make_session_factory
from . import break_it
from .eval_doors import create_eval_api
from .follow_up import FollowUp
from .history import parcel_history
from .models import Conversation, Message, as_utc
from .ops import create_ops_api
from .tms import Priority, TmsClient, TmsError
from .understand.llm import BackupReader, GeminiReader, make_reader
from .voice import VoiceCalls, is_ringing, ring
from .whatsapp import WhatsApp

# Some Windows setups label .js files as plain text, and browsers then refuse to run them.
mimetypes.add_type("text/javascript", ".js")

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class NewMessage(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class NewTestChat(BaseModel):
    reason_code: str = Field(max_length=60)
    language: str | None = Field(default=None, max_length=20)
    customer_name: str = Field(default="Priya Iyer", max_length=100)


class BreakIt(BaseModel):
    fault: break_it.Fault


def create_app(settings: Settings = default_settings, client: TmsClient | None = None,
               reader: GeminiReader | BackupReader | None = None,
               break_transport=None, whatsapp_transport=None, speech_transport=None) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sessions = make_session_factory(settings.database_url)
    client = client or TmsClient(settings.tms_api_key, settings.tms_base_url)
    accounts = Accounts(sessions, reader or make_reader(settings), settings, client)
    agent, first_contact = accounts.main.agent, accounts.main.first_contact
    voice_on = settings.voice_calls and bool(settings.sarvam_api_key)
    follow_up = FollowUp(
        sessions, client, agent.lock_for, remind_after=timedelta(minutes=settings.remind_after_minutes),
        hand_over_after=timedelta(minutes=settings.hand_over_after_minutes),
        start_hour=settings.message_start_hour, end_hour=settings.message_end_hour,
        only_test_chats=not settings.run_workers, ring=ring if voice_on else None)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        stop = threading.Event()
        threading.Thread(target=accounts.retry_writes, args=(stop,), daemon=True).start()
        threading.Thread(target=follow_up.run, args=(stop,), daemon=True).start()
        if settings.run_workers:
            collector = Collector(client, sessions, timedelta(minutes=settings.full_sync_minutes))
            threading.Thread(target=collector.run, args=(stop, settings.poll_seconds),
                             daemon=True).start()
            threading.Thread(target=first_contact.run, daemon=True, args=(
                stop, settings.message_start_hour, settings.message_end_hour)).start()
        if app.state.whatsapp:
            threading.Thread(target=app.state.whatsapp.run, args=(stop,), daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)
    app.state.whatsapp = None

    @app.get("/api/health")
    def health():
        return {"ok": True}

    # ---- the customer's chat; the random id in the link is their pass ----

    @app.get("/api/chat/{conversation_id}")
    def read_chat(conversation_id: str):
        with sessions() as db:
            conversation = _find(db, conversation_id)
            messages = db.scalars(select(Message).order_by(Message.id)
                                  .where(Message.conversation_id == conversation_id))
            return {"brand": conversation.ndr.brand, "language": conversation.language,
                    "demo": settings.demo_page, "voice": voice_on,
                    "ringing": voice_on and is_ringing(conversation),
                    "messages": [_show(m, settings.demo_page) for m in messages]}

    @app.post("/api/chat/{conversation_id}/messages", status_code=201)
    def customer_writes(conversation_id: str, body: NewMessage):
        with sessions() as db:
            account = accounts.get(_find(db, conversation_id).account)
        if not account:
            raise HTTPException(409, "This test chat has ended. Please start it again.")
        return {"messages": [{"text": reply} for reply in account.agent.handle(conversation_id, body.text)]}

    app.include_router(create_ops_api(sessions, accounts, settings))
    if voice_on:
        app.include_router(VoiceCalls(sessions, accounts, settings, speech_transport).api())
    if settings.eval_doors:
        app.include_router(create_eval_api(sessions, accounts, settings))

    # ---- practice pages: start test chats and try to break one. Off unless DEMO_PAGE=true ----

    if settings.demo_page:
        # There is no public list of chats: visitors may type real addresses into them
        @app.get("/api/demo/chats/{conversation_id}/history")
        def history(conversation_id: str):
            with sessions() as db:
                return parcel_history(db, _find(db, conversation_id))

        @app.post("/api/demo/chats", status_code=201)
        def start_test_chat(body: NewTestChat):
            return {"id": start(body)[0]}

        def start(body: NewTestChat) -> tuple[str, str]:
            try:
                event = client.create_test_ndr(body.reason_code, body.language,
                                               body.customer_name.strip() or "Priya Iyer")
                with sessions() as db:
                    ndr_pk = save_event(db, client.account, event)
                    db.commit()
                chat_id = first_contact.start(ndr_pk, is_test=True, priority=Priority.LIVE)
            except TmsError as exc:
                raise HTTPException(502, "The TMS is not answering. Please try again.") from exc
            return chat_id, event["awb"]

        if settings.twilio_account_sid and settings.twilio_auth_token:
            app.state.whatsapp = WhatsApp(sessions, accounts, settings, lambda: start(NewTestChat(
                reason_code="CUSTOMER_NOT_REACHABLE", language="en"))[0], whatsapp_transport)
            app.include_router(app.state.whatsapp.api())

        breaking = threading.Lock()

        @app.post("/api/demo/break")
        def try_to_break_it(body: BreakIt):
            if not breaking.acquire(blocking=False):
                raise HTTPException(409, "Someone else is running this right now. Please try again in a few seconds.")
            try:
                return break_it.run(body.fault, accounts, settings, lambda: start(NewTestChat(
                    reason_code="CUSTOMER_NOT_REACHABLE", language="en")), break_transport)
            except TmsError as exc:
                raise HTTPException(502, "The real TMS is not answering right now. Please try again.") from exc
            finally:
                breaking.release()

    if FRONTEND.is_dir():
        app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"))

        @app.get("/")
        @app.get("/practice")
        @app.get("/break")
        @app.get("/chat/{conversation_id}")
        @app.get("/ops")
        @app.get("/ops/{conversation_id}")
        def page(conversation_id: str = ""):
            return FileResponse(FRONTEND / "index.html")

    return app


def _find(db, conversation_id: str) -> Conversation:
    if conversation := db.get(Conversation, conversation_id):
        return conversation
    raise HTTPException(404, "Chat not found")


def _show(message: Message, show_thinking: bool) -> dict:
    shown = {"id": message.id, "sender": message.sender, "text": message.text,
            "at": as_utc(message.created_at).isoformat(timespec="seconds")}
    if show_thinking and message.understood:  # demo page only
        shown["llm_saw"] = message.masked_text
        shown["understood"] = {k: v for k, v in message.understood.items() if v}
    return shown
