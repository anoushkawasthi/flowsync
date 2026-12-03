import type { ReactNode } from "react";
import { NOT_A_CALL } from "./call";

interface Props {
  value: string;
  wrong: boolean;
  onChange: (value: string) => void;
  /** What else there is to say about the call. */
  children?: ReactNode;
}

/** Where a call's link goes, and what's wrong with it. */
export function CallField({ value, wrong, onChange, children }: Props) {
  return (
    <div className="field">
      <label htmlFor="call">The call’s link</label>
      <input
        id="call"
        inputMode="url"
        spellCheck={false}
        autoComplete="off"
        placeholder="meet.google.com/abc-defg-hij"
        aria-invalid={wrong}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      {wrong && (
        <p className="not-a-call" role="alert">
          {NOT_A_CALL}
        </p>
      )}
      {children}
    </div>
  );
}
