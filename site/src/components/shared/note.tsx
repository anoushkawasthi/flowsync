import { Fragment } from "react";

/** The program's own words. What it puts between backticks is something to type. */
export function Note({ text }: { text: string }) {
  return text.split("`").map((part, i) =>
    // biome-ignore lint/suspicious/noArrayIndexKey: the parts of a text have no other name.
    i % 2 ? <code key={i}>{part}</code> : <Fragment key={i}>{part}</Fragment>,
  );
}
