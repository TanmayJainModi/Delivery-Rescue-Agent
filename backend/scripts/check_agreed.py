"""Runs four made-up customers against the real TMS sandbox, from failed delivery to a saved
fix, and compares the chat with what the TMS shows. No LLM requests. About 1 minute.
The first reply to every TMS update is thrown away on purpose, to test lost replies."""
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
sys.stdout.reconfigure(encoding="utf-8")
from app.agent import Agent  # noqa: E402
from app.collector import save_event  # noqa: E402
from app.config import settings  # noqa: E402
from app.contact_rules import IST  # noqa: E402
from app.db import make_session_factory  # noqa: E402
from app.first_contact import FirstContact  # noqa: E402
from app.tms import Priority, TmsClient, TmsWriter  # noqa: E402
from test_agent import FakeReader  # noqa: E402
from test_understand import form  # noqa: E402


class LosesReplies(httpx.HTTPTransport):
    """The TMS saves the update, but we never hear back the first time."""
    seen: set = set()

    def handle_request(self, request):
        response = super().handle_request(request)
        key = request.headers.get("Idempotency-Key")
        if key and key not in self.seen and response.status_code < 500:
            self.seen.add(key)
            raise httpx.ReadTimeout("thrown away", request=request)
        return response


day = datetime.now(IST).date() + timedelta(days=1)
if day.weekday() == 6:
    day += timedelta(days=1)
SLOT = dict(day=day.strftime("%A").lower(), slot="evening")
ADDRESS = dict(address=["ADDRESS_1"], landmark="LANDMARK_1", pincode="PINCODE_1")
CHATS = [
    ("New address and slot", "ADDRESS_ISSUE", [
        ("302 shanti apt near SBI ATM 400013", form(intents=["fix_address", "new_slot"], **ADDRESS, **SLOT)),
        ("yes", None)], ["address", "slot"]),
    ("Address without a landmark", "ADDRESS_ISSUE", [
        ("302 shanti apt 400013", form(intents=["fix_address"], address=["ADDRESS_1"], pincode="PINCODE_1")),
        ("koi nahi", form(intents=["no"])), ("yes", None)], ["address"]),
    ("Online payment, then a slot", "COD_NOT_READY", [
        ("online", form(intents=["pay_online"])), ("yes", None),
        ("tomorrow evening", form(intents=["new_slot"], **SLOT)), ("yes", None)], ["prepaid", "slot"]),
    ("Return", "CUSTOMER_REFUSED", [
        ("take it back", form(intents=["return_parcel"])), ("yes", None)], ["rto"]),
]

folder = tempfile.mkdtemp()
sessions = make_session_factory(f"sqlite:///{Path(folder, 'check.db').as_posix()}")
client = TmsClient(settings.tms_api_key, settings.tms_base_url, transport=LosesReplies())
reader = FakeReader()
agent = Agent(sessions, client, TmsWriter(client, sessions), reader)
problems = 0
for name, reason, steps, wanted in CHATS:
    event = client.create_test_ndr(reason, "en", "Priya Iyer")
    with sessions() as db:
        pk = save_event(db, client.account, event)
        db.commit()
    chat = FirstContact(client, sessions).start(pk, is_test=True, priority=Priority.LIVE)
    print(f"\n== {name}")
    for text, understood in steps:
        reader.next = understood
        for reply in agent.handle(chat, text):
            print(f"  customer: {text}\n  agent: " + reply.replace("\n", "\n         "))
    parcel = client.get_shipment(event["awb"])
    steps_in_tms = [(e.get("event") or e.get("type"), e.get("detail") or "") for e in parcel.get("timeline", [])]
    print("  TMS:", parcel["status"], "|", parcel["payment_mode"], "|", parcel.get("next_attempt"), "|",
          parcel["address"].get("line1"), "|", [s[0] for s in steps_in_tms])
    booked = parcel.get("next_attempt") or {}
    right = {"slot": (booked.get("date"), booked.get("slot")) == (day.isoformat(), "evening"),
             "address": parcel["address"].get("line1", "").startswith("302"),
             "prepaid": parcel["payment_mode"] == "PREPAID_PENDING", "rto": parcel["status"].startswith("RTO")}
    saved_as = {"slot": "REATTEMPT", "address": "ADDRESS", "prepaid": "PAYMENT", "rto": "RTO"}
    for part in wanted:
        times = sum(saved_as[part] in str(s[0]).upper() for s in steps_in_tms)
        ok = right[part] and times == 1
        problems += not ok
        print(f"  {part}: {'right' if right[part] else 'WRONG'}, saved {times} time(s)")
print("\nALL GOOD" if not problems else f"\n{problems} PROBLEMS")
sys.exit(bool(problems))
