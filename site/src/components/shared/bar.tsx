import { brand } from "@buildberry/contracts";
import Link from "next/link";
import mark from "@/app/icon.svg";
import { leave } from "@/lib/motion";

export function Mark() {
  // biome-ignore lint/performance/noImgElement: it's a small drawing in the site itself, so there's nothing to make smaller.
  return <img className="mark" src={mark.src} alt="" width={48} height={48} />;
}

const PAGES = [
  { page: "start", href: "/", name: "Meetings" },
  { page: "decisions", href: "/decisions", name: "Decisions" },
  { page: "project", href: "/project", name: "Project" },
];

/** The top of every page but the board. */
export function Bar({ on = "start" }: { on?: "start" | "decisions" | "project" | "meet" }) {
  const go = () => leave(on);
  return (
    <header className="bar">
      <Link className="brand" href="/" onClick={go}>
        <Mark />
        {brand.site.name}
      </Link>
      <nav aria-label="Pages">
        {PAGES.map(({ page, href, name }) => (
          <Link key={page} href={href} aria-current={page === on ? "page" : undefined} onClick={go}>
            {name}
          </Link>
        ))}
      </nav>
    </header>
  );
}
