# Discovery note: Dellivery NDR rescue pilot

**Sources:** client brief, kick-off call, TMS docs, 2,000 sample NDR events, 300 sample conversations.
**Terms:** NDR = failed delivery report. RTO = parcel returned to the seller. TMS = Dellivery's parcel system.

## 1. The problem

About 18% of cash-on-delivery (COD) shipments fail on the first attempt. Each one that becomes an RTO costs the brand Rs 150 to 200, and brands are leaving over it. The desk reaches only about 35% of these customers, usually after the courier has marked the parcel for return. **We need to reach customers sooner, and fix the problem in the same chat.**

## 2. Users

| User | What they need |
|---|---|
| Customer | A quick fix in their own language, and no spam |
| NDR desk (Fatima, 40 people) | See every chat, take over, and handle only the cases that need a person |
| Ops head (Ritu) | Fewer RTOs, rescue numbers, cost per rescue |
| TMS team (Karan) | No overload and no duplicate bookings |
| Courier | The correct address and slot before the next run |
| Brand | Fewer returns, and no promises it didn't approve |

## 3. Today and with the pilot

**Today:** delivery fails → desk calls from a spreadsheet → about 35% are reached → many parcels are already marked for return.

**Pilot:** delivery fails → agent messages the customer within 30 minutes → agrees and confirms a fix → updates the TMS once → staff step in where needed.

**What the sample events show**

| Failure reason | Share | Main fix |
|---|---|---|
| Not reachable | 38% | New slot |
| Address issue | 23% | House number, landmark and checked pincode |
| Later delivery requested | 14% | New slot |
| Refused or "not ordered" | 13% | Ask once, then return if confirmed |
| Cash not ready | 12% | Switch to prepaid |

Language is blank for 31% of customers and Hinglish is never recorded, so the agent must follow the language the customer writes in.

## 4. Success metrics

| Metric | Today | 4-week target | How we measure it |
|---|---|---|---|
| RTO rate, pilot brands | 31% | Below 24% | Returned ÷ total shipments (base to be confirmed, see section 7) |
| Re-attempt success | Not given | Above 70% | Delivered re-attempts ÷ re-attempts made |
| Median time to resolve | Not given | Under 2 hours | First message to final result |
| First message sent | Not given | Within 30 minutes | Failed attempt to first message |
| Cost per rescue | Not given | Rs 10 or less | AI cost ÷ rescued shipments |
| Duplicate bookings | At least one past case | 0 | TMS check |
| Messages after STOP | Not given | 0 | Message history |

During the build, "rescued" means the customer agreed to a fix and the TMS was updated. In a real rollout it should mean **delivered**. The sandbox cannot prove the RTO or re-attempt targets; only a live pilot can.

## 5. Scope

**We will build**
- Chats for all five failure reasons in English, Hindi, Hinglish and Tamil
- New slots, address fixes with a pincode check, prepaid switch, confirmed returns and opt-out
- One reminder, then handover to the desk
- Safe TMS updates and a full history for each shipment
- A staff screen with filters, takeover and metrics

**We will not build in this pilot**

| Left out | Why |
|---|---|
| Real WhatsApp messages | Needs business approval; a web chat proves the same flow |
| Refunds, discounts, free delivery | Not allowed |
| Collecting payments | The TMS already sends the payment link |
| Courier app or route changes | The courier app reads from the TMS |
| Automatic changes after a booking is made | Risk of double-booking; a person handles these |

**If time allows:** settings for each brand, and voice calls to customers who don't reply.

## 6. Risks

| Risk | What we do about it |
|---|---|
| **Double booking** when the TMS saves an update but its reply is lost | One request number per agreed fix, saved first and reused on every retry |
| **TMS limits and failures** (30 requests a minute, random errors) | Queue requests with live chats first, retry with waits, alert staff if it keeps failing |
| **Missed failures**, as TMS alerts drop events | Check the TMS regularly |
| **Wrong date or address** | Fixed rules for dates and pincodes; repeat the exact details and wait for a yes |
| **Private details reaching the AI provider** | Hide names, phones and addresses first; use a paid service that does not train on our data |
| **Unapproved promises** | Check every outgoing message and block offers |
| **Messages after STOP** | Check for STOP first, cancel reminders, block all later messages |
| **Sample chats are too simple** (130 distinct scripts in 300) | Add our own difficult test chats |

**Remaining risk:** no tool will spot every address typed in free text. We will measure and report how many are missed. **Legal should accept that level before real customers are contacted.**

## 7. Open questions

| Question | Who | Our assumption for now |
|---|---|---|
| What is the 31% RTO rate measured against? Only 18% of COD shipments fail first time, so both figures can share a base only if pilot brands are far worse than average. | Ritu | Record both counts and report the rate either way |
| After an address fix, should we also book a re-attempt? | Ritu, Karan | Save the address, ask for a slot, book only if given |
| Does a second booking replace the first? | Karan | No, so send changes to a person |
| How long do we wait before the reminder, and which hours may we message? | Ritu, Legal | Both are settings; no night-time messages |
| Does STOP cover one shipment or all of a customer's shipments? | Legal | All of them |
| Does the Rs 10 include WhatsApp fees and staff time? | Ritu | No; report AI cost separately |
