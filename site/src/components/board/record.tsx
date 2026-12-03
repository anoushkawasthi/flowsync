// The right side of the board: every item of this meeting in its numbered place.

import type { CardId, Screen } from "@buildberry/contracts";
import Link from "next/link";
import { type ReactNode, type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ScreenPicture } from "@/components/screens/screens";
import { Mark } from "@/components/shared/bar";
import { Icon } from "@/components/shared/icon";
import { Words } from "@/components/shared/title";
import { isOn, type Live } from "@/lib/live";
import { leave, pointOut } from "@/lib/motion";
import type { AskProgram } from "@/lib/use-live";
import { minutes } from "@/lib/words";
import { ItemEditor } from "./item-editor";
import { PLACES, type Row, type Scene } from "./scene";
import { useSure } from "./use-sure";
import { Voices } from "./voices";

interface Props {
  live: Live;
  scene: Scene;
  /** Pictures of a shared screen, by card. */
  screens: Record<CardId, Screen>;
  readOnly: boolean;
  open: number | null;
  /** The place that a link named. It's marked until `onMarked`. */
  marked: number | null;
  ask: AskProgram;
  onMarked: () => void;
  onOpen: (place: number | null) => void;
  onPage: (page: number) => void;
  onBack: (row: Row) => void;
  onLeave: () => void;
  onVoicesDeleted: () => void;
}

/** A panel opens to the side of its place where there's more of the record. */
function roomFor(number: number): { room: number; up: boolean } {
  const above = (number - 1) % PLACES;
  const below = PLACES - 1 - above;
  return above > below ? { room: above, up: true } : { room: below, up: false };
}

export function Record(props: Props) {
  const { live, scene, screens, readOnly, open, marked, ask } = props;
  const { onMarked, onOpen, onPage, onBack, onLeave, onVoicesDeleted } = props;
  const { meeting } = live;
  const close = useCallback(() => onOpen(null), [onOpen]);
  const { page, pages, rows } = scene;
  const first = page * PLACES;
  const shown = Array.from({ length: PLACES }, (_, i) => ({ number: first + i + 1, row: rows[first + i] }));
  const editing = rows.find((row) => row.number === open) ?? null;
  return (
    <aside className="rec side" aria-label="The record">
      <i className="bg" />
      <header>
        <Mark />
        <h2>{meeting?.title ?? "The record"}</h2>
        {meeting && <span className="min">{minutes(meeting.length ?? live.at ?? 0)} min</span>}
        <div className="tools">
          {isOn(live) && !readOnly ? (
            <MeetingTools live={live} behind={!live.connected} ask={ask} />
          ) : (
            <>
              {meeting && meeting.length !== null && live.features.includes("clips") && (
                <Voices key={meeting.id} meeting={meeting.id} onDeleted={onVoicesDeleted} />
              )}
              <Link className="tool" href="/decisions" onClick={() => leave("board")}>
                Decisions
              </Link>
              <button className="tool" type="button" onClick={onLeave}>
                All meetings
              </button>
            </>
          )}
        </div>
      </header>
      <ol className="rows" aria-label="This meeting so far" start={first + 1}>
        {shown.map(({ number, row }) =>
          row ? (
            <Item
              key={number}
              row={row}
              screen={screens[row.card.id] ?? null}
              behind={scene.agent.behind || readOnly}
              open={open === row.number}
              marked={marked === row.number}
              onMarked={onMarked}
              ask={ask}
              onOpen={() => onOpen(open === row.number ? null : row.number)}
              onBack={() => onBack(row)}
            >
              {(place) =>
                editing === row && (
                  <ItemEditor
                    key={row.card.id}
                    live={live}
                    row={row}
                    rows={rows}
                    place={place}
                    {...roomFor(row.number)}
                    readOnly={readOnly || scene.agent.behind}
                    ask={ask}
                    onClose={close}
                  />
                )
              }
            </Item>
          ) : (
            <li className="free" key={number}>
              <span className="n">{number}</span>
            </li>
          ),
        )}
      </ol>
      {pages > 1 && (
        <nav className="pages" aria-label="Pages of the record">
          <button
            className="tool"
            type="button"
            disabled={page === 0}
            aria-label="Earlier items"
            onClick={() => onPage(page - 1)}
          >
            <Icon name="caret-left" />
          </button>
          {first + 1} to {first + PLACES}
          <button
            className="tool"
            type="button"
            disabled={page === pages - 1}
            aria-label="Later items"
            onClick={() => onPage(page + 1)}
          >
            <Icon name="caret-right" />
          </button>
        </nav>
      )}
    </aside>
  );
}

interface ItemProps {
  row: Row;
  screen: Screen | null;
  behind: boolean;
  open: boolean;
  marked: boolean;
  ask: AskProgram;
  onMarked: () => void;
  onOpen: () => void;
  onBack: () => void;
  children: (place: RefObject<HTMLLIElement | null>) => ReactNode;
}

function Item({ row, screen, behind, open, marked, ask, onMarked, onOpen, onBack, children }: ItemProps) {
  const place = useRef<HTMLLIElement>(null);
  const { look, undo } = row;
  useLayoutEffect(() => {
    if (marked && place.current) return pointOut(place.current, onMarked);
  }, [marked, onMarked]);
  const classes = [look === "wait" ? "" : look, row.lit && "lit", row.gone && "gone", open && "opened"];
  const tag = (
    <>
      <i className="bg" />
      <b key={row.tag}>{row.tag}</b>
    </>
  );
  return (
    <li
      className={classes.filter(Boolean).join(" ") || undefined}
      data-place={row.number}
      aria-current={marked || undefined}
      ref={place}
    >
      {row.lit && <i className="bg" />}
      {marked && <i className="here" />}
      <span className="n">{row.number}</span>
      <button className="t" type="button" aria-expanded={open} onClick={onOpen}>
        <Words title={row.title} />
      </button>
      <span className="end">
        {screen && <ScreenPicture key={screen.id} screen={screen} name={row.card.text} />}
        {undo !== null && !behind && (
          <button
            className="undo"
            type="button"
            aria-label={`Undo the last change to number ${row.number}`}
            title="Undo"
            onClick={() => ask({ type: "undo", by: null, step: undo })}
          >
            <Icon name="arrow-u-up-left" />
          </button>
        )}
        {row.waiting || row.suggestion ? (
          <button className={`tag ${look}`} type="button" onClick={row.waiting ? onBack : onOpen}>
            {tag}
          </button>
        ) : (
          <span className={`tag ${look}`}>{tag}</span>
        )}
      </span>
      {children(place)}
    </li>
  );
}

function MeetingTools({ live, behind, ask }: { live: Live; behind: boolean; ask: AskProgram }) {
  const [sure, setSure] = useSure();
  const [ending, setEnding] = useState(false);
  useEffect(() => {
    if (live.refused) setEnding(false);
  }, [live.refused]);
  if (ending) return <span className="tool">Hearing the last words</span>;
  if (sure) {
    return (
      <button
        className="tool sure"
        type="button"
        disabled={behind}
        onClick={() => {
          ask({ type: "end_meeting" });
          setEnding(true);
        }}
      >
        <Icon name="sign-out" />
        End the meeting?
      </button>
    );
  }
  return (
    <>
      {live.agent !== "not_listening" && (
        <button
          className="tool"
          type="button"
          disabled={behind}
          aria-label="Pause listening"
          onClick={() => ask({ type: "pause", on: true })}
        >
          <Icon name="pause" />
          <span>Pause</span>
        </button>
      )}
      <button
        className="tool"
        type="button"
        disabled={behind}
        aria-label="End the meeting"
        onClick={() => setSure(true)}
      >
        <Icon name="sign-out" />
        <span>End</span>
      </button>
    </>
  );
}
