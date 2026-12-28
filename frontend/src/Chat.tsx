import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Call } from "./Call";
import { Mark } from "./Page";
import "./chat.css";

type Message = { id: number; sender: "agent" | "customer" | "staff"; text: string; at: string;
  llm_saw?: string; understood?: Record<string, unknown> };
type Event = { at: string; what: string; detail: string };
type ChatData = { brand: string; language: string; demo: boolean; voice: boolean; ringing: boolean; messages: Message[] };

const show = (options: Intl.DateTimeFormatOptions) => (at: string) =>
  new Date(at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", ...options });
const LANGUAGES: Record<string, string> = {
  en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil", tanglish: "Tamil in English letters" };
const time = show({ hour: "numeric", minute: "2-digit" });
const day = show({ weekday: "long", day: "numeric", month: "long" });

/** "ADDRESS_ISSUE" and "2026-12-28 evening" become words a visitor can read. */
function readable(detail: string) {
  const booked = /^(\d{4}-\d\d-\d\d) (\w+)$/.exec(detail);
  if (booked) return `${day(`${booked[1]}T12:00:00+05:30`)}, ${booked[2]}`;
  const words = /^[A-Z_]+$/.test(detail) ? detail.toLowerCase().replaceAll("_", " ").replace(/\bcod\b/, "COD") : detail;
  return LANGUAGES[detail] ?? words[0].toUpperCase() + words.slice(1);
}

export function Chat({ id }: { id: string }) {
  const [chat, setChat] = useState<ChatData>();
  const [text, setText] = useState("");
  const [sending, setSending] = useState("");  // the message on its way, shown at once
  const [error, setError] = useState("");
  const [history, setHistory] = useState<Event[]>([]);  // demo only
  const [behind, setBehind] = useState(false);  // on a phone the panel opens with a button
  const [calling, setCalling] = useState(false);
  const closeCall = useCallback(() => setCalling(false), []);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      setChat(await api<ChatData>(`/chat/${id}`));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, [refresh]);

  const ringing = chat?.ringing;
  useEffect(() => { if (ringing) setCalling(true); }, [ringing]);

  const count = chat?.messages.length ?? 0;
  const demo = chat?.demo;
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [count, sending]);
  useEffect(() => {
    if (demo) api<Event[]>(`/demo/chats/${id}/history`).then(setHistory, () => {});
  }, [id, count, demo]);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    const message = text.trim();
    if (!message || sending) return;
    setSending(message);
    setText("");
    try {
      await api(`/chat/${id}/messages`, { text: message });
      await refresh();
    } catch (e) {
      setText(message);  // so nothing they typed is lost
      setError((e as Error).message);
    } finally {
      setSending("");
      box.current?.focus();
    }
  }

  async function stayQuiet() {
    try {
      await api(`/voice/${id}/ring`, {});
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const messages = chat?.messages ?? [];
  // The server shows their message before the reply is ready, so don't show it twice
  const arrived = messages.at(-1)?.sender === "customer" && messages.at(-1)?.text === sending;
  const events = history.filter((e) => !e.what.startsWith("Message from"));
  return (
    <div className={demo ? "stage" : "stage alone"}>
      <div className="chat">
        <header>
          {demo && <a className="back" href="/practice" aria-label="Back to the practice page">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg></a>}
          <div className="avatar"><Mark /></div>
          <div>
            <h1>Dellivery</h1>
            {chat && <p role="status">{sending ? "typing…" : `${chat.brand} order`}</p>}
          </div>
          {demo && (
            <button type="button" className="look" onClick={() => setBehind(!behind)} aria-expanded={behind}>
              {behind ? "Back to chat" : "Behind the scenes"}
            </button>)}
        </header>
        <main aria-live="polite">
          {demo && <p className="chip">This is a web demo of the chat, not the WhatsApp app.</p>}
          {messages.map((m, i) => (
            <div key={m.id} className={m.sender === "customer" ? "row mine" : "row"}>
              {(!i || day(m.at) !== day(messages[i - 1].at)) && <p className="chip">{day(m.at)}</p>}
              <div className={m.sender === "customer" ? "bubble mine" : "bubble"}>
                {m.sender === "staff" && <strong className="team">Dellivery team</strong>}
                {m.text}
                <time>{time(m.at)}{m.sender === "customer" && <span aria-hidden="true"> ✓✓</span>}</time>
                {m.understood && (
                  <details>
                    <summary>What the agent understood</summary>
                    {m.llm_saw && <p>AI saw: {m.llm_saw}</p>}
                    {Object.entries(m.understood).map(([key, value]) => (
                      <p key={key}>{key.replaceAll("_", " ")}: {String(value).replaceAll(",", ", ")}</p>))}
                  </details>)}
              </div>
            </div>))}
          {sending && !arrived && <div className="row mine"><div className="bubble mine waiting">{sending}</div></div>}
          {sending && <div className="row"><div className="bubble typing" aria-hidden="true"><i /><i /><i /></div></div>}
          <div ref={end} />
        </main>
        {error && <p className="error" role="alert">{error}</p>}
        {demo && chat.voice && !calling && !sending && messages.at(-1)?.sender === "agent" && (
          <button type="button" className="call-me" onClick={stayQuiet}>Don't reply, and get a voice call</button>)}
        {calling && <Call id={id} brand={chat?.brand ?? ""} onClose={closeCall} />}
        <form onSubmit={send}>
          <input ref={box} value={text} onChange={(e) => setText(e.target.value)} maxLength={2000}
                 placeholder="Message" aria-label="Message" autoComplete="off" autoFocus />
          <button disabled={!text.trim() || !!sending}>Send</button>
        </form>
      </div>
      {demo && (
        <aside className={behind ? "behind open" : "behind"} aria-label="Behind the scenes">
          <h2>Behind the scenes</h2>
          <p>What happened to this parcel. Open "What the agent understood" under your messages to see what the AI got.</p>
          <ol>{[...events].reverse().map((e, i) => (
            <li key={events.length - i}><time>{time(e.at)}</time><b>{e.what}</b>{e.detail && <span>{readable(e.detail)}</span>}</li>))}</ol>
          <p><a href="/practice">Start another chat</a></p>
        </aside>)}
    </div>
  );
}
