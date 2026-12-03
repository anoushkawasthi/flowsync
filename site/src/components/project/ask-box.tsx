import { brand, type DecisionRecord } from "@buildberry/contracts";
import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Mark } from "@/components/board/mark";
import { shortId } from "@/lib/connection";
import { EMPTY } from "@/lib/live";
import { leave } from "@/lib/motion";

type Turn = { question: string; answer: string };
type Reply = { text: string; decision_ids: string[] };
type Result = { kind: "thinking" } | { kind: "error"; text: string } | { kind: "answer"; reply: Reply };

const UNAVAILABLE = `${brand.agent.name} can’t answer right now. Try again.`;
const UNREACHABLE = `Can’t reach ${brand.product.name}. Try again.`;

export function AskBox({ records }: { records: DecisionRecord[] | undefined }) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [result, setResult] = useState<Result | null>(null);
  const page = useRef<string>(null);
  const sending = useRef<AbortController>(null);
  const input = useRef<HTMLInputElement>(null);
  const beside = useRef<HTMLSpanElement>(null);
  const thinking = result?.kind === "thinking";

  useEffect(() => () => sending.current?.abort(), []);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = question.trim();
    if (!text || sending.current) return;
    const request = new AbortController();
    sending.current = request;
    page.current ??= `page-${shortId()}`;
    input.current?.focus();
    setResult({ kind: "thinking" });
    try {
      const response = await fetch("/api/project/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ page: page.current, question: text, history: turns }),
        signal: request.signal,
      });
      if (!response.ok) {
        const problem: { detail?: unknown } | null = await response.json().catch(() => null);
        const detail = (response.status === 429 || response.status === 503) && problem?.detail;
        if (!request.signal.aborted) {
          setResult({ kind: "error", text: typeof detail === "string" ? detail : UNAVAILABLE });
        }
        return;
      }
      const reply: Reply = await response.json();
      if (request.signal.aborted) return;
      setTurns((last) => [...last.slice(-2), { question: text, answer: reply.text }]);
      setResult({ kind: "answer", reply });
      setQuestion("");
    } catch {
      if (!request.signal.aborted) setResult({ kind: "error", text: UNREACHABLE });
    } finally {
      sending.current = null;
    }
  }

  return (
    <section className="ask-box" aria-labelledby="ask-title">
      <h2 id="ask-title">Ask {brand.agent.name}</h2>
      <p className="ask-about">Ask about a saved decision, someone’s jobs, or recent progress.</p>
      <form onSubmit={ask}>
        <input
          ref={input}
          aria-label="Your question"
          placeholder={turns.length ? "Ask a follow-up" : "What did we decide about login?"}
          autoComplete="off"
          enterKeyHint="send"
          dir="auto"
          maxLength={500}
          readOnly={thinking}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <button className="btn" type="submit" disabled={thinking || !question.trim()}>
          Ask
        </button>
      </form>
      <div className="ask-result" aria-live="polite" aria-atomic="true">
        {thinking && (
          <p className="ask-thinking">
            <Mark doing="thinking" live={EMPTY} beside={beside} />
            <span ref={beside}>Thinking</span>
          </p>
        )}
        {result?.kind === "error" && <p>{result.text}</p>}
        {result?.kind === "answer" && (
          <>
            <p dir="auto">{result.reply.text}</p>
            {result.reply.decision_ids.length > 0 && (
              <ul className="ask-sources" aria-label="Decisions used">
                {result.reply.decision_ids.map((id) => (
                  <li key={id}>
                    <Link
                      className="link"
                      href={`/decision?id=${encodeURIComponent(id)}`}
                      onClick={() => leave("project")}
                    >
                      {records?.find((record) => record.shared.id === id)?.shared.title ?? id}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </section>
  );
}
