import { brand } from "@buildberry/contracts";
import { Icon } from "@/components/shared/icon";

/** What a call needs first: a person lets the agent in, in the agent's own browser. */
export function TheCall() {
  return (
    <div className="field">
      <span>The call</span>
      <div className="the-call">
        <a className="btn" href="/api/room" target="_blank" rel="noreferrer">
          <Icon name="video-camera" />
          Open {brand.agent.name}’s browser
        </a>
        <p>Put the call’s link there, then press Join. After that, start here.</p>
      </div>
    </div>
  );
}
