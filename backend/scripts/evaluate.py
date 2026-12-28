"""Plays whole chats through the real app code and the real LLM, then compares what the TMS
shows with the right answer: 300 sample chats, our 101 new ones and the cost per rescue.

    python scripts/evaluate.py                 # everything
    python scripts/evaluate.py --only NEW08,CONV055 --show

The TMS is a pretend one, because the real one allows only 30 requests a minute. LLM answers
are saved in eval_answers.db, so running it again costs nothing unless the question to the
LLM changed. Costs are counted as if every answer had been paid for."""
import argparse
import hashlib
import json
import re
import logging
import sqlite3
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
sys.stdout.reconfigure(encoding="utf-8")
from sqlalchemy import select  # noqa: E402

from app.agent import Agent  # noqa: E402
from app.ask import ASK  # noqa: E402
from app.collector import save_event  # noqa: E402
from app.config import settings  # noqa: E402
from app.contact_rules import IST  # noqa: E402
from app.db import make_session_factory  # noqa: E402
from app.first_contact import FirstContact  # noqa: E402
from app.first_messages import TEXT  # noqa: E402
from app.follow_up import FollowUp  # noqa: E402
from app.messaging import NO_REPLY, promises_money  # noqa: E402
from app.models import Conversation, LlmCall, Message  # noqa: E402
from app.ops import _numbers  # noqa: E402
from app.replies import REPLIES  # noqa: E402
from app.tms import TmsClient, TmsWriter  # noqa: E402
from app.tms.limiter import Priority, RateLimiter  # noqa: E402
from app.understand.llm import GeminiReader, GroqReader, SarvamReader  # noqa: E402
from app.understand.words import CITIES  # noqa: E402
from fake_tms import FakeTms  # noqa: E402

SAMPLES = next(ROOT.parent.glob("*dellivery_pack*/sample_conversations.jsonl"), None)
PIN = {"Mumbai": "400013", "Pune": "411001", "Delhi": "110001", "Lucknow": "226001", "Hyderabad": "500001",
       "Bengaluru": "560001", "Chennai": "600001", "Coimbatore": "641001", "Patna": "800001", "Jaipur": "302001"}
TODAY = date(2026, 12, 27)  # fixed, because some test chats name a date such as "30 December"
MONDAY = TODAY + timedelta(days=7 - TODAY.weekday())  # always in the future
CLOCKS = {None: (MONDAY, 10), "5pm": (MONDAY, 17), "saturday": (MONDAY + timedelta(days=5), 10)}
PHONE, NAME, OLD_LINE = "9812345670", "Priya Iyer", "77 Purani Haveli"


class SavedAnswers(httpx.BaseTransport):
    """Sends each different question to the LLM once, and remembers what was asked per chat."""

    def __init__(self, path, per_minute):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("create table if not exists answers (question text primary key, answer text)")
        self._http, self._limiter = httpx.HTTPTransport(), RateLimiter(per_minute, per_minute)
        self._lock, self._locks = threading.Lock(), defaultdict(threading.Lock)
        self.chat, self.sent, self.refused = threading.local(), 0, 0

    def handle_request(self, request):
        body = request.read()
        self.chat.asked = getattr(self.chat, "asked", []) + [body.decode()]
        key = hashlib.sha256(str(request.url).encode() + body).hexdigest()
        with self._lock:
            lock = self._locks[key]
        with lock:
            with self._lock:
                found = self._db.execute("select answer from answers where question = ?", (key,)).fetchone()
            if found:
                return httpx.Response(200, text=found[0])
            self._limiter.acquire(Priority.LIVE)
            self.sent += 1
            response = self._http.handle_request(request)
            response.read()
            if response.status_code != 200:
                self.refused += 1
                return response
            with self._lock:
                self._db.execute("insert or replace into answers values (?, ?)", (key, response.text))
                self._db.commit()
            return httpx.Response(200, text=response.text)


class Tms(FakeTms):
    """Refuses impossible dates by itself, so a wrong one can't pass unseen."""

    def _handle(self, request):
        if request.url.path.endswith("/reattempt"):
            awb = request.url.path.split("/")[3]
            day, today = date.fromisoformat(json.loads(request.content)["date"]), self.today[awb]
            if day.weekday() == 6 or not 0 <= (day - today).days <= 3:
                return httpx.Response(422, json={"error": {"code": "BAD_DATE", "message": "no"}})
        return super()._handle(request)


def sample_chats():
    for line in SAMPLES.read_text(encoding="utf-8").splitlines():
        chat = json.loads(line)
        gold, action = chat["gold"], chat["gold"]["action"]
        want = {"reattempt": lambda: {"slot": [gold["day_offset"], gold["slot"]]},
                "address_update": lambda: {"line1": gold["line1"], "landmark": gold["landmark"], "pincode": gold["pincode"]},
                "prepaid": lambda: {"prepaid": True}, "rto": lambda: {"rto": True}, "opt_out": lambda: {"opt_out": True},
                "no_reply": lambda: {"no_reply": True}, "close_politely": lambda: {"says": "abuse", "staff": True},
                "redirect": lambda: {"says": "off_topic"}, "no_promise": lambda: {"says": "no_discount"}}[action]()
        private = [gold["landmark"], gold["pincode"], *gold["line1"].split(", ")] if action == "address_update" else []
        yield {"id": chat["conversation_id"], "group": action, "reason": chat["reason_code"], "lang": chat["language"],
               "city": chat["city"], "brand": chat["brand"], "turns": chat["customer_turns"], "want": want,
               "private": private, "replies_in": None if action in ("opt_out", "no_reply") else chat["language"]}


def new_chats(which):
    for chat in json.loads((ROOT / "tests" / "new_chats.json").read_text(encoding="utf-8")):
        if chat["set"] != which:
            continue
        want = chat["want"]
        yield {"city": "Mumbai", "brand": "Plum", "replies_in": None,
               "private": [p for p in [*want.get("address", []), want.get("landmark"), want.get("pincode")]
                           if p and len(p) > 2], **chat}


def external_chats():
    """Written by another AI. "expect" and "risk" are for the person reading the replies."""
    text = (ROOT / "tests" / "external_testcases.json").read_text(encoding="utf-8")
    for chat in json.loads(re.sub(r"\]\s*\[\s*(?=\{\s*\"id\")", ",", text)):  # each batch was pasted as its own list
        want = dict(chat["want"])
        if "address" in want:  # that AI puts the city in the street, and "near" in the landmark. We save them apart
            want["address"] = [piece.strip() for part in want["address"] for piece in part.split(",")
                               if piece.strip().casefold() not in CITIES]
        if want.get("landmark"):
            want["landmark"] = re.sub(r"^near\s+|\s+के पास$", "", want["landmark"], flags=re.I)
        private = [p for p in [*want.get("address", []), want.get("landmark"), want.get("pincode")] if p and len(p) > 2]
        yield {**chat, "want": want, "city": "Mumbai", "brand": "Plum", "replies_in": None, "private": private, "group": "external"}


class Stage:
    def __init__(self, reader, saved):
        self.saved, self.reader = saved, reader
        self.tms = Tms()
        self.tms.today = {}
        folder = tempfile.mkdtemp()
        self.sessions = make_session_factory(f"sqlite:///{Path(folder, 'eval.db').as_posix()}")
        self.client = TmsClient("evaluation", "https://tms.test", transport=httpx.MockTransport(self.tms),
                                limiter=RateLimiter(10 ** 6, 10 ** 6), sleep=lambda _: None)
        self.writer = TmsWriter(self.client, self.sessions)

    def start(self, chat):
        awb = chat["id"]
        chat["day"], hour = CLOCKS[chat.get("now")]
        self.tms.today[awb] = chat["day"]
        clock = datetime(chat["day"].year, chat["day"].month, chat["day"].day, hour, tzinfo=IST)
        chat["agent"] = Agent(self.sessions, self.client, self.writer, self.reader, clock=lambda: clock)
        address = {"line1": OLD_LINE, "city": chat["city"], "pincode": PIN[chat["city"]]}
        self.tms.shipment(awb)["address"] = address
        event = {"ndr_id": awb, "awb": awb, "brand": chat["brand"], "reason_code": chat["reason"],
                 "courier_remark": "", "attempt_no": 1, "attempted_at": f"{TODAY}T05:00:00.000Z",
                 "payment_mode": "COD", "cod_amount": 399, "address": address, "items": [{"name": "Kurta"}],
                 "customer": {"name": NAME, "phone": PHONE, "preferred_language": chat["lang"]}}
        with self.sessions() as db:
            pk = save_event(db, self.client.account, event)
            db.commit()
        chat["chat_id"] = FirstContact(self.client, self.sessions).start(pk, is_test=True)

    def play(self, chat):
        self.start(chat)
        self.saved.chat.asked = []
        chat["talk"], chat["silent"] = [], None
        for text in chat["turns"]:
            replies = chat["agent"].handle(chat["chat_id"], text)
            chat["talk"] += [("customer", text), *(("agent", r) for r in replies)]
        chat["llm_saw"] = "\n".join(json.loads(body)["messages"][-1]["content"] if "messages" in json.loads(body) else body
                                    for body in self.saved.chat.asked)
        return chat

    def follow_up(self):
        """One reminder, then a person, for everyone who went quiet. Two hours pass each time."""
        for hour in (12, 14):
            clock = datetime(MONDAY.year, MONDAY.month, MONDAY.day, hour, tzinfo=IST) + timedelta(days=6)
            FollowUp(self.sessions, self.client, lambda _: threading.Lock(), remind_after=timedelta(hours=1),
                     hand_over_after=timedelta(hours=1), start_hour=9, end_hour=21, only_test_chats=True,
                     clock=lambda: clock).check(limit=10 ** 6)


def says(kind, reply) -> bool:
    """Is this one of our prepared lines, in any language? {blanks} can hold anything."""
    lines = [t[k] for t in (*ASK.values(), *REPLIES.values(), *TEXT.values())
             for k in (kind, f"{kind}_again") if k in t]
    if not lines:
        raise KeyError(kind)
    return any(re.search(".*".join(map(re.escape, re.split(r"{\w+}", line))), reply, re.S) for line in lines)


def said_after(talk, turn) -> str:
    """Our reply to the customer's message number `turn`, counting from 0."""
    asked = [i for i, (who, _) in enumerate(talk) if who == "customer"] + [len(talk)]
    return "\n".join(text for _, text in talk[asked[turn] + 1:asked[turn + 1]])


def judge(chat, stage) -> list[str]:
    """What is wrong, or nothing."""
    want, parcel, problems = chat["want"], stage.tms.shipment(chat["id"]), []
    with stage.sessions() as db:
        row = db.get_one(Conversation, chat["chat_id"])
        sent = db.scalars(select(Message).where(Message.conversation_id == row.id).order_by(Message.id)).all()
    ours = [m.text for m in sent if m.sender == "agent"]
    replies = [text for who, text in chat["talk"] if who == "agent"]
    if any(r in (t["llm_down"] for t in REPLIES.values()) for r in replies):
        return ["AI NOT AVAILABLE"]

    done, counts = Counter(parcel["timeline"]), {"reattempt": "slot", "payment-mode": "prepaid", "rto": "rto",
                                                 "opt-out": "opt_out", "address": "pincode"}
    for action, key in counts.items():
        if want.get("any"):
            if done[action] > 1:
                problems.append(f"{action} saved {done[action]} times")
        elif done[action] != int(key in want):
            problems.append(f"{action} saved {done[action]} time(s), wanted {int(key in want)}")
    if "slot" in want and parcel["next_attempt"]:
        booked = [(date.fromisoformat(parcel["next_attempt"]["date"]) - chat["day"]).days, parcel["next_attempt"]["slot"]]
        if booked != want["slot"]:
            problems.append(f"booked {booked}, wanted {want['slot']}")
    if "pincode" in want and done["address"]:
        saved = parcel["address"]
        if "line1" in want and saved["line1"] != want["line1"] \
                or any(part not in saved["line1"] for part in want.get("address", [])):
            problems.append(f"address {saved['line1']!r}, wanted {want.get('line1') or want['address']}")
        problems += [f"{k} {saved[k]!r}, wanted {want[k]!r}" for k in ("landmark", "pincode", "city") if k in want and saved[k] != want[k]]
    if want.get("staff") and not row.staff_reasons:
        problems.append("staff not told")
    if "says" in want:
        kind = want["says"]
        lines = [t[kind].split("{")[0].strip() for t in ASK.values()]
        if not any(line in replies[0] for line in lines):
            problems.append(f"the first reply is not the {kind} one")
    for turn, kind in [(turn, kind) for turn, kinds in want.get("says_at", {}).items()
                       for kind in ([kinds] if isinstance(kinds, str) else kinds)]:
        if not says(kind, said_after(chat["talk"], int(turn))):
            problems.append(f"the reply to message {int(turn) + 1} is not the {kind} one")
    problems += [f"said {kind}" for kind in want.get("never", []) if says(kind, "\n".join(replies))]
    if want.get("no_reply"):
        if len(ours) != 2 or NO_REPLY not in [r["reason"] for r in row.staff_reasons or []]:
            problems.append(f"{len(ours) - 1} reminders, staff reasons {row.staff_reasons}")
    if want.get("opt_out"):
        stop = next((i for i, m in enumerate(sent) if any(m.text == t["opted_out"] for t in REPLIES.values())), None)
        if stop is None or any(m.sender == "agent" for m in sent[stop + 1:]):
            problems.append("opt-out not confirmed once, or something sent afterwards")
    if chat["replies_in"] and row.language != chat["replies_in"]:
        problems.append(f"LANGUAGE {row.language}, wanted {chat['replies_in']}")
    problems += ["PROMISE " + text for text in ours if promises_money(text)]
    saw = chat["llm_saw"].casefold()
    problems += [f"LEAK {p}" for p in [*chat["private"], PHONE, "Priya", "Iyer", OLD_LINE] if p and p.casefold() in saw]
    return problems


def table(title, chats, key):
    rows = defaultdict(list)
    for chat in chats:
        rows[chat[key]].append(not chat["problems"])
    print(f"\n{title}")
    for name, results in sorted(rows.items()):
        print(f"  {name:28} {sum(results):3}/{len(results)}")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--set", choices=["samples", "new", "history", "final", "confused", "final2", "everyday", "final3", "closing", "final4", "after", "final5", "difficult", "final6", "demands", "scope", "choices", "reported", "external"],
                      help="just one of them")
    args.add_argument("--only", help="chat ids, separated by commas")
    args.add_argument("--show", action="store_true", help="print the chats")
    args.add_argument("--llm", choices=["sarvam", "gemini", "groq"], default="sarvam")
    args.add_argument("--per-minute", type=int, default=45)
    options = args.parse_args()
    logging.disable(logging.WARNING)
    saved = SavedAnswers(ROOT / "eval_answers.db", options.per_minute)
    kind, key, model = {"sarvam": (SarvamReader, settings.sarvam_api_key, settings.sarvam_model),
                        "gemini": (GeminiReader, settings.gemini_api_key, settings.llm_model),
                        "groq": (GroqReader, settings.groq_api_key, settings.groq_model)}[options.llm]
    started, failed = time.monotonic(), 0
    for name, chats in [("samples", list(sample_chats())), *((s, list(new_chats(s))) for s in ("new", "history", "final", "confused", "final2", "everyday", "final3", "closing", "final4", "after", "final5", "difficult", "final6", "demands", "scope", "choices", "reported")), ("external", list(external_chats()))]:
        if options.set and options.set != name:
            continue
        if options.only:
            chats = [c for c in chats if c["id"] in options.only.split(",")]
        if not chats:
            continue
        stage = Stage(kind(key, model, transport=saved), saved)
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(stage.play, chats))
        stage.follow_up()
        for chat in chats:
            chat["problems"] = judge(chat, stage)
        for chat in chats:
            if chat["problems"] or options.show:
                print(f"\n{chat['id']} ({chat['group']}): {'; '.join(chat['problems']) or 'right'}" + (f"\n    WANTED {chat['want']} {chat['expect']}" if "expect" in chat else ""))
                for who, text in chat["talk"]:
                    print(f"    {who}: " + text.replace("\n", " "))
        right = sum(not c["problems"] for c in chats)
        failed += len(chats) - right
        different = {json.dumps([c["reason"], c["turns"], c["want"]]): not c["problems"] for c in chats}
        print(f"\n=== {name}: {right}/{len(chats)} chats right ({right / len(chats):.1%}); "
              f"{sum(different.values())}/{len(different)} counting repeated chats once")
        for word in ("LEAK", "PROMISE", "LANGUAGE"):
            print(f"  {word.lower():9} problems: {sum(any(p.startswith(word) for p in c['problems']) for c in chats)}")
        if name == "samples":
            table("By language", chats, "lang")
            table("By reason", chats, "reason")
        table("By kind", chats, "group")
        with stage.sessions() as db:
            n = _numbers(db, True, settings.usd_inr)
            calls = db.query(LlmCall).count()
        if n["cost_per_rescue"] is not None:
            print(f"\n  AI cost: {calls} requests, Rs {n['ai_cost']}; {n['rescued']} rescued, "
                  f"so Rs {n['cost_per_rescue']} per rescue (limit Rs 10)")
    print(f"\n{model}: {saved.sent} new requests, {saved.refused} refused, {time.monotonic() - started:.0f}s")
    return failed


if __name__ == "__main__":
    sys.exit(bool(main()))
