# Dellivery NDR Rescue

When a delivery fails, this agent messages the customer in their own language, agrees a fix, and saves it in Dellivery's parcel system (the TMS). It saves each fix once, and only after a clear yes.

It writes English, Hindi, Hinglish, Tamil and Tamil in English letters. Customers can change the day or address, pay online instead of cash, return the parcel, or stop all messages. Staff see every chat and can take over at any time.

## What it does and doesn't do

| The customer wants | The agent |
|---|---|
| Another day or time | Books it: today to 3 days ahead, no Sundays, morning, afternoon or evening |
| A new or corrected address | Checks the pincode and city, then saves it |
| To pay online instead of cash | Switches the payment and sends the link |
| To return the parcel | Asks for a yes, then books the return |
| To know the order, amount, address, parcel number or why it failed | Answers from the parcel's own details |
| No more messages | Stops at once, for good |
| A discount, refund or free delivery | Says no. It never promises money |
| Anything else, such as another product, a bill or collecting it themselves | Says it can't do that, tells staff and books nothing |

## Try it

Live site: **https://delivery-rescue-agent-production.up.railway.app**

| Page | What to do there |
|---|---|
| `/practice` | Play the customer. Each chat uses a new practice parcel in the TMS sandbox |
| Any practice chat | Press "Don't reply, and get a voice call", then talk to the agent. Needs a microphone. The button shows only when `VOICE_CALLS=true` is set |
| `/break` | Lose a TMS reply, say yes twice, or take the TMS down, then count the bookings |
| `/ops` | The staff dashboard. The password is "PASSWORD" |

No real customer is ever contacted.

## How it works

```mermaid
flowchart LR
    C[Customer writes] --> S{Asks us to stop?}
    S -- yes --> X[Block, tell the TMS, stay silent]
    S -- no --> M[Hide private details]
    M --> L[AI fills in a form]
    L --> D[Our code checks the facts<br>and picks a prepared reply]
    D -- something is missing --> C
    D -- plan complete --> P[Repeat the whole plan]
    P -- clear yes --> T[Save in the TMS<br>with one request number]
    T --> R[Done!]
    D -- needs a person --> O[Staff dashboard]
```

- **The AI only reads.** It never writes to a customer and can't book or promise anything.
- **Private details stay with us.** Phone numbers and addresses become labels such as `[ADDRESS_1]` before the AI sees a message. This works by rules, so an oddly written address can still slip through.
- **No double booking.** The decision is stored before we call the TMS, and every retry carries the same request number. This also holds after a crash or a lost reply.
- **"Done!" means done.** It is sent only after the TMS confirms.
- **A clear yes means a yes to the plan on screen.** "Evening" or "ok bye" is not a yes. If the customer gives two choices, the agent asks which one. If the AI couldn't read a message, the agent shows the plan again.
- **The address is only for the customer.** Someone who says they are a relative or from another team is not shown it.
- **The agent knows when to stop asking.** If a question gets no useful answer twice, a person takes over.

## Voice calls

If a customer doesn't answer the one reminder, the chat goes to staff and their open chat page rings once. The call uses the **same agent and the same rules** as the chat, and every word also appears in the chat.

- It first asks "Am I speaking with Ananya?" and says nothing about the order until they confirm.
- It never asks for an address aloud, because sound can't be hidden like text. It asks them to type it in the chat.
- It works in English, Hindi and Tamil. We tested it with recorded speech, not yet with real callers.
- It is off by default. Set `VOICE_CALLS=true` and `SARVAM_API_KEY` to switch it on. It rings in the browser; it is not a phone call.

## Results

| Test | First run | Now |
|---|---|---|
| The client's 300 sample chats | 299 | **300** |
| 50 chats written by a different AI | 37 | **48** |
| 79 chats we wrote but kept unseen until our fixes were done | 75 | **79** |

The 300 sample chats were last run on 28 December 2026. The other two were run again on 29 December, after small fixes to our own code.

- In the latest runs, no reply promised money and no private detail reached the AI.
- When the app was killed in the middle of a booking, the parcel was still booked only once.
- All 778 automated tests pass.
- The AI costs about Rs 0.13 per rescued parcel. The client's limit is Rs 10.

Details: [test results](docs/test_results.md) and [mistakes we found and fixed](docs/to_fix.md).

## Run it yourself

You need Python 3.14, Node 22 and Docker.

```bash
cp .env.example .env        # then add a TMS key and at least one AI key
docker compose up -d        # the database

cd frontend && npm ci && npm run build && cd ..

python -m venv .venv
.venv/Scripts/activate      # on Mac or Linux: source .venv/bin/activate
cd backend
pip install -r requirements.txt
uvicorn app.asgi:app        # open http://127.0.0.1:8000
```

Set `OPS_PASSWORD` to switch on the dashboard. Get a TMS sandbox key with `POST /v1/sandbox/tenants` on the sandbox address.

Run the automated tests from `backend` with `pytest`. They use a pretend TMS and a pretend AI, so they need no keys. The chat tests in `scripts/evaluate.py` use the real AI. Its 300 sample chats come from the client's pack, which is not in this repo.

## Put it online

The `Dockerfile` builds the website and runs everything as one service. Add a PostgreSQL database and set the variables from `.env.example`.

**Run exactly one copy.** The order of messages in a chat and the TMS limit of 30 requests a minute are tracked in memory.

## For automated tests

```
POST /api/eval/conversations
     {"awb": "...", "tms_api_key": "..."}

POST /api/eval/conversations/{conversation_id}/messages
     {"text": "kal shaam ko bhej do"}
```

A reply is returned only after every TMS update it needs has finished. Updates use the TMS key from the request.

## Where things are

| Folder | What it holds |
|---|---|
| `backend/app/understand` | Finding STOP, hiding private details, reading the message with AI |
| `backend/app/decide.py` | The rules that choose what happens next |
| `backend/app/voice.py`, `frontend/src/Call.tsx` | Voice calls |
| `backend/app/tms` | Talking to the TMS: limits, retries, saving once |
| `backend/app/ops.py`, `frontend/src/ops` | The staff dashboard |
| `backend/tests`, `backend/scripts` | Automated tests and chat tests |

More to read: [architecture](ARCHITECTURE.md), [discovery notes](docs/discovery.md), [every reply rule](docs/message_rules.md), [decisions and known gaps](docs/decisions_and_gaps.md).
