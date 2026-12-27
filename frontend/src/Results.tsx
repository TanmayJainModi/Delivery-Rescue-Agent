/* From docs/test_results.md. Change both together. */
const TESTS = [
  { name: "The client's sample chats", now: 300, all: 300 },
  { name: "Harder chats we wrote ourselves", now: 258, all: 259 },
];

/** What our tests show. */
export const Results = () => (
  <div className="proof">
    <div>
      <h3>Test chats the agent gets right</h3>
      <ul>{TESTS.map(({ name, now, all }) => (
        <li key={name}>
          <p><b>{name}</b><span>{now} of {all}</span></p>
          <div className="proof-bar" aria-hidden="true"><i style={{ width: `${now / all * 100}%` }} /><i style={{ width: `${now / all * 100}%` }} /></div>
        </li>))}</ul>
      <p className="small">In these runs, no private detail reached the AI and no reply promised money. They cover English, Hindi, Hinglish and Tamil, insults, changed minds and attempts to trick the agent.</p>
    </div>
    <dl>
      <div><dt>1 booking</dt><dd>each time we lost a reply, said yes twice or took the parcel system down.</dd></div>
      <div><dt>About ₹0.11</dt><dd>AI cost for each rescued parcel. The limit is ₹10.</dd></div>
    </dl>
  </div>
);
