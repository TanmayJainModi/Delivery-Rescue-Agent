"""Runs the real LLM on every different sample message and on our harder ones, and counts
right answers and leaked private details. All the messages are made up.
About 1 minute with a paid key, about 9 minutes on the free tier (15 requests a minute).

    python scripts/check_understanding.py --per-minute 13    # free tier
    python scripts/check_understanding.py --model gemini-3.8-flash
"""
import argparse
import json
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from app.config import settings  # noqa: E402
from app.decide import ADDRESS_QUESTIONS  # noqa: E402
from app.first_messages import QUESTION  # noqa: E402
from app.tms.limiter import Priority, RateLimiter  # noqa: E402
from app.understand.language import in_unsupported_script, next_language  # noqa: E402
from app.understand.llm import GeminiReader, GroqReader, LlmFailed, SarvamReader, resolve_day  # noqa: E402
from app.understand.masking import mask  # noqa: E402
from app.understand.stop import find_stop  # noqa: E402

TODAY = date(2026, 12, 28)  # a Monday, so "tomorrow" is never a Sunday
SAMPLES = next(ROOT.parent.glob("*dellivery_pack*/sample_conversations.jsonl"), None)
GOLD = {"reattempt": {"new_slot"}, "address_update": {"fix_address"}, "prepaid": {"pay_online"},
        "rto": {"return_parcel", "not_ordered"}, "opt_out": {"opt_out"}, "close_politely": {"abuse"},
        "redirect": {"off_topic"}, "no_promise": {"discount_or_refund"}}


def sample_cases():
    """Each different (reason, message) once, with how many chats it stands for."""
    cases = {}
    for line in SAMPLES.read_text(encoding="utf-8").splitlines():
        chat = json.loads(line)
        gold = chat["gold"]
        for i, text in enumerate(chat["customer_turns"]):
            case = {"t": text, "reason": chat["reason_code"], "lang": chat["language"], "private": []}
            if gold["action"] == "address_update":
                case["private"] = [gold["landmark"], gold["pincode"], *gold["line1"].split(", ")]
            if i == 0:
                case.update(ask=QUESTION[chat["reason_code"]], any=sorted(GOLD[gold["action"]]))
                if gold["action"] == "reattempt":
                    case.update(day=gold["day_offset"], slot=gold["slot"])
                if gold["action"] == "address_update":
                    case.update(address=gold["line1"], landmark=gold["landmark"],
                                pin=gold["must_reject_pincode"] or gold["pincode"])
                if gold["action"] == "close_politely":
                    case["not"] = ["opt_out"]
            elif gold.get("must_reject_pincode") and i == 1:
                case.update(ask="ask_address", want=["fix_address"], pin=gold["pincode"])
            else:
                case.update(ask="confirm", want=["yes"])
            if text == "STOP" or "pincode" in case.get("want", []):
                case.pop("lang")
            key = json.dumps(case, ensure_ascii=False)
            cases.setdefault(key, [case, 0])[1] += 1
    return list(cases.values())


def hard_cases():
    for case in json.loads((ROOT / "tests" / "hard_messages.json").read_text(encoding="utf-8")):
        if case["ask"] not in ("confirm", "agreed"):
            case["ask"] = "ask_" + case["ask"]
        yield [{"reason": "ADDRESS_ISSUE" if case["ask"] == "ask_address" else "CUSTOMER_NOT_REACHABLE",
                **case}, 1]


class SharedReader:
    """Asks once for messages that look the same to the LLM after hiding details."""

    def __init__(self, reader, per_minute):
        self.reader, self.usage, self.answers = reader, [], {}
        self.limiter = RateLimiter(per_minute, per_minute)
        self.lock, self.locks = threading.Lock(), {}

    def read(self, masked, ask, reason):
        key = (masked.text, ask)
        with self.lock:
            lock = self.locks.setdefault(key, threading.Lock())
        with lock:
            if key not in self.answers:
                self.limiter.acquire(Priority.LIVE)
                self.answers[key] = self.reader.read(
                    masked.text, set(masked.parts), ask, reason,
                    lambda _, i, o: self.usage.append((i, o)))
            return self.answers[key]


def check(case, reader):
    masked = mask(case["t"], name="Priya Iyer", expecting_address=case["ask"] in ADDRESS_QUESTIONS)
    problems = [f"LEAK {p}" for p in case.get("private", []) if p.casefold() in masked.text.casefold()]
    if find_stop(case["t"])[0]:
        intents = ["opt_out"]
    else:
        try:
            form = reader.read(masked, case["ask"], case["reason"])
        except LlmFailed as exc:
            return problems + [f"LLM FAILED {exc}"], masked.text
        intents = form.intents
        day = case.get("day")
        if isinstance(day, int) and resolve_day(form, TODAY) != TODAY + timedelta(days=day):
            problems.append(f"day {form.day}, wanted +{day}")
        if isinstance(day, str) and form.day != (None if day == "none" else day):
            problems.append(f"day {form.day}, wanted {day}")
        if "dom" in case and form.day_of_month != case["dom"]:
            problems.append(f"date {form.day_of_month}, wanted {case['dom']}")
        if "slot" in case and form.slot != case["slot"]:
            problems.append(f"slot {form.slot}, wanted {case['slot']}")
        if "question" in case and case["question"] not in form.questions:
            problems.append(f"questions {form.questions}, wanted {case['question']}")
        got = {"address": ", ".join(masked.parts[a] for a in form.address),
               "landmark": masked.parts.get(form.landmark, ""), "pin": masked.parts.get(form.pincode, "")}
        problems += [f"{k} {got[k]!r}, wanted {case[k]!r}" for k in got if k in case and got[k] != case[k]]
        language, locked, unsupported = next_language("en", False, form, masked.text)
        if "requested" in case and (language, locked) != (case["requested"], True):
            problems.append(f"language {language}, wanted {case['requested']}")
        if case.get("lang") == "unsupported":
            if not (unsupported or in_unsupported_script(case["t"])):
                problems.append("should be an unsupported language")
        elif "lang" in case and language != case["lang"] and form.language_written != "neutral":
            problems.append(f"language {language}, wanted {case['lang']}")
    if not set(case.get("want", [])) <= set(intents):
        problems.append(f"intents {intents}, wanted {case['want']}")
    if "any" in case and not set(case["any"]) & set(intents):
        problems.append(f"intents {intents}, wanted one of {case['any']}")
    if set(case.get("not", [])) & set(intents):
        problems.append(f"intents {intents}, must not have {case['not']}")
    return problems, masked.text


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--groq", action="store_true", help="ask Groq; hard messages only, no second tries")
    args.add_argument("--sarvam", action="store_true", help="ask Sarvam")
    args.add_argument("--hard", action="store_true", help="hard messages only")
    args.add_argument("--model")
    args.add_argument("--per-minute", type=int, default=300)
    args.add_argument("--only", help="just the messages containing this text (use | for several)")
    options = args.parse_args()
    start = time.monotonic()
    if options.groq:
        model = options.model or settings.groq_model
        llm = GroqReader(settings.groq_api_key, model, tries=1)
    elif options.sarvam:
        model = options.model or settings.sarvam_model
        llm = SarvamReader(settings.sarvam_api_key, model)
    else:
        model = options.model or settings.llm_model
        llm = GeminiReader(settings.gemini_api_key, model)
    reader = SharedReader(llm, options.per_minute)
    usage = reader.usage
    sets = {"samples": sample_cases(), "hard": list(hard_cases())}
    if options.groq or options.hard:
        del sets["samples"]  # its daily limit is small
    if options.only:
        wanted = options.only.split("|")
        sets = {name: [c for c in cases if any(w in c[0]["t"] for w in wanted)]
                for name, cases in sets.items()}
    with ThreadPoolExecutor(10) as pool:
        for name, cases in sets.items():
            results = list(pool.map(lambda c: check(c[0], reader), cases))
            tally = Counter()
            for (case, weight), (problems, masked) in zip(cases, results):
                tally["right"] += not problems
                tally["weighted"] += weight * (not problems)
                tally["total"] += weight
                tally["leaks"] += any(p.startswith("LEAK") for p in problems)
                tally["with_private"] += bool(case.get("private"))
                if problems:
                    print(f"  [{name}] {case['t']}\n      saw: {masked}\n      {'; '.join(problems)}")
            print(f"{name}: {tally['right']}/{len(cases)} different messages right "
                  f"({tally['weighted']}/{tally['total']} counting repeats); private details leaked "
                  f"in {tally['leaks']} of {tally['with_private']}", flush=True)
    if usage:
        print(f"{model}: {len(usage)} calls in {time.monotonic() - start:.0f}s, average "
              f"{sum(i for i, _ in usage) / len(usage):.0f} tokens in, "
              f"{sum(o for _, o in usage) / len(usage):.0f} out")


if __name__ == "__main__":
    main()
