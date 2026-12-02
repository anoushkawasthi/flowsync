import { type FormEvent, useState } from "react";

interface Props {
  people: string[];
  value: string | null;
  onPick: (name: string) => void;
  onClose?: () => void;
}

/** One of the people who are here, or somebody else. */
export function PickName({ people, value, onPick, onClose }: Props) {
  const [other, setOther] = useState("");
  const names = value && !people.includes(value) ? [...people, value] : people;
  const add = (event: FormEvent) => {
    event.preventDefault();
    if (other.trim()) onPick(other.trim());
    setOther("");
  };
  return (
    <form className="pick" onSubmit={add} onKeyDown={(event) => event.key === "Escape" && onClose?.()}>
      {names.map((name) => (
        <button key={name} type="button" className="chip" aria-pressed={name === value} onClick={() => onPick(name)}>
          {name}
        </button>
      ))}
      <input
        aria-label="Somebody else"
        placeholder="Somebody else"
        autoComplete="off"
        value={other}
        onChange={(event) => setOther(event.target.value)}
      />
    </form>
  );
}
