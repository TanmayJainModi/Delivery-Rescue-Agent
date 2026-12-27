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

## Last check

- [x] **Run the full 300-chat test once before submitting.** Done on 27 December 2026: 300 of 300 right.

## Already fixed, seen earlier in the same chat

- [x] Offered a return when the customer only had no pincode
- [x] Did not answer "where?" and "where will it arrive"
- [x] Accepted a Jaipur pincode with a Bangalore address. This old practice parcel still has that wrong address saved.
