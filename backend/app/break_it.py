"""The "Try to break it" page: a visitor makes the TMS misbehave in the middle of a booking and
sees how many bookings the TMS really has. Everything is real, our agent and the TMS sandbox,
except the fault, which we add between the two."""
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Literal

import httpx

from .accounts import Accounts
from .config import Settings
from .contact_rules import IST
from .decide import open_days
from .tms import Priority, TmsClient

Fault = Literal["lost_reply", "double_yes", "tms_down"]
TIMES_DOWN = 3


class Unreliable(httpx.BaseTransport):
    """Passes bookings to the TMS, but spoils some answers. Notes every attempt, without details."""

    def __init__(self, fault: Fault, inner: httpx.BaseTransport):
        self._fault, self._inner, self._lock = fault, inner, threading.Lock()
        self.attempts: list[dict] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        key = request.headers.get("Idempotency-Key")
        if not key:
            return self._inner.handle_request(request)  # only looking something up
        with self._lock:
            number = len(self.attempts) + 1
            note = {"request_number": key[:8], "result": ""}
            self.attempts.append(note)
        if self._fault == "tms_down" and number <= TIMES_DOWN:
            note["result"] = "The TMS was down. Nothing was saved."
            return httpx.Response(503, request=request)
        response = self._inner.handle_request(request)
        if self._fault == "lost_reply" and number == 1 and response.status_code < 500:
            response.close()
            note["result"] = "The TMS saved it, but we threw its answer away. Our app can't tell."
            raise httpx.ReadTimeout("thrown away", request=request)
        note["result"] = "The TMS answered: booked." if response.status_code < 400 \
            else f"The TMS answered with an error ({response.status_code})."
        return response


def run(fault: Fault, accounts: Accounts, settings: Settings, start_chat: Callable[[], tuple[str, str]],
        inner: httpx.BaseTransport | None = None) -> dict:
    """Plays one customer. `inner` is the real connection, or a pretend TMS in tests."""
    main, started = accounts.main, time.monotonic()
    chat_id, awb = start_chat()
    transport = Unreliable(fault, inner or httpx.HTTPTransport())
    # The same key, so the same request limit, but our spoiled connection
    client = TmsClient(settings.tms_api_key, settings.tms_base_url, transport=transport)
    try:
        agent = accounts.connect(client).agent
        agent.lock_for = main.agent.lock_for  # one message at a time, also if someone opens the chat
        now = datetime.now(IST)
        day = next(d for d in open_days(now) if d > now.date())
        said = [(f"{day:%A} evening please".capitalize(), agent.handle(chat_id, f"{day:%A} evening please"))]
        if fault == "double_yes":
            with ThreadPoolExecutor(2) as pool:
                replies = list(pool.map(lambda _: agent.handle(chat_id, "yes"), range(2)))
            replies.sort(key=lambda r: "Done!" not in " ".join(r))  # the one that booked it
            said += [("yes", r) for r in replies]
        else:
            said.append(("yes", agent.handle(chat_id, "yes")))
        parcel = main.client.get_shipment(awb, Priority.LIVE)
    finally:
        client.close()
    booked = parcel.get("next_attempt") or {}
    return {
        "chat": chat_id, "awb": awb, "seconds": round(time.monotonic() - started, 1),
        "talk": [{"customer": text, "agent": replies} for text, replies in said],
        "attempts": transport.attempts,
        # Counted in the TMS's own record, not in ours
        "bookings": sum("REATTEMPT" in _event_name(e).upper() for e in parcel.get("timeline") or []),
        "booked": {"date": booked.get("date"), "slot": booked.get("slot")} if booked else None,
    }


def _event_name(entry: dict | str) -> str:
    return str(entry.get("event") or entry.get("type") or "") if isinstance(entry, dict) else str(entry)
