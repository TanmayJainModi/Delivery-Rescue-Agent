import { useState, type ReactNode } from "react";

const Line = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="shown"><span>{label}</span><div>{children}</div></div>);

const STEPS: [string, string, ReactNode][] = [
  ["Hide", "Private details are swapped for labels before the AI sees a message.", <>
    <Line label="The customer writes">Flat 302, MG Road, 560001. Kal shaam ko bhej do</Line>
    <Line label="The AI sees"><mark>ADDRESS_1</mark> <mark>PINCODE_1</mark> Kal shaam ko bhej do</Line></>],
  ["Understand", "The AI only fills in a form. It can't book, promise or write to anyone.", <>
    <Line label="Wants">New address, new delivery day</Line>
    <Line label="Day">Tomorrow</Line><Line label="Time">Evening</Line><Line label="Language">Hinglish</Line></>],
  ["Decide", "Our own code checks the facts and picks a reply we wrote in advance.", <>
    <Line label="Pincode">Served, and it matches the city</Line>
    <Line label="Day">Within 3 days, and not a Sunday</Line>
    <Line label="Still missing">A landmark, so we ask for it</Line></>],
  ["Confirm", "The customer sees the whole plan. \"Yes, but in the morning\" is not a yes.", <>
    <Line label="Agent">Kya main ise confirm kar doon?</Line>
    <Line label="Customer">haan</Line>
    <Line label="Counts as">A clear yes</Line></>],
  ["Save once", "Each booking has its own request number, so a repeat can't book it twice.", <>
    <Line label="Request">The same number on every try</Line>
    <Line label="Parcel system">Address saved, delivery booked</Line>
    <Line label="Only then">Ho gaya!</Line></>],
];

export function HowItWorks() {
  const [step, setStep] = useState(0);
  return (
    <div className="how">
      <ol>{STEPS.map(([title, text], i) => (
        <li key={title}>
          <button aria-expanded={step === i} aria-controls="how-panel" onClick={() => setStep(i)} onPointerEnter={(e) => { if (e.pointerType === "mouse") setStep(i); }}>
            <i aria-hidden="true">{i + 1}</i><span><b>{title}</b>{text}</span></button>
        </li>))}</ol>
      <div id="how-panel" className="panel" aria-live="polite"><div key={step}>{STEPS[step][2]}</div></div>
    </div>
  );
}
