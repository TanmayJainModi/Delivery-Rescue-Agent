# Architecture

One Python service (FastAPI) serves the website, the API and the background work. PostgreSQL stores everything. It runs on Railway from the `Dockerfile`.

```mermaid
flowchart TB
    TMS[(Dellivery TMS)]
    subgraph App[One service]
        COL[Collector<br>finds failed deliveries]
        FIRST[First contact<br>message by failure reason]
        AGENT[Agent]
        FOLLOW[Follow-up<br>one reminder, then a person]
        WRITER[TMS writer<br>saves each fix once]
        OPS[Staff dashboard API]
    end
    DB[(PostgreSQL)]
    AI[AI: Sarvam, then Gemini, then Groq]
    WEB[Web chat] <--> AGENT
    EVAL[Test addresses /api/eval] <--> AGENT
    STAFF[Staff] <--> OPS
    TMS --> COL --> FIRST --> WEB
    FOLLOW --> WEB
    AGENT -- private details hidden --> AI
    AGENT --> WRITER --> TMS
    App <--> DB
```

## What happens to one message

1. **STOP check.** Our own code looks for an opt-out before anything else (`understand/stop.py`).
2. **Hide private details.** Names, phone numbers and addresses become labels such as `[ADDRESS_1]` (`understand/masking.py`).
3. **Read.** The AI fills in a fixed form: what the customer wants, which day, which label is the address (`understand/llm.py`). Labels that don't exist are thrown away.
4. **Decide.** Fixed rules work out the date, check the pincode and choose the next question (`decide.py`).
5. **Reply.** The text comes from prepared messages in five language styles (`ask.py`, `replies.py`). The AI never writes to a customer.
6. **Save.** Only a clear yes to the full plan changes the TMS (`save_plan.py`, `tms/writes.py`). "Done!" is sent after the TMS confirms.

Messages in one chat are handled one at a time, so two quick yeses can't book twice.

## Why a parcel is never booked twice

The dangerous case: the TMS saves a booking, but its reply is lost. "It failed" and "it worked, but we didn't hear" then look the same.

- We store the decision in our database **before** calling the TMS.
- Every try sends the same request number (`Idempotency-Key`), so the TMS can recognise a repeat.
- After a crash or restart, unfinished updates are found in the database and sent again with that same number.
- Changing a confirmed booking goes to a person.

## Working with the TMS

| Problem | What we do |
|---|---|
| 30 requests a minute | One shared queue per key. Live chats go before background work |
| Random errors | Retry with growing waits, then tell staff |
| Many pages of events | Read from the last page backwards, so none are missed when the list changes |
| Missed alerts | Check regularly instead of relying on alerts |

## Main choices and their cost

| Choice | Why | What it costs us |
|---|---|---|
| The AI reads but never writes or decides | No made-up promises, dates or bookings | Replies can sound less natural |
| Prepared replies | Every sentence can be checked in advance | New situations need new lines |
| One running copy | Message order and the TMS limit are simple to keep in memory | To grow, both must move to a shared store such as Redis |
| Regular checks instead of webhooks | Works even when alerts are dropped | A short delay before the first message |
| Three AI services in a row | A failure at one doesn't stop the chats | Three services to keep an eye on |

## Voice calls on the website

When the one reminder gets no answer, the chat goes to staff and the customer's page rings once. If they answer, `voice.py` turns speech into text, passes it to the **same agent**, and speaks the prepared reply. A yes on the phone books exactly like a yes in the chat, and everything said is also written there.

Sound can't be masked like text, so the speech service hears whatever the customer says. The call therefore never asks for an address: it sends people to the chat. It first asks "Am I speaking with Ananya?" and says nothing about the order until they confirm. Apart from that first name, our side never speaks private details. Calls are limited per chat and per day, and are off unless `VOICE_CALLS=true`.

## What is stored

- **Parcels and chats:** the failure, language, plan so far, what was agreed and why staff are needed.
- **Messages:** the text, what the AI saw and what it understood.
- **TMS updates:** each decision with its request number and result.
- **Timeline:** every event for a parcel.
- **AI use:** tokens per chat, to work out the cost per rescue.

Keys live only in environment variables. TMS keys sent to the test addresses stay in memory and are never saved or logged.

## Known limits

- Hiding addresses uses rules, so an oddly written one can slip through.
- A customer may still say an address aloud during a voice call, and the speech service would hear it.
- The voice call rings only while the customer has the chat page open. It is not a phone call.
- Staff share one password.
- WhatsApp code exists (`whatsapp.py`), but it is not offered to users: Twilio's trial does not deliver our replies.

The full list is in [docs/decisions_and_gaps.md](docs/decisions_and_gaps.md). Test results are in [docs/test_results.md](docs/test_results.md).
