import { useState } from "react";
import { cost, inSentence, LIMIT, length, moment, percent, PERIOD, plain, rupees, STATUS, waited,
  type List, type Numbers, type Period, type Status, type WrongReply } from "./types";

type Props = { numbers: Numbers; period: Period; setPeriod: (p: Period) => void; wrong: WrongReply[]; list: List; filtered: boolean; show: (id: string) => void; pick: (status: Status) => void };

/** The start page: who to help first, then how the desk is doing. */
export function Overview({ numbers: n, period, setPeriod, wrong, list, filtered, show, pick }: Props) {
  const next = list.chats.find((c) => c.status === "needs_person");
  const statuses = (Object.keys(STATUS) as Status[]).filter((s) => list.counts[s]);
  const total = statuses.reduce((sum, s) => sum + (list.counts[s] ?? 0), 0);
  return (
    <main className="overview">
      {next?.waiting_since ? (
        <section className="next">
          <div>
            <h2>{next.urgent ? `Urgent: ${next.name} has waited ${waited(next.waiting_since)}`
              : `${next.name} has waited longest: ${waited(next.waiting_since)}`}</h2>
            <p>{next.staff_reasons.at(-1)?.reason}. {next.brand}, {inSentence(next.reason)}.</p>
          </div>
          <button onClick={() => show(next.id)}>Open this chat</button>
        </section>
      ) : <section className="next calm"><h2>{filtered ? "No chat matching your filters needs a person." : "Nobody is waiting for a person right now."}</h2></section>}

      {!!total && (
        <section>
          <h2>Where the {filtered ? "matching " : ""}chats are now</h2>
          <div className="bar" aria-hidden="true">
            {statuses.map((s) => <i key={s} className={s} style={{ flexGrow: list.counts[s] }} />)}
          </div>
          <ul className="legend">{statuses.map((s) => (
            <li key={s}><button onClick={() => pick(s)}><i className={s} />{STATUS[s]} <b>{list.counts[s]}</b></button></li>))}</ul>
        </section>)}

      <section>
        <div className="heading">
          <h2>Results</h2>
          <div className="tabs" role="group" aria-label="Chats started in">
            {(Object.keys(PERIOD) as Period[]).map((p) => (
              <button key={p} className="tab" aria-pressed={period === p} onClick={() => setPeriod(p)}>{PERIOD[p]}</button>))}
          </div>
        </div>
        {period !== "all" && <p className="hint">Chats that started in this time, with everything that happened in them since.</p>}
        <dl className="results">
          <div><dt>Contacted</dt><dd>{n.contacted}</dd><p>Customers we have messaged.</p></div>
          <div><dt>Resolved</dt><dd>{n.resolved}</dd><p>Fixed or returned.</p></div>
          <div><dt>Rescued</dt><dd>{percent(n.rescued, n.contacted)}</dd>
            <p>{n.rescued} with a fix saved in the TMS. Not delivered yet.
              {n.rescued_without_day > 0 && ` ${n.rescued_without_day} still ${n.rescued_without_day === 1 ? "has" : "have"} no delivery day.`}</p></div>
          <div><dt>Time to resolve</dt><dd>{length(n.minutes_to_resolve)}</dd><p>From our first message. The middle value of all chats.</p></div>
          <div className={(n.cost_per_rescue ?? 0) > LIMIT ? "over" : ""}><dt>AI cost per rescue</dt><dd>{cost(n)}</dd>
            <p>{rupees(n.ai_cost)} for all chats. The limit is {rupees(LIMIT)}.
              {n.unpriced_models.length > 0 && ` No price is set for ${n.unpriced_models.join(", ")}, so the real cost is higher.`}</p></div>
        </dl>
      </section>

      {n.by_reason.length > 0 && (
        <section>
          <h2>Rescued, by why delivery failed</h2>
          <table>
            <thead><tr><th>Reason</th><th>Contacted</th><th>Rescued</th><th><span className="unseen">Share rescued</span></th></tr></thead>
            <tbody>{[...n.by_reason].sort((a, b) => b.contacted - a.contacted).map((r) => (
              <tr key={r.reason}><td>{plain(r.reason)}</td><td>{r.contacted}</td><td>{r.rescued}</td>
                <td><span className="meter"><i style={{ width: percent(r.rescued, r.contacted) }} /></span>{percent(r.rescued, r.contacted)}</td></tr>))}</tbody>
          </table>
        </section>)}

      {!!wrong.length && <WrongReplies wrong={wrong} show={show} />}
    </main>
  );
}

/** Replies the team marked as wrong. Each one can become a test, so the mistake doesn't come back. */
function WrongReplies({ wrong, show }: { wrong: WrongReply[]; show: (id: string) => void }) {
  const [copied, setCopied] = useState("");
  const copy = () => navigator.clipboard.writeText(JSON.stringify(wrong.map((w) => w.test), null, 2))
    .then(() => setCopied("Copied. Paste it into a file or send it to the developer."),
          () => setCopied("Your browser didn't allow copying."));
  return (
    <section>
      <div className="heading">
        <h2>Replies marked as wrong ({wrong.length})</h2>
        <button className="second" onClick={copy}>Copy for testing</button>
      </div>
      <p className="hint" role="status">{copied || "Copying hides the private details we recognised. Read it before you share it."}</p>
      <ul className="wrongs">{wrong.map((w) => (
        <li key={w.id}>
          {w.customer && <p><b>Customer:</b> {w.customer}</p>}
          <p><b>Agent:</b> {w.reply}</p>
          {w.note && <p><b>What's wrong:</b> {w.note}</p>}
          <small>{w.name}. Marked by {w.by}, {moment(w.at)}. <button className="quiet" onClick={() => show(w.chat)}>Open chat</button></small>
        </li>))}</ul>
    </section>
  );
}
