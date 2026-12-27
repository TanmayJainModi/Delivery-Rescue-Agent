/* From docs/test_results.md. Change both together. */
const TESTS = [
  { name: "The client's sample chats", first: 299, now: 300, all: 300 },
  { name: "Chats we wrote and kept unseen", first: 75, now: 79, all: 79 },
  { name: "Chats written by a different AI", first: 14, now: 23, all: 25 },
];

/** Test scores, with the first run shown next to the score after fixes. */
export const Results = () => (
  <div className="proof">
    <div>
      <h3>Test chats the agent got right</h3>
      <ul>{TESTS.map(({ name, first, now, all }) => (
        <li key={name}>
          <p><b>{name}</b><span>{now} of {all}</span></p>
          <div className="proof-bar" aria-hidden="true"><i style={{ width: `${now / all * 100}%` }} /><i style={{ width: `${first / all * 100}%` }} /></div>
          <p className="small">{first} on the first run, {now} after fixes</p>
        </li>))}</ul>
      <p className="small">The last set is the hardest, because we didn't write it. New kinds of messages can still go wrong.</p>
    </div>
    <dl>
      <div><dt>1 booking</dt><dd>each time we lost a reply, said yes twice or took the parcel system down.</dd></div>
      <div><dt>About ₹0.11</dt><dd>AI cost for each rescued parcel. The limit is ₹10.</dd></div>
    </dl>
  </div>
);
