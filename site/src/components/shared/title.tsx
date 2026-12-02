import { Fragment } from "react";
import type { Title } from "@/components/board/scene";

/** A title with each word on its own, so words can travel. What was turned down is struck through. */
export function Words({ title }: { title: Title }) {
  const said = title.text.split(/\s+/).filter(Boolean);
  const last = said.length - 1;
  return (
    <>
      {said.map((word, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: a title's words have no other name than their place.
        <Fragment key={`${i} ${word}`}>
          <span data-w="">{i === last && title.out.length > 0 ? `${word},` : word}</span>{" "}
        </Fragment>
      ))}
      {title.out.map((name, i) => (
        <Fragment key={name}>
          <del data-w="">{name}</del>
          {i < title.out.length - 1 && ", "}
        </Fragment>
      ))}
    </>
  );
}
