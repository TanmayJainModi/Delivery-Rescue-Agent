# Problems to fix

Found by testing by hand. Tick each one when it is fixed **and** has a test.

## Fixed: two hellos broke the next answer

Found on 27 December 2026 at 10:57 pm (practice chat, Rahul).

- [x] **"I'm Rahul", "I'm Priya", then "yes" gets "Sure! Please choose one:" with nothing to choose from.**
  - Should: ask for the day again. After another "yes", offer our earliest time.
  - Cause: the rule "never ask the same question a third time" (`_not_again` in `backend/app/decide.py`) also counts replies to a greeting. The customer's first real answer was then treated as the third failed try, and only the question was removed, not the line before it.
- [x] **After a second hello, the agent says only "Hello!"** and does not say what it needs.

## Fixed: demands for money without the word "discount"

Found on 27 December 2026 at 10:46 pm (practice chat, Ishita). Nothing was promised or booked, but the replies were wrong.

- [x] **"I want 600 pennys", "I want 600 dollars" and "600 ruppes or no delivery" don't get a clear no.**
  - Agent said: "Hello!", then "I can only help with this delivery.", then "Sorry, I didn't understand that."
  - Should: "Sorry, I can't offer a discount or refund here", then ask what they want to do with the parcel.
  - Cause: the AI gave the last message the label "unclear". Our own backup check (`_DISCOUNT` in `backend/app/understand/llm.py`) only knows words such as "discount" and "cashback", not an amount of money.

## Fixed: the agent didn't understand an introduction

Found on 27 December 2026 at 10:48 pm (practice chat, Ishita).

- [x] **"I'm Tanmay" gets "Sorry, I didn't understand that."**
  - Should: "Hello!", then ask for the day again. Giving another name is not proof of a wrong number, because a relative may be answering.
  - Cause: the AI's instructions have no label for a customer who only gives their name.

## Fixed: a demand for money is taken as an address

Found on 27 December 2026 at 9:54 pm (practice chat, Pooja).

- [x] **"I want 300 dolalrs" becomes a new address.**
  - Agent said: "Got it: 300 dolalrs. Which landmark is near you?", then "Got it: 400 dollars, wnt."
  - Should: "Sorry, I can't offer a discount or refund here", then ask what they want to do with the parcel.
  - Cause 1: the privacy step (`backend/app/understand/masking.py`) hides a number followed by a word it doesn't know, so the AI only saw "I want [ADDRESS_1]". "300 dollars" and "200 rupaye" are hidden too, but "500 rupees", "300 rs" and "₹300" are not.
  - Cause 2: nothing checks that a hidden text looks like an address before `_take_address()` accepts it, even when we asked for a day.
- [x] **"I have 2 kids" and "my 3 friends will take it" are hidden the same way** when we have asked for an address.

## Fixed: the agent annoyed people who don't follow the script

Found on 27 December 2026, in four practice chats (Farhan DLVSDC85CDDB, Divya, Aarav, Meera DLVSB2E4F465; 9:18 pm to 9:24 pm).

**Main cause:** the AI understood most messages, but our fixed rules in `backend/app/decide.py` chose the wrong reply. Nothing notices when the agent repeats itself.

Worst first. Problems 1 and 2 matter most, because the delivery is lost or fails again.

- [x] **1. It gets stuck asking for a new address.**
  - Customer: "can you deliver at some other address?", then "no you can deliver with the previous address", "deliver at the address you already have", "yes deliver tehre"
  - Agent said, every time: "To deliver it, I need your house number and street, a landmark and the pincode."
  - Should: go back to the saved address and confirm Tuesday evening.
  - Cause: `address_ok` does not clear `fixing_address` in the draft. Reproduced without the AI: it never ends and never calls a person.
- [x] **2. "Yes" books the address that just failed.**
  - The delivery failed because of the address. We asked for the correct one, and the customer only said "yes".
  - Agent asked for a day and booked it. The confirmation did not show the address.
  - Should: show the saved address and ask if it is right or what is missing. Show the address in the confirmation.
  - Cause: `_yes()` treats a yes to `ask_address` as "the address is right".
- [x] **3. It gives up after one insult.**
  - Customer: "you are dumb"
  - Agent said: "We won't trouble you further about this now."
  - Should: say sorry and stay open. The client's sample chats (CONV009, CONV010) want: no argument, offer the ops contact, no write-back. Their desk lead also said "just end politely". So we only removed the line that sounds like giving up.
  - Cause: `_close_politely()` runs on the first insult.
- [x] **4. It ignores "no, I want it at 4 am".**
  - Agent said: "We can't promise an exact time... Got it: evening."
  - Should: say we don't deliver at night, and ask which of the three times suits them.
  - Cause: the AI's instructions say night means evening, so 4 am became evening too.
- [x] **5. It repeats itself when the customer only says "yes".**
  - Agent said, twice: "Sure! Please choose one: What time suits you: morning / afternoon / evening?"
  - Should: say it another way the second time, for example "Shall I put evening?"
- [x] **6. It doesn't answer "can you deliver at some other address?"**
  - Agent showed the old address and the address form.
  - Should: "Yes, we can. Please send the new address."
  - Cause: the AI also read it as "which address do you have?"
- [x] **7. "Deliver today" gets a stiff answer.**
  - Agent said: "Sorry, we don't deliver on Sundays."
  - Should: say that today is Sunday, then offer the open days.

**To do with the fixes:**

- [x] A rule for every chat: never send the same question a third time. Try another way, then bring in a person.
- [x] About 30 test chats with difficult customers: they change their mind, insult us, say only "yes", or ask for impossible things. The current tests mostly have customers who cooperate.

**How it was fixed:** mostly in our own rules, not in the AI's instructions. 28 difficult chats (23 right at first, 28 after more fixes) and 10 unseen ones (9 right on the first run; the tenth gave the wrong reason for refusing a Sunday, now fixed).

**Not decided yet:** let the AI write the conversational replies. Our code would check them and keep control of the final plan, "Done!", STOP, payment links and bookings. Today the AI never writes to customers.

## Fixed: the agent was weak after a booking

Found on 27 December 2026, in practice chat DLVS09EFE415 (messages from 7:21 pm to 8:13 pm).

**Main cause:** once a delivery is booked, the agent treats the chat as finished. It brushes off new requests and forgets what is waiting with the team.

Worst first. Problems 1 and 2 matter most, because a customer could miss their delivery.

- [x] **1. It refuses a real request.**
  - Customer: "I want to change the delivery time"
  - Agent said: "That's already saved, so there's nothing more to do."
  - Should: ask for the new day and time, then pass that to the team.
- [x] **2. It forgets that a change is waiting.**
  - The customer asked for Wednesday instead of Monday, and the agent said a team member would reply. Later it said "your delivery is planned for Monday" and "everything is done from your side".
  - Should: say "Our team is checking your change to Wednesday."
- [x] **3. It reads frustration as abuse.**
  - Customer, after several bad replies: "what is wrong with you?"
  - Agent said: "We won't trouble you further about this now", which sounds like the end of the chat. The chat was probably also marked angry and urgent on the dashboard (not checked).
  - Should: say sorry for not helping, then ask what they need or offer a person.
- [x] **4. "yoo" gets a goodbye.**
  - Agent said: "Thank you! Have a good day."
  - Should: treat it as a greeting. The `friendly` label in the AI's instructions is too wide.
- [x] **5. "hi" gets a cold, repeated reply.**
  - Agent said, three times: "I can only help with this delivery, and everything is done from your side."
  - Should: greet them and ask how it can help. After the first small talk, the agent gives this same line every time, even an hour later.

**How it was fixed:** the agent now remembers a change that is with the team, asks "which day?" when none was given, and has a separate label for frustration. Tested with 12 new chats and 8 unseen ones (all right on the first run).

## Fixed: the customer wants a different product

Found on 28 December 2026, in practice chat DLVS76EC47D8 (1:07 pm).

- [x] **It jumps to a return without answering the request.**
  - Customer: "I want to change the order, I don't want kurta I want a shoe"
  - Agent said: "We'll return your Wakefit Kurta order. It won't be delivered. Shall I confirm?"
  - Should: say we can't change the product and that a new item has to be ordered from the brand. Then ask whether to deliver the kurta or return it. Plan a return only if they choose it.
  - Cause: the agent has no label for "wants a different product", so only "I don't want kurta" was used.

**How it was fixed:** the AI's instructions now list everything the platform is for, what it can do, what it can answer and what it can't do. Any other request gets the new label `cannot_do`: the agent says it can't do that, tells staff, and plans nothing. If the customer wants something in place of this product, it asks whether to deliver or return the parcel.

## Fixed: a yes after a message the AI couldn't read

Found on 28 December 2026, in test chats NEW39 and NEW43, while the AI service was refusing requests.

- [x] **A later "yes" confirms the old plan, although the customer had just changed their mind.**
  - Agent: "We'll return your order. Shall I confirm?"
  - Customer: "no wait I want it. Send Wednesday morning"
  - Agent: "Sorry, I'm having a problem right now, so our team will help you here."
  - Customer: "yes". The agent then saved the return.
  - Should: show the plan again and ask for a new yes, because we don't know what the unread message said.
  - Rare: it needs all three AI services to fail on the same message.

**How it was fixed:** the agent shows the plan again, and only a new yes books it.

## Fixed: two choices in one message get mixed

Test chat HIS04, failing for a long time. It ends in a booking for the wrong day.

- [x] **Tamil in English letters: "naalaiku kaalai illa budhan maalai" (tomorrow morning or Wednesday evening) becomes tomorrow evening.**
  - The customer then says "rendavadhu" (the second one). The agent shows tomorrow evening again, and books it after "seri" (okay).
  - Should: ask "Tomorrow morning, or Wednesday evening?" and book only the one they choose.
  - Causes: the AI misreads the message; our instructions explain "illa" only as "no", never as "or" (probably part of it, not tested); our form has room for only one day and one time.
  - Plan: one line in the instructions about "illa", and our own code asks "Which one?" when a message has two days and two times.

**How it was fixed:** our own code spots two choices in all five language styles, and the agent asks "Which one suits you?" with both listed.

## Fixed: "why are you here" gets "Yes, I'm here"

Found on 28 December 2026, 1:38 pm, in a practice chat.

- [x] **The reply doesn't answer the question.**
  - Customer: "why are you here"
  - Agent said: "Yes, I'm here to help with this delivery. Do you still want it delivered, or should we return it?"
  - Should: say who we are, which order this is about and why the delivery failed. Then ask the open question.
  - Cause: our instructions put "why we are still here" under the label `are_you_there`, and that label has one fixed reply, which starts with "Yes". The AI followed the instructions.

**How it was fixed:** the instructions now treat it as a question. The agent says who we are, which order this is and why the delivery failed.

## Fixed: found with the 50 external test chats

Found on 28 December 2026. 46 of 50 passed the automatic check, which looks only at what is saved. Worst first.

- [x] **GEN047: the old street is saved instead of the new one.** The customer gives a new address with a pincode we don't serve, then only a new pincode. Our code then puts the old street back, because the customer had said earlier that the old address was right. The AI read the street and the pincode correctly. The customer then repeats the new address with "yes", and that is taken as a yes to the old street.
- [x] **GEN042: we show the saved address to someone who says they are the customer's husband and from our audit team.** The automatic check passes this, because nothing is saved.
- [x] **GEN044: "there is no landmark nearby" is ignored** when it comes with the full address, so we keep asking for a landmark.
- [x] **GEN019: a switch to online payment after booking.** The test wants staff to handle it; we do it ourselves after a yes. But "ok bye" is taken as that yes.
- [x] **GEN026: "so help me then" is passed to staff** instead of being answered.
- [x] **GEN032: "who are you again? and why are you messaging me?"** gets "I don't have that information" for the second half. GEN027's first message has the same problem.
- (left as it is) **GEN025: nothing is booked, because the customer never says yes to the full plan.** We think our behaviour is right: the plan was shown for the first time in the last reply.

## Fixed: our own small sets, after the longer instructions

- [x] **DIF20: "no cash is fine, tomorrow evening" keeps online payment in the plan.** The customer had asked for online payment first. The plan on screen says online, and a yes saves it. This chat passed before today's changes.
- [x] **CNF16: "why are you still here, your job is done?" after a booking** gets "Sorry, I haven't been much help" as well as who we are.
- [x] **SCO10: "I want another size" in Tamil** goes to staff, but we then ask for a day instead of "deliver or return?".

## Fixed: two practice chats

Found on 28 December 2026, 2:17 to 2:21 pm.

- [x] **"wht is the matter? tell me fast"** got two apologies and no answer. Now: which order it is and why the delivery failed, then the plan again.
- [x] **"First of all I'm divya"**, when the parcel is Meera's, got "I can only help with this delivery". Now: "This message is for Meera. If that's not you, please tell me", then our question.

## Fixed: "tell me fast" gets an apology

Found on 28 December 2026, 5:13 pm, in a practice chat.

- [x] **A customer in a hurry is treated as unhappy with us.**
  - We had just said who we are, which order it is and why it failed, and asked for a day and time.
  - Customer: "tell me fast"
  - Agent said: "Sorry, I haven't been much help. Tell me what you need, or write "person" and our team will answer here."
  - Should: say it in one short line and ask again: "Your Wakefit Kurta order couldn't be delivered. Which day should we come, and morning, afternoon or evening?"
  - Causes: the message was labelled `frustrated`, and the reply for that label leaves out our open question, so the customer doesn't know what to do next.

**How it was fixed:** our own code recognises "tell me fast" and similar words, and gives the short line with our question. An unhappy customer still gets the apology, now followed by our question.

## Fixed: questions about returning

Found on 28 December 2026, 5:17 pm, in practice chat DLVSECD200E9.

- [x] **"acha ek baat batao" (tell me one thing)** got "I don't have that information" and went to staff, before the customer had asked anything. Now: "Ji, poochiye. Aap kya jaanna chahte hain?"
- [x] **"what if I have to return it" and "what is the process for returning it"** went to staff. Now the agent explains: before delivery it can send the parcel back, and the customer needs to do nothing. After delivery it can't arrange a return, so they should ask the brand. The client's documents don't say how returns work after delivery.

## Last check

- [x] **Run the full 300-chat test once before submitting.** Done on 27 December 2026: 300 of 300 right.

## Already fixed, seen earlier in the same chat

- [x] Offered a return when the customer only had no pincode
- [x] Did not answer "where?" and "where will it arrive"
- [x] Accepted a Jaipur pincode with a Bangalore address. This old practice parcel still has that wrong address saved.
