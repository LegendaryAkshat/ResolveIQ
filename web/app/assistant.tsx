import { useRef, useState, type FormEvent } from "react";
import { ArrowUp, Sparkles } from "lucide-react";
import { api, caseNumber, type Case, type Source } from "./data";
import { Citations } from "./citations";
import { Dialog } from "./shared";

type Answer = { topic: string; answer: string; sources: Source[] };
type Exchange = { question: string; result: Answer };

export function CaseAssistant({ item }: { item: Case }) {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Exchange[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const feed = useRef<HTMLDivElement>(null);
  const suggestions = [
    "What should I do next?",
    "Which policy applies?",
    item.status === "Sourcing"
      ? "When is the supplier delivery?"
      : "What evidence do we have?",
    "What is in stock?",
    "When did we last contact the customer?",
    "What should I say?",
    "What would change this decision?",
    "How much could we save?",
    "Cheapest compliant alternative?",
    "What if the supplier cannot deliver?",
    "How much have we saved this month?",
  ];
  async function ask(value: string) {
    const prompt = value.trim();
    if (busy || prompt.length < 2) return;
    setQuestion("");
    setBusy(true);
    setError("");
    try {
      const result = await api<Answer>("cases/" + item.id + "/assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: prompt, version: item.version }),
      });
      setTurns((history) => [
        ...history.slice(-11),
        { question: prompt, result },
      ]);
      requestAnimationFrame(() => {
        if (feed.current) feed.current.scrollTop = feed.current.scrollHeight;
      });
    } catch (err) {
      setError((err as Error).message);
      setQuestion(prompt);
    } finally {
      setBusy(false);
    }
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    void ask(question);
  }
  return (
    <>
      <button
        className="ask-case"
        onClick={() => setOpen(true)}
        aria-label="Investigation assistant"
        title="Investigation assistant"
      >
        <Sparkles />
        <span>Ask about case</span>
      </button>
      {open && (
        <Dialog title="Investigation assistant" close={() => setOpen(false)}>
          <div className="assistant-room">
            <div className="assistant-heading">
              <Sparkles />
              <div>
                <strong>
                  {caseNumber(item.id)} · {item.finding.title}
                </strong>
                <small>
                  {item.order} · {item.status} · Read only · Local evidence
                </small>
              </div>
            </div>
            <div
              className="answers"
              ref={feed}
              role="log"
              aria-label="Case answers"
            >
              {!turns.length && (
                <p>
                  Ask about the investigation, the next deadline or what to tell{" "}
                  {item.customer.split(" ")[0]}. Answers use this case and the
                  local reference library.
                </p>
              )}
              {turns.map(({ question, result }, idx) => (
                <div className="turn" key={idx}>
                  <p className="question">{question}</p>
                  <div className="answer">
                    <strong>{result.topic}</strong>
                    <p>{result.answer}</p>
                    <Citations sources={result.sources} />
                  </div>
                </div>
              ))}
            </div>
            <div className="suggestions">
              {suggestions.map((prompt) => (
                <button
                  disabled={busy}
                  key={prompt}
                  onClick={() => ask(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
            <form className="ask-box" onSubmit={submit}>
              <input
                aria-label="Ask about this case"
                placeholder="Ask about this case…"
                value={question}
                minLength={2}
                maxLength={400}
                disabled={busy}
                onChange={(e) => setQuestion(e.target.value)}
              />
              <button
                className="primary"
                aria-label="Ask question"
                disabled={busy || question.trim().length < 2}
              >
                <ArrowUp />
              </button>
            </form>
            {busy && <small role="status">Checking case records…</small>}
            {error && <p role="alert">{error}</p>}
            <div className="line">
              <small>Local session · Last 12 questions</small>
              {turns.length > 0 && (
                <button className="link" onClick={() => setTurns([])}>
                  Clear chat
                </button>
              )}
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
