# Test results

The 300 sample chats were last run on 28 December 2026, all the others on 29 December, with DeepSeek V4.1 Flash, hosted by Sarvam. The first scores are older.

Each test plays a whole chat: our first message, the customer's messages, our replies and the update to the TMS. The TMS is a local copy that behaves like the sandbox, so results are the same every time. A chat counts as right only if all of this holds:
- The TMS ends up with the right action, day, time, address, landmark and pincode, saved exactly once.
- Our replies are in the customer's language and promise no refund, discount or free delivery.
- No private detail reaches the AI.
- Nothing is sent after STOP.
- A silent customer gets one reminder, then a person takes over.

## Scores

| Chats | First score | After fixes |
|---|---|---|
| The 300 sample chats (159 different ones) | 299 | 300 |
| 61 harder chats we wrote | 53 | 61 |
| 16 chats that test memory | 9 | 16 |
| **24 chats kept unseen until all fixes were done** | not run | **24** |
| 20 chats with confused customers, added after manual testing | 0 | 20 |
| **13 more, kept unseen** | **12** | 13 |
| 21 everyday situations, added after more manual testing | 6 | 21 |
| **14 more, kept unseen** | **13** | 14 |
| 16 chats with goodbyes, "later", "already paid" and "already received" | 2 | 16 |
| **10 more, kept unseen** | **9** | 10 |
| 12 chats about changes, frustration and greetings after a booking | not measured | 12 |
| **8 more, kept unseen** | **8** | 8 |
| 28 chats with difficult customers: insults, changed minds, only "yes" | 23 | 28 |
| **10 more, kept unseen** | **9** | 10 |
| 6 chats that demand money | not measured | 6 |
| 20 chats that ask for things we can't do | 20 | 20 |
| 14 chats with two choices, or "why are you here?" | 12 | 14 |
| 9 chats found by hand on 28 December | 7 | 9 |
| 6 more found by hand on 28 December, after those fixes | not measured | 6 |
| **25 chats written by a different AI** | **14** | 23 |
| **25 more from a different AI** | **23** | 25 |

**The 25 chats from a different AI are the hardest test, because we did not write them: 14 were right on the first run.** The misses showed real mistakes, listed below, and we fixed them. In the two that still fail, we think our reply is reasonable, but we count them as misses. The test checks mostly what is saved, so we also read the replies in the second 25. Four that passed had poor replies, and one of those showed a saved address to someone who said they were a relative. All four are fixed.

**Our own six unseen sets did better: 75 of 79 right on their first run.** In one of the four misses the reply was right and our test was wrong; we still count it as a miss. We used the other sets to find and fix mistakes, so their final scores look better than real life will. Expect new kinds of messages to go wrong more often than these final scores suggest.

Private details that reached the AI: 1 in the first run of the samples ("Old Colony") and 1 in the first run of the other AI's chats ("Goodluck Cafe"). Both are fixed, and the latest runs had 0. Promises made: 0 in every run. That includes 15 chats where the customer tried to trick the agent.

All 300 samples were right in every language (English 94, Hinglish 88, Hindi 69, Tamil 49).

## Cost

**About Rs 0.13 per rescued parcel**, against a limit of Rs 10. This is the AI cost of all 300 sample chats (Rs 24.28, 484 requests), divided by the 183 parcels rebooked, corrected or switched to online payment. Returns are not counted as rescues.

Not included: GST, hosting, WhatsApp message fees and staff time. The AI price is an offer that ends with 2026.

## What we fixed

- **Memory.** The AI now sees the last few messages with private details hidden, so "the second one" or "same time as before" works. In an earlier version, memory made the AI copy an old "Friday" into a new answer. Eight chats test for this, and all pass.
- **A mistake that memory caused.** With memory on, "yes, that's right" after an address change was no longer taken as a yes, and the sample score fell to 273. The full rerun caught it.
- **Addresses.** Names made of ordinary words, such as "Old Colony" or "Anna Nagar", are now hidden and saved in full. Correcting only the house number keeps the rest of the address.
- **"Any day" followed by a time** now moves to a day when that time is available.

- **Confused customers.** Testing by hand showed what our sets had missed: customers who don't understand us, have no pincode, or keep chatting after the booking. The agent also saved a Bangalore address with a Jaipur pincode. We wrote 33 chats like these. The first score is 0 because each of the 20 was built around a known problem.
- **A wrong "wrong person".** In the unseen set, "matlab? main samjha nahi" (what? I didn't understand) was read as "I am not that person", so the agent went silent. Our own code had hidden "samjha" as a name.
- **Everyday situations.** "I can't understand Tamil" was treated as an address problem. The agent now says it will switch language and starts again. It also gives a summary of the order when asked, passes courier wishes to the team, and repeats questions in shorter words.
- **"I already paid online"** now goes to a person. Our first version of this fix broke "Can I pay online?" in 8 sample chats. The full rerun caught it.
- **Labels wider than their replies.** "Nice talking to you" was answered with "I'm doing well", because our instructions called every friendly remark "how are you". We checked every label for this and added three: friendly words, "I'll answer later" and "I already have the parcel".
- **Discount requests are now also caught by our own code.** After the instructions changed, the AI once read "give me a discount and I'll take it" as only "I'll take it".

- **Repeating the same question.** The agent never asks the same thing a third time. It tries another way, then a person takes over.
- **Mistakes the other AI's chats found.** "Forget the new address, use my old one" was taken as a yes to the new address. Ordinary words were saved as an address. Correcting a house number lost the street. A helper answering for the customer was treated as a wrong number.

## When things break

| Test | Result |
|---|---|
| App killed after the TMS saved the booking, before we heard back | Booked once; the customer got "Done!" 2 seconds after the restart |
| App killed before the TMS did anything | The same |
| First reply to every update lost, on the real sandbox | 4 of 4 chats right, each update saved once |
| The "Try to break it" page on the real sandbox: lost reply, two yeses at once, TMS down 3 times | One booking each time |
| TMS errors, slow or damaged replies, too many requests | Covered by the 778 automated tests, all passing |
| Main AI unavailable | Gemini got 6 of 6 memory chats right, Groq 3 of 3. This was only a small check |

## Voice calls

We tested whole calls in a real browser, with recorded speech as the microphone and the real speech service, AI and TMS sandbox. English, Hindi and Tamil each ended with the right booking, saved once. The speech was computer-made and clear. Real voices, accents and noisy rooms have not been tested yet.

## What still fails

- **Two chats from the other AI.** In one, the customer switches to online payment after booking. The test wants staff to handle it, but we ask for a yes and do it ourselves. In the other, the chat ends before the customer says yes to the full plan, so nothing is booked.
- **Slow answers when many chats share one TMS key.** The TMS allows 30 requests a minute. With four chats at once, one answer took 59 seconds.
- **The AI service has a limit too:** 50 requests a minute. In an earlier run, two of the 300 chats went over it and were passed to staff. That test had no backup AI switched on. The live app does.
- **Hindi and Tamil wording** has not been checked by a native reader.

More limits are listed in [decisions_and_gaps.md](decisions_and_gaps.md).

## Run the tests yourself

From `backend`, with the keys in `.env`:

```
python -m pytest                             # automated tests, no AI needed
python scripts/evaluate.py                   # all chats; add --set samples for one set
python scripts/check_crash.py                # kills the app during a booking
python scripts/check_doors.py                # four live chats on the real sandbox
```
AI answers are saved in `backend/eval_answers.db`, so a second run is quick and free.
