"use client";

import { useEffect, useState } from "react";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { Brand } from "../../../app/brand";

const workspace = "https://resolveiq-cuqw.onrender.com/";
const waitLimit = 4 * 60_000;

export default function Workspace() {
  const [waiting, setWaiting] = useState(true);

  useEffect(() => {
    if (!waiting) return;
    const controller = new AbortController();
    const { signal } = controller;
    let retry: number;

    async function check() {
      try {
        const response = await fetch(workspace + "api/health", {
          signal,
          credentials: "omit",
          cache: "no-store",
          redirect: "error",
          referrerPolicy: "no-referrer",
        });
        if (
          response.ok &&
          (await response.json()).status === "ok" &&
          !signal.aborted
        ) {
          window.location.replace(workspace);
          return;
        }
      } catch {
        // Cold starts can return an HTML gateway page or no response at all.
      }
      if (!signal.aborted) retry = window.setTimeout(check, 5000);
    }

    function stop() {
      controller.abort();
      window.clearTimeout(retry);
    }

    const deadline = window.setTimeout(() => {
      stop();
      setWaiting(false);
    }, waitLimit);
    void check();
    return () => {
      window.clearTimeout(deadline);
      stop();
    };
  }, [waiting]);

  return (
    <main className="sign-in">
      <div className="sign-in-body">
        <Brand />
        <section className="panel workspace-entry">
          <div role="status">
            <h1>
              {waiting ? "Opening the workspace…" : "Workspace unavailable"}
            </h1>
            <p>
              {waiting
                ? "The first sign-in after a break can take a few minutes. This page will open sign-in automatically when the workspace is ready."
                : "We couldn’t reach the workspace. Try again or investigate a sample claim in the public demo."}
            </p>
          </div>
          {waiting ? (
            <progress aria-label="Checking workspace availability" />
          ) : (
            <button className="primary" onClick={() => setWaiting(true)}>
              Try again
            </button>
          )}
          <a href="./" className="secondary">
            Open the public demo <ArrowRight />
          </a>
          <noscript>Enable JavaScript to open the workspace.</noscript>
        </section>
        <small>
          <ShieldCheck /> Sign in only on resolveiq-cuqw.onrender.com
        </small>
      </div>
    </main>
  );
}
