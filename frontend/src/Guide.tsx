const GUIDE: { title: string; href: string; link: string; about: string; steps: [string, string][] }[] = [
  { title: "Play the customer", href: "/practice", link: "Start a chat", about: "Chat with the agent as if your parcel didn't arrive.", steps: [
    ["Pick what went wrong", "For example, nobody answered the courier. Then press Start chat."],
    ["Answer the agent", "It writes first. Ask for a day up to 3 days ahead (not Sunday), a new address, online payment or a return."],
    ["Say yes to the plan", "It repeats the whole plan. Nothing is saved until you clearly agree."],
    ["Look behind the scenes", "The panel shows what was saved. Under your messages, see what the AI understood."]] },
  { title: "Try to break it", href: "/break", link: "Pick a fault", about: "Check that a parcel is never booked twice.", steps: [
    ["Pick a fault", "Lose a reply, say yes twice, or switch the parcel system off."],
    ["Wait for the booking", "It takes a few seconds, or up to a minute when the test system is busy."],
    ["Count the bookings", "The number comes from the parcel system's own record. It should be 1."],
    ["Check the proof", "See every request we sent, and what the customer was told."]] },
  { title: "Staff dashboard", href: "/ops", link: "Log in", about: "For the operations team. You need the team password.", steps: [
    ["Start with who is waiting", "The first screen shows which customer needs a person most."],
    ["Take over the chat", "The agent stops, and you write to the customer yourself."],
    ["Give it back", "Return the chat to the agent, or mark it as handled."],
    ["Report a bad answer", "Press \"Wrong reply?\" under a message, so it can become a test."]] },
];

/** What the product does and how to use each part. */
export const Guide = () => (
  <section id="guide" className="guide">
    <h2>How to use it</h2>
    <p className="lead">When a courier can't deliver a parcel, the agent asks the customer what to do next and books it.
      If it can't help, a person takes over. You can try every part here.</p>
    {GUIDE.map(({ title, href, link, about, steps }) => (
      <div key={href} className="guide-part">
        <div><h3>{title}</h3><p>{about}</p><a href={href}>{link}</a></div>
        <ol>{steps.map(([name, text], i) => (
          <li key={name}><i aria-hidden="true">{i + 1}</i><b>{name}</b><p>{text}</p></li>))}</ol>
      </div>))}
  </section>
);
