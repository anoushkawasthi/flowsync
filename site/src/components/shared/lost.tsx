"use client";

import Link from "next/link";
import { Bar } from "./bar";

export function Lost({ on, title, back }: { on: "start" | "decisions"; title: string; back: string }) {
  return (
    <div className="site">
      <main className="stage">
        <Bar on={on} />
        <div className="nothing">
          <h1>{title}</h1>
          <Link className="btn" href={on === "start" ? "/" : "/decisions"}>
            {back}
          </Link>
        </div>
      </main>
    </div>
  );
}
