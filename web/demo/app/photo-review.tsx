import { useEffect, useRef, useState } from "react";
import type { Catalog, Part } from "./decision";

const unavailable =
  "Photo review is unavailable. Your original investigation is unchanged.";

export function PhotoReview({
  file,
  part,
  policy,
}: {
  file: File;
  part: Part;
  policy: Catalog["policies"][number];
}) {
  const active = useRef<Worker | null>(null);
  const [progress, setProgress] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  function stop() {
    active.current?.terminate();
    active.current = null;
  }

  useEffect(() => stop, []);
  useEffect(() => {
    if (!progress) return;
    const timer = window.setTimeout(() => {
      stop();
      setProgress("");
      setError(unavailable);
    }, 180000);
    return () => window.clearTimeout(timer);
  }, [progress]);

  function review() {
    if (active.current) return;
    setError("");
    setNote("");
    setProgress("Loading the review model…");
    function failed() {
      stop();
      setProgress("");
      setError(unavailable);
    }
    try {
      const worker = new Worker("./runtime/review-worker.mjs", {
        type: "module",
      });
      active.current = worker;
      worker.onerror = () => {
        if (active.current === worker) failed();
      };
      worker.onmessage = ({ data }) => {
        if (active.current !== worker) return;
        if (data.status) return setProgress(data.status);
        if (!data.observation) return failed();
        stop();
        setProgress("");
        setNote(data.observation);
      };
      worker.postMessage({
        file,
        context: [part.name, part.step, policy.ref, policy.text].join(" "),
      });
    } catch {
      failed();
    }
  }

  if (typeof OffscreenCanvas === "undefined")
    return (
      <p>
        Optional second review needs a browser with OffscreenCanvas support.
      </p>
    );

  return (
    <section
      aria-label="Optional photo review"
      className="tw:grid tw:gap-3 tw:rounded-2xl tw:bg-teal-50 tw:p-5 tw:text-sm tw:leading-relaxed tw:text-teal-950"
    >
      <div>
        <h3>Take a second look</h3>
        <p>
          Ask SmolVLM about the first photo. The optional model runs on this
          device and downloads about 242 MB on first use, including files from
          Hugging Face. Your photo stays here.
        </p>
      </div>
      <details>
        <summary className="tw:cursor-pointer tw:font-semibold">
          References · {part.sku} and {policy.ref}
        </summary>
        <p>{part.step}</p>
        <p>
          {policy.title} · {policy.text}
        </p>
      </details>
      <div role="status">
        {note && (
          <p className="tw:mb-2 tw:rounded-lg tw:bg-white tw:p-3">
            <strong>AI observation · </strong>
            {note}
          </p>
        )}
        {progress ||
          error ||
          "Verify the description yourself. It can be wrong and cannot change the recommendation."}
      </div>
      {!note && (
        <button
          type="button"
          className="primary tw:justify-self-start"
          onClick={
            progress
              ? () => {
                  stop();
                  setProgress("");
                }
              : review
          }
        >
          {progress ? "Cancel review" : "Review first photo"}
        </button>
      )}
    </section>
  );
}
