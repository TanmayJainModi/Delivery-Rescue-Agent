import { useEffect } from "react";
import { Guide } from "./Guide";
import { HowItWorks } from "./HowItWorks";
import { Page } from "./Page";
import { Results } from "./Results";
import { Story } from "./Story";

const top = (
  <section className="hero">
    <div>
      <h1>A missed delivery, fixed in one chat</h1>
      <p>Our agent messages the customer in their own language, agrees a new day or address, and saves it in
        Dellivery's parcel system. Once, and only after a clear yes.</p>
      <div className="actions">
        <a className="button" data-hold href="/practice">Play the customer</a>
        <a className="button plain" data-hold href="/break">Try to break it</a>
      </div>
    </div>
    <Story />
  </section>
);

export function Home() {
  // The guide is drawn after the page loads, so the browser can't jump to /#guide by itself
  useEffect(() => { if (location.hash === "#guide") document.getElementById("guide")?.scrollIntoView(); }, []);
  return (
    <Page top={top}>
      <section className="doors">
        <a className="door talk" data-hold href="/practice">
          <h2>Play the customer</h2>
          <p>Change your mind, get angry, ask for a refund, say STOP. In any of five ways to write.</p>
          <ul aria-hidden="true"><li>kal nahi, parso</li><li>give me 50 off</li><li>நாளை காலை</li></ul>
        </a>
        <a className="door once" data-hold href="/break">
          <h2>Try to break it</h2>
          <p>Lose a reply, say yes twice, switch the parcel system off. Then count the bookings.</p>
          <strong aria-hidden="true">1</strong>
        </a>
        <a className="door desk-door" data-hold href="/ops">
          <h2>Staff dashboard</h2>
          <p>See who needs a person first, and take over any chat. You need the team password.</p>
          <ul aria-hidden="true"><li className="hot">Says they already paid</li><li>Wants another day</li><li>Booked</li></ul>
        </a>
      </section>

      <Guide />

      <section>
        <h2>How it works</h2>
        <HowItWorks />
      </section>

      <section>
        <h2>How well it works</h2>
        <Results />
      </section>

      <section className="api">
        <div>
          <h2>For automated tests</h2>
          <p>Two addresses let a program play the customer with its own TMS key.</p>
        </div>
        <pre tabIndex={0}>{`POST /api/eval/conversations
     {"awb": "...", "tms_api_key": "..."}

POST /api/eval/conversations/{conversation_id}/messages
     {"text": "kal shaam ko bhej do"}`}</pre>
      </section>
    </Page>
  );
}
