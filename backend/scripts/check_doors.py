"""Plays the graders: four customers, four languages, at the same time, through the test doors.
Real TMS sandbox (with a new key of its own) and the real LLM, about 6 requests. The first
reply to every TMS update is thrown away. Add an address to test a running app instead:
    python scripts/check_doors.py https://our-app.example.com"""
import logging
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
from fastapi.testclient import TestClient  # noqa: E402

import app.eval_doors as doors  # noqa: E402
from app.config import Settings  # noqa: E402
from app.contact_rules import IST  # noqa: E402
from app.main import create_app  # noqa: E402
from app.tms import TmsClient  # noqa: E402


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
word = "kal"
if day.weekday() == 6:
    day, word = day + timedelta(days=1), "parso"
CUSTOMERS = [
    ("Hinglish, new slot", "CUSTOMER_NOT_REACHABLE", "hinglish", [f"{word} shaam ko bhej do", "haan"],
     lambda p: p["next_attempt"] == {"date": day.isoformat(), "slot": "evening"}, "REATTEMPT"),
    ("Hindi, new address", "ADDRESS_ISSUE", "hi", ["302 शांति अपार्टमेंट, SBI ATM के पास, 411021", "हाँ"],
     lambda p: p["address"]["pincode"] == "411021" and p["address"]["line1"].startswith("302"), "ADDRESS"),
    ("Tamil, return", "CUSTOMER_REFUSED", "ta", ["எனக்கு வேண்டாம், திருப்பி அனுப்புங்கள்", "ஆம்"],
     lambda p: p["status"].startswith("RTO"), "RTO"),
    ("English, online payment, then STOP", "COD_NOT_READY", "en", ["I'll pay online", "yes", "STOP", "hello?"],
     lambda p: p["payment_mode"].startswith("PREPAID") and p["opted_out"], "PAYMENT"),
]
logging.getLogger("httpx").setLevel(logging.WARNING)
settings = Settings()
# Print nothing about the key: it is a login
key = httpx.post(f"{settings.eval_tms_url}/v1/sandbox/tenants", json={"name": "door check"},
                 timeout=30).raise_for_status().json()["api_key"]
tms = TmsClient(key, settings.eval_tms_url)
if len(sys.argv) > 1:
    web = httpx.Client(base_url=sys.argv[1], timeout=120)
else:
    doors.TmsClient = lambda k, url: TmsClient(k, url, transport=LosesReplies())
    database = f"sqlite:///{Path(tempfile.mkdtemp(), 'check.db').as_posix()}"
    web = TestClient(create_app(Settings(eval_doors=True, database_url=database)))
    logging.getLogger().setLevel(logging.WARNING)


def play(customer):
    name, reason, language, says, right, action = customer
    awb = tms.create_test_ndr(reason, language, "Priya Iyer")["awb"]
    lines, slowest = [f"\n== {name}"], 0.0
    chat = web.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key}).raise_for_status().json()
    lines += ["agent: " + m["text"] for m in chat["messages"]]
    for text in says:
        started = time.monotonic()
        answer = web.post(f"/api/eval/conversations/{chat['conversation_id']}/messages", json={"text": text})
        took = time.monotonic() - started
        slowest = max(slowest, took)
        lines += [f"customer: {text}   ({took:.1f}s)"] + ["agent: " + m["text"] for m in answer.raise_for_status().json()["messages"]]
    parcel = tms.get_shipment(awb)  # straight away, like the graders
    times = sum(action in str(e.get("event") or e.get("type")).upper() for e in parcel["timeline"])
    ok = bool(right(parcel)) and times == 1
    print("\n".join([*lines, f"--> {'right' if ok else 'WRONG'}, saved {times} time(s), slowest answer {slowest:.1f}s"]))
    return ok


with ThreadPoolExecutor(4) as pool:
    results = list(pool.map(play, CUSTOMERS))
print("\nALL GOOD" if all(results) else f"\n{results.count(False)} PROBLEMS")
sys.exit(not all(results))
