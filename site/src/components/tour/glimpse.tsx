import { brand } from "@buildberry/contracts";
import { Icon } from "@/components/shared/icon";
import { DECIDED_ON, DECISION, WHY } from "./story";

/** The tour's one decision as the board keeps it, beside the heading on a wide screen. A picture only: the story
 * below says the same in words. */
export function Glimpse() {
  return (
    <div className="glimpse" aria-hidden="true">
      <div className="kept">
        <div className="kept-top">
          <span className="kept-number">1</span>
          <span className="kept-tag">
            <Icon name="check" />
            Final
          </span>
        </div>
        <p className="kept-title">{DECISION.text}</p>
        <p className="kept-out">
          {DECISION.out.map((out) => (
            <s key={out}>{out}</s>
          ))}
        </p>
        <p className="kept-why">
          <b>Why</b> {WHY}
        </p>
        <div className="kept-clip">
          <span className="kept-play">
            <Icon name="play" />
          </span>
          <span className="kept-wave">
            {WAVE.map(({ at, height }) => (
              <i key={at} style={{ height: `${height}%` }} />
            ))}
          </span>
          <span className="kept-when">{DECIDED_ON}</span>
        </div>
      </div>
      <div className="raised">
        <span className="raised-face">
          <Icon name="hand-palm" />
        </span>
        <span>
          <b>{brand.agent.name} raised its hand</b>
          <span>Redis goes against decision 1</span>
        </span>
      </div>
    </div>
  );
}

/** The bars of the voice clip, as a share of their room. */
const WAVE = [30, 55, 80, 45, 95, 60, 35, 70, 90, 50, 25, 65, 85, 40, 60, 30, 75, 50, 35, 20].map((height, at) => ({
  at,
  height,
}));
