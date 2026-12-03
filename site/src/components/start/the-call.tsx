import { brand } from "@buildberry/contracts";

/** The one step that a call needs: a person lets the agent in. */
export function TheCall() {
  return (
    <div className="field">
      <span>The call</span>
      <p className="the-call">
        Join your call in {brand.agent.name}’s browser, then start here.
        <a className="link" href="/api/room" target="_blank" rel="noreferrer">
          Open {brand.agent.name}’s browser
        </a>
      </p>
    </div>
  );
}
