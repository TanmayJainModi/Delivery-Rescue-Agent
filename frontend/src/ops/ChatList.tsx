import { useState } from "react";
import { inSentence, language, plain, STATUS, waited, type List, type Status, type Summary } from "./types";

export type Filters = { status: string; brand: string; reason: string; language: string; search: string; practice: boolean };
type Props = { list?: List; filters: Filters; change: (f: Filters) => void; open: string; show: (id: string) => void };

const WHO = { agent: "Agent: ", staff: "Team: ", customer: "" };

export function ChatList({ list, filters, change, open, show }: Props) {
  const [more, setMore] = useState(false);
  const set = (changed: Partial<Filters>) => change({ ...filters, ...changed });
  const counts = list?.counts ?? {};
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const pick = (key: "brand" | "reason" | "language", title: string, label: (v: string) => string) => (
    <label>{title}
      <select value={filters[key]} onChange={(e) => set({ [key]: e.target.value })}>
        <option value="">All</option>
        {list?.options[key].map((v) => <option key={v} value={v}>{label(v)}</option>)}
      </select>
    </label>
  );
  const status = (value: string, label: string, count: number) => (
    <button key={value} className="tab" aria-pressed={filters.status === value} onClick={() => set({ status: value })}>
      {label} <b>{count}</b>
    </button>
  );
  const extra = [filters.brand, filters.reason, filters.language].filter(Boolean).length;
  const filtered = extra || filters.status || filters.search;
  const chats = list?.chats ?? [];
  const waiting = chats.filter((c) => c.status === "needs_person");
  const rest = chats.filter((c) => c.status !== "needs_person");
  const group = (title: string, some: Summary[]) => !!some.length && (
    <>
      <h2>{title}</h2>
      <ul>{some.map((c) => <Slip key={c.id} chat={c} open={c.id === open} show={show} />)}</ul>
    </>
  );
  return (
    <nav className="list" aria-label="Chats">
      <div className="filters">
        <div className="find">
          <input type="search" value={filters.search} onChange={(e) => set({ search: e.target.value })}
                 placeholder="Name or parcel number" aria-label="Search by name or parcel number" />
          <button className="second" aria-expanded={more} onClick={() => setMore(!more)}>Filters{extra ? ` (${extra})` : ""}</button>
        </div>
        {more && (
          <div className="more">
            {pick("reason", "Why it failed", plain)}
            {pick("brand", "Brand", (v) => v)}
            {pick("language", "Language", language)}
            <label className="practice">
              <input type="checkbox" checked={filters.practice} onChange={(e) => set({ practice: e.target.checked })} />
              Include practice chats
            </label>
          </div>)}
        <div className="tabs" role="group" aria-label="Status">
          {status("", "All", total)}
          {(Object.keys(STATUS) as Status[]).filter((s) => counts[s] || filters.status === s)
            .map((s) => status(s, STATUS[s], counts[s] ?? 0))}
        </div>
      </div>
      <div className="slips">
        {group("Needs a person, urgent first", waiting)}
        {group(waiting.length ? "Other chats, newest first" : "Newest first", rest)}
        {list && !chats.length && (
          <p className="empty">{filtered ? "No chats match these filters." : "No chats yet. They appear here when a delivery fails."}
            {!!filtered && <button className="quiet" onClick={() => change({ ...filters, status: "", brand: "", reason: "", language: "", search: "" })}>
              Clear filters</button>}</p>)}
      </div>
    </nav>
  );
}

function Slip({ chat, open, show }: { chat: Summary; open: boolean; show: (id: string) => void }) {
  const needsPerson = chat.status === "needs_person";
  return (
    <li>
      <a href={`/ops/${chat.id}`} className={`slip ${chat.status}${needsPerson && chat.urgent ? " urgent" : ""}`} aria-current={open || undefined}
         onClick={(e) => { if (!e.ctrlKey && !e.metaKey) { e.preventDefault(); show(chat.id); } }}>
        <span className="who">{chat.name}</span>
        {needsPerson && chat.waiting_since
          ? <span className="wait" title="Waiting for a person">{chat.urgent && "Urgent, "}{waited(chat.waiting_since)}</span>
          : <span className="state">{chat.status === "with_person" ? `With ${chat.taken_by}` : STATUS[chat.status]}</span>}
        <span className="what">{chat.brand}, {inSentence(chat.reason)}</span>
        <span className="line">{needsPerson ? chat.staff_reasons.at(-1)?.reason
          : chat.last ? WHO[chat.last.sender] + chat.last.text : "No message sent"}</span>
      </a>
    </li>
  );
}
