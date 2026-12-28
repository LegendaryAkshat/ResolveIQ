"use client";

import {
  useEffect,
  useState,
  useSyncExternalStore,
  type FormEvent,
  type ReactNode,
} from "react";
import { ArrowRight, LogOut, ShieldCheck, CirclePlay } from "lucide-react";
import dynamic from "next/dynamic";
import { api } from "./data";
import { Dialog } from "./shared";

const Walkthrough = dynamic(() => import("./walkthrough"));

function watchHash(refresh: () => void) {
  window.addEventListener("hashchange", refresh);
  return () => window.removeEventListener("hashchange", refresh);
}

export type User = { username: string; role: "agent" | "manager" | "viewer" };

export function Brand() {
  return (
    <div className="brand">
      <svg viewBox="0 0 36 36" fill="currentColor" aria-hidden="true">
        <path d="M4 11 17 3a2 2 0 0 1 2 0l13 8a1.5 1.5 0 0 1 0 2L19 21a2 2 0 0 1-2 0L4 13a1.5 1.5 0 0 1 0-2Z" />
        <path d="m3 17 13 8q2 1 4 0l13-8v6L20 31q-2 1.5-4 0L3 23Z" />
      </svg>
      Resolve<span>IQ</span>
    </div>
  );
}

// Reuse one channel per tab so the sender never reloads its own page.
const sessions =
  typeof window !== "undefined" && "BroadcastChannel" in window
    ? new BroadcastChannel("resolveiq")
    : null;

export function Session({ children }: { children: (user: User) => ReactNode }) {
  const [user, setUser] = useState<User | null>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const demo = useSyncExternalStore(
    watchHash,
    () => location.hash === "#demo",
    () => false,
  );

  useEffect(() => {
    let active = true;
    function expired() {
      setUser(null);
      setError("Your session ended. Sign in again.");
    }
    const reload = () => window.location.reload();
    sessions?.addEventListener("message", reload);
    window.addEventListener("session-ended", expired);
    api<User | null>("auth/session")
      .then((result) => {
        if (active) setUser(result);
      })
      .catch(() => {
        if (active) {
          setError("Couldn’t connect to the workspace. Try signing in again.");
          setUser(null);
        }
      });
    return () => {
      active = false;
      sessions?.removeEventListener("message", reload);
      window.removeEventListener("session-ended", expired);
    };
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      const account = await api<User>("auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(form)),
      });
      sessions?.postMessage("session-changed");
      setUser(account);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (demo) return <Walkthrough brand={<Brand />} signedIn={!!user} />;
  if (user === undefined)
    return <div className="loading">Opening ResolveIQ…</div>;
  if (user) return children(user);
  return (
    <main className="sign-in">
      <div className="sign-in-body">
        <Brand />
        <a className="tour-entry" href="#demo">
          <CirclePlay />
          <span>
            <strong>Try the interactive demo</strong>
            <small>Investigate a cracked chair leg · No login</small>
          </span>
          <ArrowRight />
        </a>
        <form className="panel" onSubmit={signIn}>
          <div>
            <h1>Sign in</h1>
            <p>Open your after-sales workspace.</p>
          </div>
          <label>
            Username
            <input
              autoComplete="username"
              name="username"
              autoCapitalize="none"
              spellCheck={false}
              required
              maxLength={48}
            />
          </label>
          <label>
            Password
            <input
              type="password"
              name="password"
              autoComplete="current-password"
              required
              maxLength={256}
            />
          </label>
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"} <ArrowRight />
          </button>
        </form>
        <small>
          <ShieldCheck /> Demo workspace · Use fictional details only
        </small>
      </div>
    </main>
  );
}

export function Profile({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  async function signOut() {
    try {
      await api("auth/logout", { method: "POST" });
      sessions?.postMessage("session-changed");
      window.location.replace("/");
    } catch {
      setError("Couldn’t sign out. Check your connection and retry.");
    }
  }
  const label = user.username + " · " + user.role;
  return (
    <>
      <button
        className="avatar"
        title={label}
        aria-label={"Account " + label}
        onClick={() => setOpen(true)}
      >
        {user.username.slice(0, 2).toUpperCase()}
      </button>
      {open && (
        <Dialog title="Your account" close={() => setOpen(false)}>
          <h3 className="account-name">{user.username}</h3>
          <p>
            {user.role === "manager"
              ? "Manager · Review claims, decide proposals and confirm stock receipts."
              : user.role === "agent"
                ? "Agent · Investigate claims and request manager approval."
                : "Viewer · Read-only access to cases and insights."}
          </p>
          {error && <p role="alert">{error}</p>}
          <button className="secondary" onClick={signOut}>
            <LogOut /> Sign out
          </button>
        </Dialog>
      )}
    </>
  );
}
