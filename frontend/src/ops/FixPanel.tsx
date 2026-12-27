import { useState } from "react";
import { dayName, type Details } from "./types";

type Run = (path: string, body?: unknown) => Promise<boolean>;
type Props = { chat: Details; mine: boolean; busy: boolean; run: Run };
type Fix = "" | "slot" | "address" | "online" | "return" | "stop";

export function FixPanel({ chat, mine, busy, run }: Props) {
  const [open, setOpen] = useState<Fix>("");
  const days = Object.keys(chat.open_slots);
  const [day, setDay] = useState(days[0] ?? "");
  const [slot, setSlot] = useState("");
  const slots = chat.open_slots[day] ?? [];
  const chosen = slots.includes(slot) ? slot : slots[0];

  const go = async (path: string, body?: unknown) => { if (await run(path, body)) setOpen(""); };
  const saveAddress = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    go("fix/address", Object.fromEntries(new FormData(event.currentTarget)));
  };
  const choice = (fix: Fix, label: string) => (
    <button className="second" aria-expanded={open === fix} onClick={() => setOpen(open === fix ? "" : fix)}>{label}</button>
  );
  const told = chat.can_message ? "The customer gets a message once it is saved." : "The customer will not be messaged.";

  return (
    <section>
      <h3>Fix this delivery</h3>
      {chat.saving ? <p>An update is being saved in the TMS. We keep trying until it goes through.</p>
        : !chat.can_fix && <p>{chat.parcel.state === "rebooked" ? "Already booked. To change the booking, please check with the TMS team."
          : "This parcel is already returned or closed. Please check with the TMS team."}</p>}
      {!mine ? (chat.can_fix || chat.can_message) && <p>Take over the chat to use these.</p> : (
        <>
          <div className="fixes">
            {chat.can_fix && <>
              {choice("slot", "Book a delivery")}
              {choice("address", "Change address")}
              {chat.parcel.payment === "COD" && choice("online", "Switch to online payment")}
              {choice("return", "Return parcel")}
            </>}
            {chat.can_message && choice("stop", "Stop all messages")}
          </div>
          {open === "slot" && chat.can_fix && (
            <form className="fix" onSubmit={(e) => { e.preventDefault(); go("fix/slot", { date: day, slot: chosen }); }}>
              <label>Day<select value={day} onChange={(e) => setDay(e.target.value)}>
                {days.map((d) => <option key={d} value={d}>{dayName(d)}</option>)}</select></label>
              <label>Time<select value={chosen} onChange={(e) => setSlot(e.target.value)}>
                {slots.map((s) => <option key={s}>{s}</option>)}</select></label>
              <p>{told}</p>
              <button disabled={busy || !chosen}>Book {day && dayName(day)}, {chosen}</button>
            </form>)}
          {open === "address" && chat.can_fix && (
            <form className="fix" onSubmit={saveAddress}>
              <label>House, building and street
                <input name="line1" required minLength={3} maxLength={200} defaultValue={chat.parcel.address?.line1} /></label>
              <label>Landmark<input name="landmark" maxLength={200} defaultValue={chat.parcel.address?.landmark} /></label>
              <label>Pincode<input name="pincode" required pattern="[1-9][0-9]{5}" inputMode="numeric" title="6 digits"
                                   defaultValue={chat.parcel.address?.pincode} /></label>
              <p>This does not book a delivery day. {told}</p>
              <button disabled={busy}>Save address</button>
            </form>)}
          {open === "online" && chat.can_fix && (
            <div className="fix">
              <p>The parcel changes from cash to online payment{chat.can_message && ", and the customer gets a payment link"}. This does not book a delivery day.</p>
              <button disabled={busy} onClick={() => go("fix/online-payment")}>Switch to online payment</button>
            </div>)}
          {open === "return" && chat.can_fix && (
            <div className="fix">
              <p>The parcel goes back to {chat.brand}. You can't undo this here. {told}</p>
              <button className="danger" disabled={busy} onClick={() => go("fix/return")}>Return parcel</button>
            </div>)}
          {open === "stop" && chat.can_message && (
            <div className="fix">
              <p>Use this when the customer asks us to stop. They get one last message to confirm, then nobody can message them again.</p>
              <button className="danger" disabled={busy} onClick={() => go("opt-out")}>Stop all messages</button>
            </div>)}
        </>)}
    </section>
  );
}
