import { brand } from "@buildberry/contracts";
import { Mark } from "@/components/shared/bar";
import { Words } from "@/components/shared/title";
import { DECIDED_ON, DECISION, NOT_BLOCKED, RULE, WHY } from "./story";

const FILE = "server/login/sessions.ts";
const ADDED = `await redis.set(\`session:\${session.id}\`, JSON.stringify(session));`;
const LINES = [
  { n: 3, kind: "same", code: "export async function saveSession(session: Session) {" },
  { n: 4, kind: "removed", code: 'await db.insert("sessions", session);' },
  { n: 4, kind: "added", code: ADDED },
  { n: 5, kind: "same", code: "}" },
];

export function PullRequest({ comment }: { comment: boolean }) {
  return (
    <div className="pr" data-fly="frame">
      <article className="decision-card">
        <span className="tag final">
          <i className="bg" />
          <b>Final</b>
        </span>
        <h3 data-title="">
          <Words title={DECISION} />
        </h3>
        <p>{WHY}</p>
        <p className="when">{DECIDED_ON}</p>
      </article>
      <div className="change">
        <header className="pr-part">
          <b>Move login sessions to Redis</b> <span>#14</span>
        </header>
        <div className="code pr-part">
          <p className="file">{FILE}</p>
          <ol>
            {LINES.map((line) => (
              <li
                key={`${line.kind}${line.n}`}
                className={`${line.kind}${comment && line.kind === "added" ? " against" : ""}`}
              >
                {line.kind === "added" && <i className="bg" />}
                <span className="ln">{line.n}</span>
                <span className="sign">{line.kind === "added" ? "+" : line.kind === "removed" ? "-" : ""}</span>
                <code>{line.code}</code>
              </li>
            ))}
          </ol>
        </div>
        {comment && (
          <div className="comment">
            <p className="clash">This pull request goes against a decision the team made.</p>
            <p>
              <b>{DECISION.text}</b>: {RULE}
            </p>
            <p>Why the team chose it: {WHY}</p>
            <p>
              Here: <code>{FILE}</code> line 4
            </p>
            <pre>
              <code>{ADDED}</code>
            </pre>
            <p>
              The problem: This saves login sessions in Redis. The team turned Redis down because it’s one more server
              to run.
            </p>
            <p>Open the decision</p>
            <p className="by">
              <Mark />
              {brand.pr_check.name} · {brand.pr_check.label}
            </p>
          </div>
        )}
        {comment && <p className="merge">{NOT_BLOCKED}</p>}
      </div>
    </div>
  );
}
