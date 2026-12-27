import { Fragment, useEffect, useRef, useState } from "react";
import { FixPanel } from "./FixPanel";
import { dayName, language, moment, plain, readable, STATUS, time, waited, type Details, type Wrong } from "./types";

type Act = (path: string, body?: unknown) => Promise<void>;
type Props = { chat: Details; me: string; act: Act; close: () => void };

const SENDER = { agent: "Agent", staff: "Team", customer: "Customer" };

export function ChatView({ chat, me, act, close }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const messages = useRef<HTMLDivElement>(null);
  const mine = chat.taken_by === me;

  useEffect(() => {
    messages.current?.scrollTo(0, messages.current.scrollHeight);
  }, [chat.messages.length]);

  /** Returns whether it worked, so a form knows if it may clear itself. */
  async function run(path: string, body?: unknown) {
    setBusy(true);
    setError("");
    try {
      await act(path, body);
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const takeOver = <button disabled={busy} onClick={() => run("take")}>
    {chat.taken_by ? `Take over from ${chat.taken_by}` : "Take over"}</button>;
  return (
    <>
      <main className="conversation">
        <header>
          <button className="quiet back" onClick={close}>All chats</button>
          <div>
            <h2>{chat.name}</h2>
            <p><span className={`dot ${chat.status}`} />{chat.taken_by ? (mine ? "You have this chat. The agent is silent." : `${chat.taken_by} has this chat. The agent is silent.`)
              : chat.opted_out ? "Opted out" : STATUS[chat.status]}{chat.practice && " (practice chat)"}</p>
          </div>
          <div className="buttons">
            {!!chat.staff_reasons.length && (!chat.taken_by || mine) &&
              <button className="second" disabled={busy} onClick={() => run("handled")}>Mark as handled</button>}
            {mine ? <button className="second" disabled={busy} onClick={() => run("give-back")}>Give back to agent</button>
              : !chat.can_message && takeOver}
          </div>
        </header>
        {!!chat.staff_reasons.length && (
          <ul className={chat.opted_out ? "why pink" : "why yellow"} aria-label="Why this needs a person">
            {chat.staff_reasons.map((r) => <li key={r.reason}>{r.reason} <time>{waited(r.since)} ago</time></li>)}
          </ul>)}
        <div className="messages" ref={messages} tabIndex={0} role="log" aria-label="Messages">
          {!chat.messages.length && <p className="empty">Nothing was sent to this customer.</p>}
          {chat.messages.map((m, i) => (
            <Fragment key={m.id}>
              {(!i || dayName(m.at) !== dayName(chat.messages[i - 1].at)) && <h3 className="day">{dayName(m.at)}</h3>}
              <div className={`message ${m.sender}`}>
                <p>{m.text}</p>
                <small>{SENDER[m.sender]}, {time(m.at)}</small>
                {!!m.read_as.length && (
                  <details>
                    <summary>What the agent understood</summary>
                    {m.read_as.map((line) => <p key={line}>{line}</p>)}
                    {m.ai_saw && <p>The AI saw: {m.ai_saw}</p>}
                  </details>)}
                {m.sender === "agent" && <WrongMark wrong={m.wrong} busy={busy}
                  save={(body) => run(`messages/${m.id}/wrong`, body)} />}
              </div>
            </Fragment>))}
        </div>
        {error && <p className="problem" role="alert">{error}</p>}
        {!chat.can_message ? <p className="closed pink">Do not message. This customer said STOP.</p>
          : mine ? <Reply busy={busy} send={(text) => run("messages", { text })} />
          : <div className="closed">
              <p>{chat.taken_by ? `${chat.taken_by} is answering this customer.` : "The agent is answering this customer."}</p>
              {takeOver}
            </div>}
      </main>

      <aside className="parcel" aria-label="Parcel">
        <Glance chat={chat} />
        <FixPanel chat={chat} mine={mine} busy={busy} run={run} />
        <Parcel chat={chat} />
        <section>
          <h3>History</h3>
          <ol className="events">{[...chat.history].reverse().map((e, i) => (
            <li key={i}><time>{moment(e.at)}</time><b>{e.what}</b>{e.detail && <span>{readable(e.detail)}</span>}</li>))}</ol>
        </section>
      </aside>
    </>
  );
}

/** The whole chat in a few lines, for someone who has just opened it. */
function Glance({ chat }: { chat: Details }) {
  const s = chat.summary;
  return (
    <section className="glance">
      <h3>At a glance</h3>
      {!!s.next.length && (
        <div className={chat.opted_out ? "pink" : "yellow"}>
          <b>What to do next</b>
          <ul>{s.next.map((step) => <li key={step}>{step}</li>)}</ul>
        </div>)}
      <dl>
        <dt>Customer</dt><dd>{s.wants ? <>{s.wants.what}. <q>{s.wants.text}</q></> : "Has not asked for anything yet"}</dd>
        {s.agreed && <><dt>Said yes to</dt><dd>{s.agreed}</dd></>}
        {s.discussed && <><dt>Not confirmed yet</dt><dd>{s.discussed}</dd></>}
        {s.missing && <><dt>Still needed</dt><dd>{s.missing}</dd></>}
        <dt>In the TMS</dt><dd>{s.tms}</dd>
      </dl>
    </section>
  );
}

function WrongMark({ wrong, busy, save }: { wrong: Wrong | null; busy: boolean; save: (body: unknown) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  if (wrong) return (
    <div className="marked">
      Marked as wrong by {wrong.by}{wrong.note && `: ${wrong.note}`}{" "}
      <button className="quiet" disabled={busy} onClick={() => save({ wrong: false })}>Undo</button>
    </div>);
  if (!open) return <button className="quiet mark" onClick={() => setOpen(true)}>Wrong reply?</button>;
  return (
    <form className="marking" onSubmit={async (e) => { e.preventDefault(); if (await save({ note })) { setOpen(false); setNote(""); } }}>
      <label>What is wrong with it? You can leave this empty.
        <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} autoFocus /></label>
      <div><button disabled={busy}>Mark as wrong</button> <button type="button" className="quiet" onClick={() => setOpen(false)}>Cancel</button></div>
      <p>Only the team sees this.</p>
    </form>);
}

function Reply({ busy, send }: { busy: boolean; send: (text: string) => Promise<boolean> }) {
  const [text, setText] = useState("");
  async function submit(event?: React.FormEvent) {
    event?.preventDefault();
    if (text.trim() && !busy && await send(text)) setText("");
  }
  return (
    <form className="reply" onSubmit={submit}>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={2000} autoFocus
                placeholder="Write to the customer" aria-label="Write to the customer"
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }} />
      <button disabled={busy || !text.trim()}>Send</button>
    </form>
  );
}

function Parcel({ chat }: { chat: Details }) {
  const p = chat.parcel;
  const address = p.address ?? {};
  return (
    <section>
      <h3>{p.items.join(", ") || "Parcel"}</h3>
      <dl>
        <dt>Brand</dt><dd>{chat.brand}</dd>
        <dt>Parcel number</dt><dd>{chat.awb}</dd>
        <dt>Payment</dt><dd>{p.payment === "COD" ? `₹${p.amount} cash on delivery` : "Online"}</dd>
        <dt>Failed</dt><dd>{plain(chat.reason)}, attempt {p.attempt}, {moment(p.failed_at)}</dd>
        {p.remark && <><dt>Courier wrote</dt><dd>{p.remark}</dd></>}
        <dt>Phone</dt><dd>{p.phone}</dd>
        <dt>Address</dt><dd>{["line1", "landmark", "city", "pincode"].map((k) => address[k]).filter(Boolean).join(", ")}</dd>
        <dt>Language</dt><dd>{language(chat.language)}</dd>
      </dl>
    </section>
  );
}
