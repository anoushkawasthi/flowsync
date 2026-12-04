"use client";

import { brand, type DecisionId } from "@buildberry/contracts";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Bar } from "@/components/shared/bar";
import { Icon, type IconName } from "@/components/shared/icon";
import { isOn } from "@/lib/live";
import { useLive } from "@/lib/use-live";
import { areasOf, idOf, isGone, listOf, matches, oldestFirst, shownOf } from "./decisions";
import { DecisionsList } from "./list";
import { DecisionsMap } from "./map";
import { Moves } from "./moves";
import { Opened, Panel } from "./panel";
import { MOST_AREAS, planOf, SMALLEST } from "./plan";
import { useDecisions } from "./use-decisions";

const NARROW = "(max-width: 760px)";
const watch = (told: () => void) => {
  const media = matchMedia(NARROW);
  media.addEventListener("change", told);
  return () => media.removeEventListener("change", told);
};
const useNarrow = () =>
  useSyncExternalStore(
    watch,
    () => matchMedia(NARROW).matches,
    () => false,
  );

type View = "map" | "list";
const VIEWS: { id: View; icon: IconName; name: string }[] = [
  { id: "map", icon: "tree-structure", name: "Map" },
  { id: "list", icon: "list-bullets", name: "List" },
];

/** What's picked, shown and searched is in the address, so it's still so after going back, and it can be sent to somebody. */
function useChosen() {
  const asked = useSearchParams();
  const [id, pick] = useState<DecisionId | null>(asked.get("id"));
  const [show, setShow] = useState<View | null>(() => VIEWS.find((one) => one.id === asked.get("show"))?.id ?? null);
  const [search, setSearch] = useState(asked.get("q") ?? "");
  useEffect(() => {
    const said = new URLSearchParams(
      [
        ["show", show ?? ""],
        ["q", search.trim()],
        ["id", id ?? ""],
      ].filter(([, value]) => value),
    ).toString();
    const address = `${location.pathname}${said && `?${said}`}`;
    if (address !== location.pathname + location.search) history.replaceState(null, "", address);
  }, [id, show, search]);
  return { id, pick, show, setShow, search, setSearch };
}

export const CANT_REACH = `Can’t reach ${brand.product.name}. Trying again.`;

export function DecisionsPage() {
  const { live } = useLive();
  const narrow = useNarrow();
  const { records, meetings, failed } = useDecisions(live);
  const { id, pick, show, setShow, search, setSearch } = useChosen();
  const view = show ?? (narrow ? "list" : "map");
  const router = useRouter();
  // A decision pressed on the map opens on its own page. It's picked first, and the address says so, so going back
  // comes to the map at that decision.
  const open = (one: DecisionId) => {
    pick(one);
    const said = new URLSearchParams(location.search);
    said.set("id", one);
    history.replaceState(null, "", `${location.pathname}?${said}`);
    router.push(`/decision?id=${encodeURIComponent(one)}`);
  };

  const shown = useMemo(() => shownOf(records ?? []), [records]);
  const found = useMemo(() => shown.filter((one) => matches(one, search)), [shown, search]);
  const [room, setRoom] = useState(SMALLEST);
  const plan = useMemo(() => planOf(shown, meetings, room), [shown, meetings, room]);
  const groups = useMemo(() => listOf(found, areasOf(shown, MOST_AREAS)), [shown, found]);

  // The newest one that still holds, until somebody picks another.
  const newest = useMemo(() => [...found].sort(oldestFirst).reverse(), [found]);
  const picked = found.find((one) => idOf(one) === id) ?? newest.find((one) => !isGone(one)) ?? newest[0] ?? null;
  const inList = view === "list" && narrow;
  const { connected } = live;

  return (
    <Moves
      page="decisions"
      className={view === "list" ? "site as-list" : "site"}
      ready={shown.length > 0}
      view={view}
      picked={picked && idOf(picked)}
      things={view === "list" ? groups : plan}
    >
      <main className="stage wide">
        <Bar on="decisions" />
        <div className="find">
          <h1>Decisions</h1>
          {shown.length > 0 && (
            <>
              <label>
                <Icon name="magnifying-glass" />
                <input
                  type="search"
                  aria-label="Search decisions"
                  placeholder="Search decisions"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
              </label>
              {/* biome-ignore lint/a11y/useSemanticElements: a fieldset can't be laid out as a row in every browser. */}
              <div className="switch" role="group" aria-label="View">
                {VIEWS.map((one) => (
                  <button key={one.id} type="button" aria-pressed={view === one.id} onClick={() => setShow(one.id)}>
                    <Icon name={one.icon} />
                    {one.name}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>
        {failed && (
          <p className="cant-reach" role="status">
            {CANT_REACH}
          </p>
        )}
        {records && shown.length === 0 && <Nothing on={isOn(live)} />}
        {shown.length > 0 && found.length === 0 && view === "map" && (
          <p className="cant-reach" role="status">
            No decision has those words.
          </p>
        )}
        {shown.length > 0 &&
          (view === "map" ? (
            <DecisionsMap
              plan={plan}
              picked={picked && idOf(picked)}
              found={(one) => found.some((record) => idOf(record) === one)}
              onPick={open}
              onRoom={setRoom}
            />
          ) : (
            <DecisionsList groups={groups} all={shown} picked={picked && idOf(picked)} onPick={pick}>
              {inList && picked && <Opened record={picked} all={shown} connected={connected} />}
            </DecisionsList>
          ))}
      </main>
      {!inList && shown.length > 0 && (
        <aside className="rail side" aria-label="The decision that’s picked">
          <i className="bg" />
          {picked && <Panel record={picked} all={shown} meetings={meetings} connected={connected} onPick={pick} />}
        </aside>
      )}
    </Moves>
  );
}

function Nothing({ on }: { on: boolean }) {
  return (
    <div className="nothing">
      <h2>Nothing is final yet.</h2>
      <p>What your team settles in a meeting is kept here, with the reason and the voice.</p>
      <Link className="btn" href={on ? "/board" : "/"}>
        {on ? "Open the board" : "Start a meeting"}
      </Link>
    </div>
  );
}
