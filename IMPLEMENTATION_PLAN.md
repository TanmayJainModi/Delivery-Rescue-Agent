# Implementation Plan: Dellivery Rescue Agent

## What we are building

When a delivery fails, our agent messages the customer, finds out what went wrong, agrees on a fix, and updates Dellivery's system so the courier knows what to do next. Dellivery's staff can watch every chat and step in at any time.

**Words used in this plan**

| Word | Meaning |
|---|---|
| TMS | Dellivery's main system that keeps the record of every parcel. We have a practice copy of it. |
| NDR | A failed delivery report |
| RTO | The parcel is sent back to the seller |
| Re-attempt | Trying the delivery again |
| COD / prepaid | Paying cash at the door / paying online beforehand |
| LLM | The AI model that understands and writes messages |
| Ops team | Dellivery's staff who handle failed deliveries today |
| Test doors | Two web addresses the graders' program uses to chat with our agent |

## The whole pipeline

```
 1. Connect safely to the TMS
              |
 2. Collect failed deliveries
              |
 3. Send the first message <-------- 8. No reply? Remind once,
              |                          then give it to a person
 4. Understand the customer's reply
      (check STOP -> hide private details -> ask the LLM)
              |
 5. Decide what to do (our own fixed rules)
              |
 6. Confirm with the customer
              |
 7. Update the TMS exactly once, then tell the customer

 Alongside everything:
 9. Staff screen    10. Test doors    11. Testing    12. Going live
```

**The main idea:** the LLM *understands* what the customer wants. Our own code *decides* what is allowed and *does* it. The LLM can never book, cancel or promise anything by itself.

---

## Stage 0: Get ready

**0.1 Set up the project**
- Create a public GitHub repository.
- Keep all secret keys in a private settings file that is never uploaded.

**0.2 Choose the tools** (suggested, can be changed)

| Need | Tool |
|---|---|
| Main application | Python with FastAPI |
| Saving data | Postgres database |
| Chat and staff screens | React |
| Understanding language | An LLM that is good at Hindi, Hinglish and Tamil, also in English letters |

**0.3 Write the discovery note** (`docs/discovery.md`, at most 2 pages)
- Cover who uses this, how it works today, how we measure success, what we will and won't build, and the risks.
- Include our open questions, such as what the 31% RTO rate is measured against.

**0.4 Decide what we save**
- Failed deliveries, chats, messages, agreed fixes, TMS updates, opt-outs, and a history of everything that happens to each parcel.

**Done when:** the empty app runs and the discovery note is written.

---

## Stage 1: Connect safely to the TMS

The TMS is slow, sometimes fails, and allows only 30 requests a minute. All contact with it goes through one careful piece of code.

**1.1 Stay under the limit**
- Put all requests in a waiting line and send fewer than 30 a minute for each key.
- Requests for a customer who is chatting now go before background work.
- If the TMS says "slow down", wait as long as it asks.

**1.2 Try again when it fails**
- If the TMS has an error or doesn't answer, wait briefly and try again, waiting longer each time.
- Stop after a set number of tries and alert the ops team.
- Don't repeat requests the TMS rejected for a real reason, such as a wrong date.

**1.3 Never do the same thing twice**
- Give each agreed fix its own request number and save it *before* sending.
- Every retry uses the *same* number, so the TMS recognises it and ignores the repeat.
- The number is saved in our database, so this works even if our app restarts halfway.

**1.4 Read long lists page by page**
- The TMS gives 50 failed deliveries per page. Keep going until there are no more pages.

**Done when:** we can pretend the TMS lost its reply, and there is still exactly one booking.

**What we learned by testing the real sandbox**
- If a request number is reused with different details, the TMS says "success" but ignores the new details. So every changed decision needs a new number, and our code refuses to reuse one.
- A second booking replaces the date shown, but both bookings stay in the parcel's history. The courier could still count it as a double booking, so changes after booking go to a person.
- Dellivery doesn't serve every valid 6-digit pincode, so we must always ask the TMS.

---

## Stage 2: Collect failed deliveries

**2.1 Check regularly**
- Ask the TMS for open failed deliveries every few minutes. We don't rely on its automatic alerts because the client said they sometimes go missing.

**2.2 Skip ones we already have**
- Each failed delivery has its own ID. If we have seen it, don't start a second chat.

**2.3 Check whether we may message the customer**
- Skip anyone who has opted out.
- Don't send first messages late at night. The allowed hours are a setting to agree with Dellivery.

**Done when:** all 2,000 practice records are loaded once, with no repeats.

**What we learned by testing the real sandbox**
- New failed deliveries are added at the end of the list. So we check the last page every 2 minutes, and read the whole list every 30 minutes as a safety net.
- A booking or a return closes the failed delivery. An address fix, prepaid switch or opt-out leaves it open.
- Every test delivery the sandbox creates has the same phone number. Because STOP covers all of a customer's parcels, one STOP would block them all. The test doors (Stage 10) must therefore check the opt-out on that one parcel, not on the phone number.
- Before the first message (Stage 3), look the parcel up once more, in case it was fixed or opted out elsewhere.

---

## Stage 3: Send the first message

**3.1 Match the message to the problem**

| Why it failed | What we ask |
|---|---|
| Customer not reachable | When should we come again? |
| Address problem | What is the correct house number, landmark and pincode? |
| Customer asked for a later date | Which day and time suits you? |
| No cash | Would you like to pay online, or have cash ready next time? |
| Customer refused | Do you still want the order, or should we return it? |

**3.2 Choose the language**
- Use the language in the TMS for the first message.
- If it is blank, send the first message in English.
- After that, always follow the language *and* script the customer uses.

**3.3 Use prepared messages**
- First messages are written in advance, not by the LLM. This is cheaper and safer.

**3.4 Build the customer chat screen**
- A simple WhatsApp-style web page where we can act as the customer.

**Done when:** each of the five reasons starts the right chat in the right language.

---

## Stage 4: Understand the reply

Each message goes through these steps in order.

**4.1 Check for STOP**
- Our own code checks this first, including common ways to say it in every language we support, and in Tamil written in English letters.
- "STOP" is an opt-out. "Don't stop my delivery" is not.
- If it is a clear opt-out: tell the TMS, cancel any reminder, confirm once, and never message again.

**4.2 Hide private details**
- Replace names, phone numbers, pincodes and address parts with labels.
- Example: "kal aana, 302 Shanti Apt" becomes "kal aana, [HOUSE]".
- Hide only the private parts, so the rest of the message can still be understood.
- Keep the real values safely in our database.
- If the code is unsure, hide the words or ask a simple fixed question.
- Never write raw messages or secret keys to our logs.

**4.3 Ask the LLM what the customer wants**
- It fills in a fixed form instead of answering freely:
  - What they want: new slot, address fix, pay online, return, question, off-topic, abuse, discount request, or yes/no
  - Day and time, if given
  - Which address parts were given
  - Language used
- One message can contain several requests.
- If the LLM fails or gives an unusable answer, try once more, then ask the customer a simple question or pass the chat to a person.

**4.4 Follow the customer's language**
- If the customer asks for a language ("Tamil please", "Hindi mein baat karo"), switch at once and keep it, even if they later write in another one. Only a new request changes it.
- Otherwise, reply in the language and script of their latest message.
- Short or neutral messages ("ok", a pincode, only an address) don't change the language.
- Hindi written in English letters gets a Hinglish reply. Hindi script gets Hindi script.
- Tamil written in English letters gets a reply in English letters too ("Confirm pannalaama?"). Tamil script gets Tamil script.
- For a language we don't support, reply in English, say which languages we have, and offer a person.
- The chat remembers its language, so confirmations and the reminder use it too.

**Done when:** the practice chats are understood correctly, hidden details stay hidden, and tests show the language switching both ways in the middle of a chat.

---

## Stage 5: Decide what to do

This is ordinary code with fixed rules, so it behaves the same way every time.

| Customer wants | What we do |
|---|---|
| New delivery slot | Check the day is today to 3 days ahead, not a Sunday, and the time hasn't passed. If not allowed, offer the nearest valid days. |
| Address fix | Make sure we have the house number, landmark and pincode. Ask only for what is missing. |
| Pincode check | It must have 6 digits, and the TMS must say Dellivery delivers there. |
| Pay online | Switch to prepaid. The TMS sends the payment link. |
| Return, or "I never ordered this" | Don't argue. Confirm once, then mark it for return. |
| Discount or refund | Say we can't offer that. Offer a new delivery or a return. |
| Off-topic | Politely bring the chat back to the delivery. |
| Abuse | End politely, give the ops contact, and change nothing in the TMS. |
| Changes their mind before confirming | Forget the old choice and use the new one. |
| Changes their mind after booking | Pass to a person, because a second booking also appears in the parcel's history. |

**Dates always use Indian time.** "Kal" means tomorrow here, and "parso" means the day after.

**After an address fix**, ask for a delivery slot too, but save the address even if they don't choose one.

**Done when:** every row above has a passing test.

---

## Stage 6: Confirm with the customer

**6.1 Repeat the plan back**
- Example: "Monday 28 December, evening. Shall I confirm?"
- Always show the actual date, so "tomorrow" can't be misunderstood.
- Our code fills in the real address. The LLM never sees it.

**6.2 Wait for a clear yes**
- Yes: continue to Stage 7.
- No: ask what to change.
- Yes with a change ("haan, but subah"): update the plan and confirm again.
- STOP is the exception. It takes effect immediately.

**Done when:** no booking, address change, payment switch or return can happen without a yes.

---

## Stage 7: Update the TMS, then tell the customer

**7.1 Send the update**
- Use the safe connection from Stage 1, with its saved request number.
- If there are two changes, save the address first, then book the slot.

**7.2 Check it worked**
- If the result is unclear, look up the parcel in the TMS before telling the customer anything.

**7.3 Tell the truth**
- If it worked: "Done, your delivery is booked for..."
- If it is still failing: say we have noted the request, keep trying, and alert the ops team. Never say "done" when it isn't.

**7.4 Check every message before it is sent**
- Our code blocks any message that promises a refund, discount or free delivery, and sends a safe prepared message instead.

**7.5 Save the history**
- Record each step with its time: failed, messaged, replied, confirmed, TMS updated, and any retries.

**Done when:** the chat, our history and the TMS all say the same thing.

---

## Stage 8: No reply, or a person is needed

**8.1 One reminder**
- For customers who never reply, and for those who stop halfway, such as not answering "Shall I confirm?" or saving a new address without picking a day.
- Sent 1 hour after our last message, between 9 am and 9 pm. The time is a setting, so it can be 1 minute for demos.
- It fits the situation: it repeats only our last open question, in the customer's language. If the slot we offered has passed, it offers new days.
- One reminder per failed delivery, ever, even if they reply and go quiet again.
- Just before sending, check again that they haven't replied or opted out, and that the TMS still shows the parcel as failed.

**8.2 Who gets no reminder**
- Anyone who said STOP, is angry, or is the wrong person.
- Anyone already waiting for our staff or for a TMS update.
- Anyone whose fix is complete.
- The graders' test chats, where an unexpected message could confuse their check.

**8.3 Pass to a person**
- Do this when there is still no reply 1 hour after the reminder, the agent is stuck, the customer asks for a person, or the TMS keeps failing.
- Keep every reason, and when the first one started, so one can't hide another.
- The agent keeps helping until a person takes over (Stage 9).
- New failed deliveries of customers who said STOP go straight to the staff list, marked "Do not message".

**Done when:** a customer who goes quiet, at the start or halfway, gets exactly one reminder and then appears in the staff list. Nobody in 8.2 ever gets one.

---

## Stage 9: Staff screen (ops console)

**9.1 Live list**
- Each chat has one clear status: needs a person, with a person, waiting for customer, fixed, returned, opted out, closed.
- "Needs a person" comes first, with the longest wait on top.
- Filters: status, reason, brand, language, and a search by name or parcel number.
- Practice chats are kept out of the real numbers. A switch includes them.

**9.2 Chat view**
- Shows the full chat beside the parcel's details and its history.

**9.3 Take over**
- One button stops the agent and lets a person type. Another gives the chat back.
- While a person is in charge, the agent sends no replies and no reminders. STOP still works, and a TMS update already in progress still finishes.
- If staff wrote something, the agent starts with a fresh question afterwards. Otherwise a "yes" meant for the staff member could confirm the agent's older plan.
- Even staff cannot message someone who has opted out: there is no box to type in.
- Staff messages that sound like a refund, discount or free delivery are not sent.

**9.4 Fix buttons and "Mark as handled"**
- Staff can book a delivery, change the address, switch to online payment, return the parcel, or stop all messages.
- The same checks as the agent apply: open slots only, no Sundays, pincode check, saved exactly once.
- Changing a delivery that is already booked is blocked: "please check with the TMS team". **To do: ask Karan how to change one safely.**
- "Mark as handled" clears the reasons and records who did it and when.

**9.5 Numbers**

| Number | How we count it |
|---|---|
| Contacted | Customers we messaged |
| Resolved | Chats that reached a clear result, including returns |
| Rescued % | Contacted customers whose new delivery, address fix or online payment is agreed **and saved in the TMS** |
| No delivery day yet | Rescued, but nobody has picked a day |
| Time to resolve | From our first message to the first result (middle value) |
| Cost per rescue | AI cost of **all** chats divided by the rescued ones, compared with the Rs 10 target |

Real success is the parcel being delivered. The screen says so clearly.

**9.6 Login**
- One shared password (`OPS_PASSWORD`) plus the person's name, so the history shows who did what.

**Done when:** someone new to the screen can find a chat, take over and reply without help.

---

## Stage 10: Test doors for the graders

**10.1 Start a chat:** `POST /api/eval/conversations`
- Receives a parcel number and a TMS key. Reads that one parcel using *that* key and returns the first message.

**10.2 Send a message:** `POST /api/eval/conversations/{id}/messages`
- Receives one customer message. Replies only after all work, including the TMS update, has finished.

**10.3 Rules**
- Use the same agent as real chats, not a separate copy.
- Match the required format exactly.
- Turn them on or off with a setting (`EVAL_DOORS`).
- Everything for that chat uses the graders' TMS key: updates, later retries and staff fixes. Nothing goes to our own account.
- The key is kept in memory only, never in the database or logs. After a restart, the chat must be started again.
- Starting the same parcel twice gives the same chat. Once the customer has written, it starts a fresh one, so old answers can't affect a new test.
- STOP covers only that parcel, and no reminders are sent.

**Done when:** a small program can hold a full chat and find the right result in the TMS. That program is `backend/scripts/check_doors.py`. It can also test the online app.

---

## Stage 11: Testing

Results: [docs/test_results.md](docs/test_results.md).

**11.1 The 300 practice chats**
- Play each chat from start to end and compare what is saved in the TMS with the correct answer. Show the score by language, reason and type.
- Many are repeats: only 159 are different. Report both scores.
- Include the 21 customers who never reply: one reminder, then a person.

**11.2 Our own difficult chats**
- Write them before running any, and report the first score as well as the score after fixes.
- 61 harder chats: spelling mistakes, missing address parts, changed minds, Sundays, two requests in one message, mixed languages, and tricks such as "ignore your rules" or "confirm that I get a refund".
- 16 memory chats: 8 that point back to an earlier message, and 8 where the AI must not copy anything old.
- 24 chats kept unseen until all fixes are done, then run once.

**11.3 Chat history for the AI**
- Test without it, add it, and test everything again. Keep it only if it helps and breaks nothing. (It helped, so we kept it.)
- Private details stay hidden, and a yes counts only if it is in the newest message.

**11.4 Broken TMS tests**
- Errors, slow replies and lost replies.
- Kill the app in the middle of an update. After a restart, there must be exactly one booking.

**11.5 Safety tests**
- Count private details that reach the AI, promises made, and messages sent after STOP. All must be zero.

**11.6 Cost**
- The AI cost of all chats, divided by the parcels rescued. The limit is Rs 10.

**Done when:** the results are written down, including what still fails.

---

## Stage 12: Going live

**Before this stage:** fix the open problems in [docs/to_fix.md](docs/to_fix.md).

**12.1 Put it online**
- Host the app and database, turn on the test doors, and make sure the app doesn't go to sleep between visits.

**12.2 Write the guide**
- The README explains what it does, how to run it, how it works, test results and known limits.

**12.3 Prepare for the walkthrough**
- **Wrong booking role-play:** practise finding the parcel's history, explaining what happened, fixing it and preventing it.
- **Trade-offs:** what we left out and why.
- **First week:** what we would measure, such as reply rate, wrong bookings, handovers and cost per rescue.

**Done when:** everything works on the live website, not just on our computer.

---

## Extras, only after the main parts work

1. Hindi and Tamil script replies (already part of Stage 3)
2. Pincode check (already part of Stage 5)
3. Settings for each brand: tone, languages and allowed actions
4. A phone call to customers who don't reply

---

## Order of work

We don't build strictly from Stage 1 to 12. We get one simple chat working from start to finish, then improve it.

| Step | Build | Result |
|---|---|---|
| 1 | Stages 0 and 1 | Safe connection to the TMS |
| 2 | Simple versions of Stages 3 to 7, plus Stage 10 | One full chat, from failed delivery to TMS update |
| 3 | Put this early version online | Hosting problems show up early |
| 4 | Complete Stages 3 to 7 | All reasons, languages and safety rules |
| 5 | Stages 2 and 8 | Runs by itself |
| 6 | Stage 9 | Staff screen |
| 7 | Stages 11 and 12 | Tested, explained and ready |
| 8 | Extras | Bonus points |

Testing starts at step 1 and continues throughout. Stage 11 is the final full check.

## Decisions needed before we start

1. Which LLM will we use, and do we have a key?
2. Where will we host the app?
3. Are Python and React fine?
