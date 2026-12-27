# How we decide what to send

Every message a customer gets is written in advance. Our code picks one and fills in the details. The LLM never writes to the customer.

- **First message:** chosen from the **failed delivery record** in the TMS. No LLM.
- **Replies:** chosen from **what the customer wrote**. The LLM only labels it; our code decides.

---

## Part 1: The first message

### Step 1. Should we write at all?

All of these must be true:

| Check | If not |
|---|---|
| We have not already started a chat for this failed delivery | Send nothing; use the same chat |
| It is between 9 am and 9 pm, Indian time (a setting) | Wait until the next allowed hour |
| The customer has not said STOP before (matched by phone number) | Send nothing; put it on the staff list, marked "Do not message" |
| The TMS still shows the parcel as failed | Send nothing; it was fixed elsewhere |
| The TMS does not show the parcel as opted out | Send nothing; remember the opt-out and put it on the staff list |

The latest failures go first. Practice chats started from the demo page skip the hours and phone number checks.

### Step 2. Which language?

| `preferred_language` in the TMS | Language |
|---|---|
| `en`, `hi`, `hinglish` or `ta` | That one (`ta` is Tamil script; if they reply in English letters, so do we) |
| Empty, or anything else | English |

### Step 3. Which message?

A first message has three parts: **greeting + what happened + our question**.

| Reason code | What happened | Our question |
|---|---|---|
| CUSTOMER_NOT_REACHABLE | Courier couldn't reach you | Which day and time? |
| FUTURE_DELIVERY_REQUESTED | You'd like it on another day | Which day and time? |
| ADDRESS_ISSUE | Problem with the address | Send address, landmark and pincode |
| COD_NOT_READY | Cash wasn't ready | Pay online, or keep cash ready? |
| CUSTOMER_REFUSED | Parcel wasn't accepted | Deliver it, or return it? |
| Any other code | We couldn't complete the delivery | Do you still want it, or is there anything we should know? Also flagged for staff. |

### Step 4. Does the courier's remark add detail?

Only these remarks change the "what happened" line, and only with the matching reason. Any other remark is ignored.

| Reason code | Remark | What happened becomes |
|---|---|---|
| ADDRESS_ISSUE | Pincode mismatch | The pincode doesn't seem to match your address |
| ADDRESS_ISSUE | Address incomplete, house number missing | The house number is missing |
| ADDRESS_ISSUE | Could not locate, landmark needed | Our courier couldn't find your address |
| CUSTOMER_REFUSED | Customer says not ordered | You didn't order this |

---

## Part 2: Replies

Checked from top to bottom. **For rows 1 to 5, the first match decides the reply.** After that, one reply can combine several rows, such as an answer and a plan.

| # | Situation | Reply | Also | Status |
|---|---|---|---|---|
| 1 | The customer already opted out | Nothing | Flag for staff | Works |
| 2 | Clear opt-out, found by our code or the LLM | "We won't message you again", once | Block the customer, tell the TMS | Works |
| 3 | The LLM is down or gives no usable answer | "Sorry, I'm having a problem right now, so our team will help you here" | Flag for staff until the LLM works again | Works |
| 4 | Wrong number, or not the customer | Apology, once. No order details after this | Flag for staff | Works |
| 5 | Asks for a person | "I've asked a team member to help" | Flag for staff | Works |
| 6 | Writes in, or asks for, a language we don't support | The languages we have, in English, once. Then continue below. | | Works |
| 6a | Can't read our language, or asks for another one | "Sure, let's talk in English", then which order, why it failed and our question again | No address talk | Works |
| 7 | Asks a question | The answer from our data, or "I don't have that information, so I've asked our team" | Repeat our question if they asked for nothing else. Flag for staff if we have no answer | Works |
| 7a | Says they already paid, or already have the parcel | "Thanks for telling us. I've asked our team to check this" | Flag for staff. We don't ask our question again, unless they also ask for something, such as a new day | Works |
| 7d | Will answer later, or asks us to wait | "No problem, take your time. Just write here when you're ready" | Our question stays open but is not repeated. The reminder still works | Works |
| 7b | Has a wish for the courier ("call before coming", "leave it with the guard") | "I can't pass notes to the courier myself, so I've asked our team to do it" | Flag for staff. The booking still goes on | Works |
| 7c | Only explains why it failed ("I was in a meeting") | Thanks them, then our question again | | Works |
| 8 | We can't tell what they want | "Sorry, I didn't understand", then our question again | Flag for staff the second time | Works |
| 8a | Doesn't understand us ("kya?", "what do you want?") | Explains in simple words why we are writing, then our question again | Flag for staff the third time | Works |
| 8b | Doesn't have the pincode | How to find it, then asks for the rest of the address. Never offers a return | After two failed tries (not known, or not served), a person finds it. The customer can still send it | Works |
| 8c | Asks whether we can chat, or why we are still here | "Yes, I'm here to help with this delivery" | No person is called | Works |
| 8d | Unhappy with our replies, without insults ("what is wrong with you?") | "Sorry, I haven't been much help. Tell me what you need, or write "person"" | The second time, a person takes over | Works |
| 8e | Says "yes" when we asked for the correct address | Shows the address we have: "Should we deliver there?" | Never taken as "the failed address is right" | Works |
| 8f | Asks for another address, then wants the old one after all | Goes back to the saved address and shows it in the plan | | Works |
| 8g | Only says "yes" when we ask for a day or time | First: "please choose one". Then our earliest time, as a plan they can confirm | Nothing is booked before a yes to that plan | Works |
| 8h | Wants delivery between midnight and 5 am | "We don't deliver at night. Evening is our latest time" | | Works |
| 8i | Our question got no useful answer twice | We don't ask a third time: "I've asked a team member to help" | Flag for staff | Works |
| 9 | Insults or anger | Close politely, give the ops contact | No TMS change. The apology is said once. More insults get one short line, "I'm still here if you need help", never silence. Flag for staff. | Works |
| 10 | Wants a discount or refund | We can't offer that; deliver or return? | No TMS change | Works |
| 11 | Greeting, "how are you", thanks | A friendly line, then our last question | No TMS change | Works |
| 11b | A compliment or a goodbye | "Thank you!", then our open question. If everything is done: "Thank you! Have a good day.", and nothing more | No TMS change | Works |
| 11a | Small talk after everything is done | Once: the booked day and "Do you need help with it?" After that: "Hello! How can I help with your delivery?" Never silence | No TMS change | Works |
| 12 | Off-topic | Bring them back to our last question | No TMS change | Works |
| 13 | Gives a slot, address, payment choice or return | Ask for what is missing, or repeat the plan: "Shall I confirm?" | Check date and pincode first | Works |
| 14 | Says a clear yes to our plan | "Done!" with the real date, address or payment link, only after the TMS confirms | Update the TMS once (see below) | Works |
| 15 | Says no to our plan | Ask what to change | | Works |

Before any message is sent, our code checks it for promises of a refund, discount or free delivery. If it finds one, it sends "I've asked a team member to help" instead and flags the chat.

If one message has several parts, such as a question and a new slot, both are handled in one reply.

### What does a plan need before we ask "Shall I confirm?"

| Fix | Needs | If not |
|---|---|---|
| New slot | A day from today to 3 days ahead, not a Sunday | Say why, and list the open days |
| | A time: morning, afternoon or evening | Ask for the time only |
| | For today: morning before 9 am, afternoon before noon, evening before 4 pm (our assumption) | Say it is too late, and offer others |
| Address | House number and street, landmark, pincode | Ask only for what is missing |
| | House number or landmark, if there is one | Ask once; accept "there isn't one" |
| | A city that matches the pincode | "Pincode 302031 is in Jaipur, but you wrote Bengaluru. Which city should we deliver to?" |
| | A city we can work out from the pincode, the address or the old order | Ask which city |
| | 6-digit pincode that the TMS says we serve | Ask again; the second time, flag for staff |
| Pay online | Nothing more | |
| Return | Nothing more. It replaces every other choice. | |

- For an address problem, a new slot alone is not enough: we also need the address, or a clear "the address is correct".
- A new choice always replaces the old one. "Yes, but in the morning" changes the plan, so we ask again.
- We say what we understood ("Got it: evening") before asking for the rest. A question asked again is worded shorter.
- A pincode given after a failed one is accepted if we serve it, but we ask the customer to make sure it is right.
- Discount words are also checked by our own code, so the AI can't miss them.
- Anger with a real request ("Liars! Send it tomorrow") is treated as the request.

### Which question gets which answer?

| Customer asks about | We answer from |
|---|---|
| Which order | Brand and item |
| Amount | COD amount and payment type |
| Why it failed | The "what happened" line from Part 1 |
| When we tried | Time of the last attempt, in Indian time |
| Address we have, or where it will be delivered | Address in our record |
| Parcel number | AWB |
| When it will come | "Not booked yet" (the booked slot, from Stage 7) |
| Who we are | "Dellivery's automated assistant" |
| All details ("summarize my order") | Order, parcel number, amount, address and booked day |
| Anything else | "I don't have that information, so I've asked our team", and flag for staff |

### Which language do we reply in?

First match wins:

1. The customer asked for a language: use it until they ask for another.
2. The message is neutral ("ok", a pincode, only an address): no change.
3. One short English sentence in a Hinglish or tanglish chat: no change.
4. Otherwise, the language of their latest message. Hindi in English letters gets Hinglish, and Tamil in English letters gets the same back (we call it "tanglish"). If they switch to Hindi or Tamil script, so do we.

---

### What counts as a clear yes?

| Customer writes, after "Shall I confirm?" | Counts as yes? | What happens |
|---|---|---|
| "Yes", "haan", "ok", a thumbs up | Yes | Plan is saved as agreed |
| "Yes, return it", when the plan is a return | Yes | Plan is saved as agreed |
| "Yes, but in the morning" | No | Change the plan and ask again |
| "Yes, if you give a discount" | No | Refuse the discount, ask deliver or return |
| "Yes", but the slot has passed since we asked | No | Say so and offer other days |
| "Yes" to any other question | No | Move to the next question, or ask them to choose |
| "2 pm, can you do that?" | No | Say we can't promise an exact time, then ask again |

### What the customer hears after a yes

We first check that the parcel is still open in the TMS. Then the address is saved before the slot.

| What happened in the TMS | Customer hears | Also |
|---|---|---|
| Saved | "Done!" and exactly what was saved | Recorded in the parcel's history |
| Address or online payment saved, but no delivery day yet | "Done!", then "Which day suits you?" | |
| TMS is down, or the result is unclear | "I've noted your request... I'll tell you here once it's saved" | Flag for staff. We keep trying every minute, then send "Done!" |
| Refuses the day, pincode or address | Says why and asks for another one | Nothing after the refused part is saved. The second refusal goes to a person |
| Someone else already changed the parcel | "I've asked a team member to help" | Nothing is saved. Flag for staff |
| Any other refusal, or the TMS shows something different | "I've asked a team member to help" | Flag for staff |

### After they have confirmed

| Customer | What happens |
|---|---|
| Says yes again | We say it is already saved; nothing is sent twice |
| Repeats the same plan | We say it is already saved |
| Adds something new, such as a slot after choosing online payment | New plan, new confirmation |
| Wants another day or time, but doesn't say which | We ask which day and time |
| Wants to change or cancel what they confirmed | A person handles it, and the chat is flagged. We say which change we passed on |
| Writes again while the team checks the change | "Our team is checking your change to Wednesday... Until then, your delivery stays planned for Monday" |

An "angry" or "did not understand" flag is removed when the customer makes a real request. The timeline keeps a record of it.

---

## Part 3: The reminder

If the customer goes quiet for 1 hour, we send one reminder. If they are still quiet 1 hour later, the chat goes to a person. Both times are settings.

A reminder says "Hi Priya, just a reminder about your ... order", then repeats what is still open:

| Where they stopped | The reminder asks |
|---|---|
| Never replied | The question from the first message |
| Gave part of the address | Only for the missing part |
| Did not answer "Shall I confirm?" | The same plan again |
| Did not answer, and that slot has now passed | Says it is too late, and lists the open days |
| Address or online payment saved, no day chosen | Says it is saved, and asks for the day |

No reminder goes to anyone who said STOP, is angry, is the wrong person, is already waiting for staff or a TMS update, or is finished. We check for a reply, a STOP and a change in the TMS just before sending. It never puts pressure on them, such as "last chance".

---

## Part 4: When a person is in charge

- The agent sends no replies and no reminders. STOP is still checked and still works.
- If an agreed update was still being saved in the TMS, it finishes and the customer gets the "Done!" message.
- A fix made with a staff button sends the same "Done!" message as the agent, once it is saved.
- When the chat is given back and staff wrote something, the agent forgets its open question. A "yes" to the staff member's question must not confirm the agent's older plan.
- Staff messages are shown to the customer as "Dellivery team".

## Always true, for both

- No message promises a refund, discount or free delivery.
- We never say something is done before the TMS confirms it. The one exception is STOP: we block the customer at once, even if the TMS is down.
- No parcel number unless it is a confirmation or the customer asks.
- We don't tell customers how to opt out, but STOP always works.
- Every message passes one last STOP check before it is sent.

## Where this lives in the code

| Rules | File |
|---|---|
| Who and when | `backend/app/contact_rules.py`, `backend/app/first_contact.py` |
| First message text and choice | `backend/app/first_messages.py` |
| Reply text | `backend/app/replies.py`, `backend/app/ask.py` |
| Reply choice | `backend/app/agent.py`, `backend/app/decide.py` |
| Reply language | `backend/app/understand/language.py` |
| Last STOP check | `backend/app/messaging.py` |

If a rule changes, update this file and the code together.
