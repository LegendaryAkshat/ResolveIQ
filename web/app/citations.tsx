import { useState, type FormEvent } from "react";
import { BookOpen, ArrowUpRight, Search } from "lucide-react";
import { api, type Source, type Product } from "./data";
import { Dialog } from "./shared";

export function Citations({
  sources,
  refs,
}: {
  sources: Source[];
  refs?: string[];
}) {
  const [selected, setSelected] = useState<string>();
  const visible = refs ? sources.filter((s) => refs.includes(s.ref)) : sources;
  const source = visible.find((s) => s.ref === selected);
  if (!visible.length) return null;
  return (
    <div className="citations">
      {visible.map((s) => (
        <button key={s.ref} type="button" onClick={() => setSelected(s.ref)}>
          <BookOpen /> {s.ref} · {s.product ? s.text.split(" · ")[0] : s.title}{" "}
          <ArrowUpRight />
        </button>
      ))}
      {source && (
        <Dialog
          title={source.product ? "Assembly guide" : "Warranty policy"}
          close={() => setSelected(undefined)}
        >
          <div className="passage">
            <small>
              {source.product && source.product + " / "}
              {source.ref} · ResolveIQ demo catalog
            </small>
            <h3>{source.title}</h3>
            <blockquote>{source.text}</blockquote>
          </div>
        </Dialog>
      )}
    </div>
  );
}

type Matches = { sources: Source[]; method: string };

export function GuideSearch({ products }: { products: Product[] }) {
  const [result, setResult] = useState<Matches>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = new FormData(event.currentTarget);
    const question = String(input.get("question")).trim();
    if (question.length < 2 || busy) return;
    setBusy(true);
    setResult(undefined);
    setError("");
    try {
      setResult(
        await api<Matches>("knowledge", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            question,
            product: input.get("product") || null,
          }),
        }),
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const first = result?.sources[0];
  return (
    <section className="panel guide-search">
      <h2>
        <BookOpen /> Search policies and assembly guides
      </h2>
      <form
        onSubmit={search}
        onChange={() => {
          setResult(undefined);
          setError("");
        }}
      >
        <input
          aria-label="Ask a policy or assembly question"
          required
          name="question"
          minLength={2}
          maxLength={500}
          disabled={busy}
          placeholder="How long do I have to report a missing part?"
        />
        <select
          aria-label="Limit guides to a product"
          name="product"
          disabled={busy}
        >
          <option value="">All products</option>
          {products.map((p) => (
            <option key={p.sku} value={p.sku}>
              {p.name}
            </option>
          ))}
        </select>
        <button className="primary" disabled={busy}>
          <Search /> {busy ? "Searching…" : "Search"}
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
      <div aria-live="polite">
        {first && result ? (
          <div className="guide-match">
            <small>Closest passage · {result.method}</small>
            <h3>
              {first.ref} · {first.title}
            </h3>
            <p>{first.text}</p>
            <Citations sources={result.sources} />
          </div>
        ) : (
          result && (
            <p>No matching reference. Check the product or ask a specialist.</p>
          )
        )}
      </div>
    </section>
  );
}
