import { cost, LIMIT, length, percent, PERIOD, type Numbers, type Period } from "./types";

/** The main numbers, always in view. They open the start page, which explains them. */
export function NumbersBar({ numbers: n, period, open }: { numbers: Numbers; period: Period; open: () => void }) {
  return (
    <button className="numbers" onClick={open} title="Show all results">
      <span>{PERIOD[period]}:</span>
      <span><b>{n.contacted}</b> contacted</span>
      <span><b>{n.resolved}</b> resolved</span>
      <span><b>{percent(n.rescued, n.contacted)}</b> rescued</span>
      <span><b>{length(n.minutes_to_resolve)}</b> to resolve</span>
      <span className={(n.cost_per_rescue ?? 0) > LIMIT ? "over" : ""}><b>{cost(n)}</b> per rescue</span>
    </button>
  );
}
