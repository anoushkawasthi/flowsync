import { brand } from "@buildberry/contracts";

const PARTS = [
  {
    part: brand.agent,
    what: "Listens to the meeting, asks whether something is final, and speaks only when it’s called on.",
  },
  {
    part: brand.site,
    what: "The live board during a meeting, and afterwards every decision with its reason and the exact words. When the moment was recorded, its voice clip plays too.",
  },
  {
    part: brand.pr_check,
    what: "Comments on a pull request that goes against a decision, and links to it once the board’s address is set. It never blocks one.",
  },
  { part: brand.extension, what: "Shows the decisions next to the code they’re about." },
  { part: brand.chrome_extension, what: "Opens the board in Chrome’s side panel, beside a Google Meet call." },
];

export function Parts() {
  return (
    <section className="parts" aria-labelledby="parts">
      <h2 id="parts">The parts</h2>
      <ul>
        {PARTS.map(({ part, what }) => (
          <li key={part.name}>
            <h3>{part.name}</h3>
            <p className="label">{part.label}</p>
            <p>{what}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
