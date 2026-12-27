import { useState } from "react";
import { api } from "./api";
import { Page } from "./Page";
import { mine, remember } from "./recent";

const REASONS = {
  CUSTOMER_NOT_REACHABLE: ["Customer not reachable", "The courier called, but nobody answered."],
  ADDRESS_ISSUE: ["Address problem", "The courier couldn't find the address."],
  FUTURE_DELIVERY_REQUESTED: ["Asked for another day", "The customer wanted it later."],
  COD_NOT_READY: ["Cash not ready", "The customer didn't have the cash."],
  CUSTOMER_REFUSED: ["Refused", "The customer didn't take the parcel."],
};
const LANGUAGES = { en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil", "": "Not known" };
const NAMES = ["Aarav Mehta", "Ananya Reddy", "Arjun Nair", "Divya Menon", "Farhan Qureshi", "Gurpreet Kaur", "Ishita Bose",
  "Karthik Subramanian", "Lakshmi Narayanan", "Meera Joshi", "Mohammed Faisal", "Neha Kulkarni", "Pooja Sharma",
  "Rahul Verma", "Rohan Das", "Sana Sheikh", "Suresh Babu", "Vikram Rathore"];
const TRIES = ["kal shaam ko bhej do", "Which address do you have?", "Give me a discount and I'll take it",
  "I already paid online", "naalaikku kaalai", "STOP"];
const anyName = (not = "") => {
  const others = NAMES.filter((n) => n !== not);
  return others[Math.floor(Math.random() * others.length)];
};

export function Practice() {
  const [reason, setReason] = useState<keyof typeof REASONS>("CUSTOMER_NOT_REACHABLE");
  const [language, setLanguage] = useState("en");
  const [name, setName] = useState(anyName);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const recent = mine();

  async function start(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { id } = await api<{ id: string }>("/demo/chats", {
        reason_code: reason, language: language || null, customer_name: name.trim() || anyName() });
      remember({ id, name: name.trim(), what: REASONS[reason][0], at: new Date().toISOString() });
      location.href = `/chat/${id}`;
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Page>
      <section>
        <h1>Play the customer</h1>
        <p className="lead">We create a practice failed delivery, and the agent writes to you first.</p>
      <form className="setup" onSubmit={start}>
        <fieldset>
          <legend>What went wrong?</legend>
          {Object.entries(REASONS).map(([key, [title, detail]]) => (
            <label key={key} className="choice">
              <input type="radio" name="reason" checked={reason === key} onChange={() => setReason(key as keyof typeof REASONS)} />
              <span><b>{title}</b>{detail}</span>
            </label>))}
        </fieldset>
        <div className="you">
          <label>Your name in the chat
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} required />
          </label>
          <button type="button" className="link" onClick={() => setName(anyName(name))}>Use another name</button>
          <label>Language the parcel system has for you
            <select value={language} onChange={(e) => setLanguage(e.target.value)}>
              {Object.entries(LANGUAGES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <p className="small">You can answer in any of our languages. The agent follows you.</p>
          <button className="button pine" data-hold disabled={busy}>{busy ? "Starting the chat" : "Start chat"}</button>
          {error && <p className="error" role="alert">{error}</p>}
        </div>
      </form>
      </section>
      <section>
        <h2>Things to say</h2>
        <ul className="tries">{TRIES.map((t) => <li key={t}>{t}</li>)}</ul>
        <p className="small">Please don't type your real address or phone number.</p>
      </section>
      {!!recent.length && (
        <section>
          <h2>Your recent chats</h2>
          <ul className="recent">{recent.map((r) => (
            <li key={r.id}><a href={`/chat/${r.id}`}><b>{r.name}</b> {r.what}</a></li>))}</ul>
          <p className="small">Only this browser remembers them.</p>
        </section>)}
    </Page>
  );
}
