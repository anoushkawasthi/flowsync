// The last lines of talk, word by word as they're heard, and who said them.

import { useState } from "react";
import { PickName } from "@/components/shared/pick-name";
import type { AskProgram } from "@/lib/use-live";
import type { TalkLine } from "./scene";

interface Props {
  lines: TalkLine[];
  people: string[];
  readOnly: boolean;
  ask: AskProgram;
}

export function Talk({ lines, people, readOnly, ask }: Props) {
  const [naming, setNaming] = useState<TalkLine | null>(null);
  const name = (who: string) => {
    if (naming) {
      const { speaker, id } = naming;
      ask({ type: "name_speaker", speaker, line: speaker === null ? id : null, name: who });
    }
    setNaming(null);
  };
  return (
    <div className="talk">
      {naming && (
        <div className="float naming">
          <p>Who is “{naming.who}”?</p>
          <PickName people={people} value={null} onPick={name} onClose={() => setNaming(null)} />
        </div>
      )}
      <dl aria-label="What’s being said">
        {lines.map((line) => (
          <div key={line.id}>
            <dt>
              {readOnly ? (
                line.who
              ) : (
                <button
                  type="button"
                  title="Say who this is"
                  onClick={() => setNaming(naming?.id === line.id ? null : line)}
                >
                  {line.who}
                </button>
              )}
            </dt>
            <dd>
              {line.words.map((word, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: the same line comes again with more words at its end.
                <span key={i}>{word}</span>
              ))}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
