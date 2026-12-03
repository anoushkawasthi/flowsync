import { brand } from "@buildberry/contracts";
import Link from "next/link";
import mark from "@/app/icon.svg";

export function Mark() {
  // biome-ignore lint/performance/noImgElement: it's a small drawing in the site itself, so there's nothing to make smaller.
  return <img className="mark" src={mark.src} alt="" width={48} height={48} />;
}

/** The top of every page but the board. */
export function Bar() {
  return (
    <header className="bar">
      <Link className="brand" href="/">
        <Mark />
        {brand.site.name}
      </Link>
      <nav aria-label="Pages">
        <Link href="/" aria-current="page">
          Meetings
        </Link>
      </nav>
    </header>
  );
}
