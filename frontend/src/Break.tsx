import { useState } from "react";
import { api } from "./api";
import { Page } from "./Page";

type Fault = "lost_reply" | "double_yes" | "tms_down";
type Result = {
  chat: string; awb: string; seconds: number; talk: { customer: string; agent: string[] }[];
  attempts: { request_number: string; result: string }[]; bookings: number; booked: { date: string; slot: string } | null;
};
const FAULTS: Record<Fault, [string, string]> = {
  lost_reply: ["Lose the reply", "The parcel system saves the booking, but its answer never reaches us. A simple app would try again and book twice."],
  double_yes: ["Say yes twice at once", "The customer's phone sends \"yes\" two times in the same moment."],
  tms_down: ["Switch the system off", "The parcel system fails the first 3 times we try to book."],
};

export function Break() {
  const [running, setRunning] = useState<Fault>();
  const [done, setDone] = useState<{ fault: Fault; result: Result }>();
  const [error, setError] = useState("");

  async function run(fault: Fault) {
    setRunning(fault);
    setError("");
    setDone(undefined);
    try {
      setDone({ fault, result: await api<Result>("/demo/break", { fault }) });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(undefined);
    }
  }

  return (
    <Page>
      <section>
      <h1>Try to break it</h1>
      <p className="lead">Couriers are penalised for double bookings, so a parcel must never be booked twice. Pick a fault.
        We run a new practice booking on the real test system, cause the fault, and count what was booked.</p>
      <div className="faults">{(Object.keys(FAULTS) as Fault[]).map((f) => (
        <button key={f} data-hold disabled={!!running} onClick={() => run(f)} aria-pressed={(running ?? done?.fault) === f}>
          <b>{FAULTS[f][0]}</b><span>{FAULTS[f][1]}</span></button>))}</div>
      </section>
      {(running || error || done) && <div aria-live="polite">
        {running && <div className="wire"><span>Our app</span><div aria-hidden="true"><i /></div><span>Parcel system</span>
          <p>Running a real booking. This usually takes a few seconds, or up to a minute when the test system is busy.</p></div>}
        {error && <p className="error">{error}</p>}
        {done && <Outcome result={done.result} />}
      </div>}
    </Page>
  );
}

function Outcome({ result: r }: { result: Result }) {
  const good = r.bookings === 1;
  const day = r.booked && new Date(r.booked.date).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
  return (
    <section>
      <div className={good ? "count good" : "count bad"}>
        <strong>{r.bookings}</strong>
        <div>
          <h2>{r.bookings === 1 ? "booking in the parcel system" : "bookings in the parcel system"}</h2>
          <p>{good && day ? `${day}, ${r.booked!.slot}. Counted in the parcel system's own record, not ours.`
            : r.bookings === 0 ? "Nothing was booked this time. The chat below shows what the customer was told."
            : "This should never happen."}</p>
        </div>
      </div>
      <div className="evidence">
        <div>
          <h2>What we sent to the parcel system</h2>
          {r.attempts.length ? <ol>{r.attempts.map((a, i) => (
            <li key={i} className={a.result.includes("booked.") ? "" : "lost"} style={{ animationDelay: `${.3 + i * .25}s` }}><span>Request number {a.request_number}</span>{a.result}</li>))}</ol> : <p>No booking was sent.</p>}
          {r.attempts.length > 1 && new Set(r.attempts.map((a) => a.request_number)).size === 1 &&
            <p className="small">Every try has the same request number, so the parcel system knows it is one booking.</p>}
        </div>
        <div>
          <h2>What the customer saw</h2>
          <div className="replay">{r.talk.map((t, i) => (
            <div key={i}><p className="them">{t.customer}</p>{t.agent.map((a, j) => <p key={j} className="us">{a}</p>)}</div>))}</div>
          <p className="small">Parcel {r.awb}, finished in {r.seconds} seconds. <a href={`/chat/${r.chat}`}>Open this chat</a></p>
        </div>
      </div>
    </section>
  );
}
