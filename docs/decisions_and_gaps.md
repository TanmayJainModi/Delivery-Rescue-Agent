# Decisions and known gaps

A running list of what we decided and what our design does not handle yet.

## Known gaps

### 1. Prepared first messages can be wrong for unusual failures

First messages are written in advance and chosen by reason code. The pack has only 5 reason codes and 8 courier remarks, so they cover all 2,000 events. Real couriers may report other things. These examples are ours, not Dellivery's.

| What could happen | Why a prepared message could fail |
|---|---|
| Parcel damaged or lost | There may be nothing to deliver, so don't ask for a new slot |
| Vehicle broke down, courier ran out of time | It is our fault, not the customer's |
| Customer wants to open the parcel first | They need an answer about the rules |
| Customer says they already paid | It is a payment problem. If they tell us in the chat, it now goes to the team |
| Area closed (flood, strike) | A new slot may fail too |
| Wrong phone number | We would share order details with a stranger |
| Customer away for more than 3 days | We can't book that far ahead |
| "Gate locked, come after 6" | The message works but misses a useful detail |
| Courier never actually came | The message repeats a false reason |

**What we do for now**
- Known reason, known remark: specific message.
- Known reason, unknown or mismatched remark: general message for that reason.
- Unknown reason code: neutral message ("We couldn't complete the delivery. Do you still want this order, or is there anything we should know?") and flag it for staff.
- Say "our courier couldn't complete the delivery", never "you weren't home".

**Later:** count unknown remarks in week 1 and write messages for the common ones. The LLM could also match an unknown remark to the closest prepared line, after hiding private details.

### 2. Understanding replies (Stage 4)
- Addresses are hidden by rules and word lists, not by a trained model. An oddly written address with no number or address word can get through when we did not ask for an address. Other people's names are caught only in phrases like "my name is".
- **Main LLM: DeepSeek V4.1 Flash, run by Sarvam (an Indian company).** On 27 December 2026 it got 302 of our 303 different messages right, with no private details leaked, at about Rs 0.03 a request. Free Gemini is the first backup and free Groq the second. We chose it because Google would not set up billing.
  - Sarvam's own model, sarvam-105b, was much weaker. It read "yes but only if you give 50 rs off" as a plain yes.
  - The limit is 50 requests a minute on our plan. The price is an offer that ends with 2026, so check it in January.
  - Sarvam may use our data for training unless we opt out in the account settings. Do that before any real customer.
- If Gemini fails or is over its limit, Groq (gpt-oss-120b) reads the message instead. It got 20 of 20 picked hard messages right on 27 December 2026; it has not had the full check. Its key allows only 100 requests a day, so it is a safety net, not a replacement. Turn on Zero Data Retention in Groq's settings before any real customer.
- We use Gemini 3.1 Flash-Lite because it is cheaper. It got 20 of 20 picked hard messages right on 27 December 2026; the full check is still to do. Google plans to shut it down on 7 May 2027 at the earliest and suggests 3.5 Flash-Lite instead (change `LLM_MODEL`).
- The free Gemini tier allows 15 requests a minute, also has a daily limit (we reached it on 27 December 2026 while testing), and may use our data. Billing must be on before the graders' tests and before any real customer.
- After an opt-out the agent stays silent, even if the customer asks for a delivery. The chat is flagged for staff.
- Hindi, Hinglish, Tamil and Tamil-in-English-letters replies have not been checked by a native reader. The last one was added on 27 December 2026 and is not in the brief; people spell it in many ways, so some spellings will be missed by our word lists. The LLM still reads those.

- **The LLM sees the recent chat (done in Stage 11).** It gets the customer's last 6 messages with private details hidden, plus a short description of each of our replies, such as "asked them to confirm: delivery on tuesday, evening". It may use them only when the new message points back to something.
  - We test this because an earlier version copied an old "friday" into a new answer. Run `backend/scripts/evaluate.py` after any change to the LLM or its instructions.
  - Messages written while a person was answering are left out, because they were never checked for private details.
  - "illa" in Tamil can mean "or" or "no", so a choice between two days can be misread. The customer still sees the plan before saying yes.

### 3. Working out the plan (Stage 5)
- **Fixed gap:** when a customer asked a question and gave a slot in one message, only the question was answered. Both are now handled in one reply.
- The latest hours for booking the same day (morning 9 am, afternoon noon, evening 4 pm) are our guess. Dellivery should confirm them.
- There is no ops phone number in the brief. Until `OPS_CONTACT` is set, angry customers are told to write in the chat for help.
- If the TMS can't check a pincode, we continue, because it checks again when the address is saved.
- The city is worked out from the first 3 digits of the pincode, for the 10 pilot cities only (`backend/app/cities.py`). For other pincodes we ask, unless the customer named the city or it starts with the same 3 digits as the old address.
- **The city check compares only city names.** "Koramangala, 302031" is not caught, because we have no list of areas. Small typos in city names are understood. Our own code compares; the LLM never sees the address or the pincode.
- A place such as "shima mall" at the end of an address is taken as the landmark if its last word is on our list (mall, temple, hospital, bank and so on).
- **More chats now reach staff.** Questions we can't answer, requests we can't do (another product or size, a bill, collecting it themselves), courier wishes and "I already paid" are all flagged. A flagged chat gets no reminder until staff handle it. Count these in week 1.
- **The TMS has no field for courier notes,** so staff must pass them on themselves.
- **A guessed pincode can't be fully checked.** If we serve it, we can only ask the customer to make sure it is right.

### 4. Confirming (Stage 6)
- Changing or cancelling a confirmed plan always goes to a person, even an address fix.

### 5. Updating the TMS (Stage 7)
- If the TMS is down, a customer can wait a minute or more for our reply, because we retry before answering. The graders' tool may stop waiting sooner.
- If the TMS stays down until after the agreed time, we still send that old slot. The TMS should refuse a past date, but may accept a past time today.
- Online payment is saved as "pending". We can't see whether the customer has really paid.
- If someone changes the parcel in the seconds between our check and our booking, we would not notice.
- The promise check looks for fixed words, so an unusual wording could pass. Our replies are prepared, so this is only a second safety net.

### 6. Reminders (Stage 8)
- Waiting 1 hour before the reminder and 1 more hour before a person is our suggestion. Dellivery should confirm both.
- A customer first messaged after 8 pm gets the reminder the next morning, from 9 am.
- If the TMS is down, reminders wait until it is back.
- Without `RUN_WORKERS=true`, only practice chats get reminders.

### 7. Staff screen (Stage 9)

- **Changing a booked delivery is blocked.** A second booking overwrites the first in the TMS, but both stay in its history, and couriers are penalised for double bookings. To do: ask Karan how to change one safely.
- **One password for the whole team.** People type their own name, so the history relies on trust. A real rollout needs a login per person.
- **"Mark as handled" does not change the TMS.** It only clears the reasons on our side.
- **A chat stays with the person who took it** until they give it back or mark it as handled, even if they go home. A colleague can take it over.
- **Staff write in the customer's language themselves.** We do not translate.
- **Refund and discount promises by staff are caught by a word list,** so unusual wording can slip through, and an innocent sentence can be stopped.
- **Rescues from before Stage 9 are not counted,** because we did not store when they were saved. This only affects old practice chats.
- **The staff summary is written by our code, not by the AI.** It only knows what the agent understood, so it misses what customers write while a person is answering.
- **Urgent means** angry, asked for a person, already paid or already received. These chats come first, then the longest wait. If there are always urgent chats, the others wait longer.
- **"Wrong reply" only collects mistakes.** Someone still has to turn each one into a test chat. Copied chats hide the private details we recognised, so read them before sharing.
- **"Today" and "Last 7 days" count chats that started then,** with their later results. A rescue today from yesterday's chat counts for yesterday.
- **AI prices and the rupee rate are typed in** (`backend/app/ops.py`, `USD_INR`). Check them before quoting the cost. The Gemini 3.8 price doubles on 1 January 2027.

### 8. The graders' test doors (Stage 10)

- **There are two TMS sandboxes, and they refuse each other's keys:** the one in the challenge text and an older address our own key comes from. The test doors try the challenge's address first, then ours, and keep each chat on the system that accepted its key.
- **Many chats at once on one TMS key can be slow.** The TMS allows 30 requests a minute per key, and a full chat needs about 5 to 7. In our check, four chats at the same time made one answer wait 57 seconds. One at a time, answers took about 1 second. If the graders' program gives up early, that test would fail.
- **A restart in the middle of a test ends that chat,** because we don't store the key. The program gets a clear error and can start again. An update cut off at that moment is finished only when the same key comes back.
- **Anyone can use the practice and "Try to break it" pages.** Each run uses our AI budget and our TMS limit of 30 requests a minute. Only one "break it" run is allowed at a time. Turn `DEMO_PAGE` off after grading.
- **There is no public list of chats.** The browser remembers your own. Anyone with a chat's link can read it.
- **The doors have no password,** because the brief fixes the format. A new chat needs a working TMS key, but anyone with one can use up our AI budget. Turn `EVAL_DOORS` off after grading.

### 9. Others
- **WhatsApp is for demos only.** It uses Twilio's test number, starts a practice parcel when someone writes, and is off until the Twilio keys are set. People must first send Twilio's join code. Twilio handles "stop" itself, so our own opt-out may not see it there.
- WhatsApp phone numbers are stored in our own database so we can answer. They are not logged or shown to the AI.
- STOP covers all of a customer's parcels. Legal has not confirmed this.
- Postgres works with the whole app: all automated tests pass on it, and 40 customers writing at once were handled correctly. It has only been tried on our own computer, not yet with a hosting service.
- The Hindi, Hinglish, Tamil and Tamil-in-English-letters first messages have not been checked by a native reader.
- We look each parcel up in the TMS before writing, at about 20 a minute. New failures are fast, but a backlog of 2,000 would take well over an hour.

## Decisions about messages
- The reason code chooses the type of chat. The remark only adds detail, and only when it fits that reason. (The sandbox gives its test deliveries mismatched remarks.)
- STOP is checked by our own code first, on whole messages only. Other wording is judged by the LLM. "Band karo" alone could mean "cancel it", so the LLM decides.
- "Stop wasting my time" and similar anger is not an opt-out, as in the sample chats.
- The LLM is told everything the platform can do, can answer and can't do. A request beyond that is labelled `cannot_do`: we say we can't, tell staff and plan nothing.
- The LLM only fills in a fixed form with labels. Our code works out dates and writes every reply.
- If someone says it is the wrong number, we share no more order details and flag the chat.
- If the TMS gives no language, the first message is in English. Then follow the customer.
- In test chats, STOP covers only that parcel, because all sandbox test deliveries share one phone number.
- The first message does not mention STOP or how to opt out. STOP still works.
- The parcel number appears only in the confirmation message, or when the customer asks for it.
- Customers may ask about anything in the TMS record. The LLM only labels the question; our code fills in the answer. If we don't have the answer, we say so and pass it to the team.

## Reasons, remarks and actions

| Reason code | Courier remark | First, we ask | Usual TMS action |
|---|---|---|---|
| CUSTOMER_NOT_REACHABLE | Phone switched off, no answer at door | Which day and time suits you? | Book re-attempt |
| FUTURE_DELIVERY_REQUESTED | Customer asked to come later | Which day and time suits you? | Book re-attempt |
| ADDRESS_ISSUE | Pincode mismatch | Correct address, landmark, pincode | Update address, then book if a slot is given |
| ADDRESS_ISSUE | Address incomplete, house number missing | Correct address, landmark, pincode | Update address, then book if a slot is given |
| ADDRESS_ISSUE | Could not locate, landmark needed | Correct address, landmark, pincode | Update address, then book if a slot is given |
| COD_NOT_READY | Customer did not have cash | Pay online, or have cash ready next time? | Switch to prepaid, or book re-attempt |
| CUSTOMER_REFUSED | Refused at door | Do you still want it, or should we return it? | Confirm return, or book re-attempt |
| CUSTOMER_REFUSED | Customer says not ordered | Is it right that you didn't order this? | Confirm return, or book re-attempt |
| Anything else | Any | Do you still want this order? | None until we understand; flag for staff |

The reason only decides how the chat starts. Any action can follow from any reason, because the customer's reply decides. STOP (opt-out) always applies. Discount requests, abuse and off-topic messages change nothing in the TMS.
