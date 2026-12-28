"use client";

import { useEffect, useState } from "react";
import {
  ArrowLeft,
  BookOpen,
  Boxes,
  ChartNoAxesColumn,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Clock3,
  FlaskConical,
  History,
  Inbox as Tray,
  Layers,
  Plus,
  RefreshCw,
  ShoppingBag,
  UserRound,
} from "lucide-react";
import {
  ago,
  api,
  caseNumber,
  productFor,
  type Action,
  type Case,
  type Workspace,
} from "./data";
import { Brand } from "./brand";
import { Profile, Session, type User } from "./session";
import { Inbox } from "./inbox";
import { CaseForm } from "./new-case";
import { Complaint, Investigation, Timeline } from "./evidence";
import { Resolution } from "./resolution";
import { Resources } from "./resources";
import { Insights } from "./insights";
import { ServiceStatus } from "./service";
import { CaseAssistant } from "./assistant";
import { TestLab } from "./test-lab";
import { PhotoFollowUp } from "./photo-follow-up";
import { Badge, Dialog } from "./shared";

const pages = [
  { name: "Cases", icon: Tray },
  { name: "Test lab", icon: FlaskConical },
  { name: "Inventory", icon: Boxes },
  { name: "Knowledge base", icon: BookOpen },
  { name: "Insights", icon: ChartNoAxesColumn },
];

export default function Home() {
  return (
    <Session>{(user) => <Desk key={user.username} user={user} />}</Session>
  );
}

function Desk({ user }: { user: User }) {
  const viewer = user.role === "viewer";
  const [data, setData] = useState<Workspace>();
  const [error, setError] = useState("");
  const [page, setPage] = useState("Cases");
  const [dialog, setDialog] = useState<
    "new" | "help" | "history" | "evidence" | "photo"
  >();
  const [selected, setSelected] = useState<number>();
  const [detail, setDetail] = useState(false);
  const [now, setNow] = useState(0);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    function openLab() {
      setPage(
        !viewer && window.location.hash === "#test-lab" ? "Test lab" : "Cases",
      );
    }
    openLab();
    window.addEventListener("hashchange", openLab);
    return () => window.removeEventListener("hashchange", openLab);
  }, [viewer]);
  useEffect(() => {
    let active = true;
    api<Workspace>("workspace?include_operations=true")
      .then((result) => {
        if (active) {
          setData(result);
          setNow(Date.parse(result.operations.as_of));
          setError("");
        }
      })
      .catch(() => {
        if (active)
          setError("Couldn’t load your workspace. Check the API connection.");
      });
    const timer = setInterval(() => {
      if (!document.hidden && !document.querySelector("dialog[open]"))
        setRefresh((n) => n + 1);
    }, 30000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [refresh]);
  if (!data)
    return (
      <div className="loading">
        {error ? (
          <>
            <p>{error}</p>
            <button
              className="secondary"
              onClick={() => setRefresh((n) => n + 1)}
            >
              Retry
            </button>
          </>
        ) : (
          <>
            <Layers className="spin" /> Opening ResolveIQ…
          </>
        )}
      </div>
    );
  const index = Math.max(
    data.cases.findIndex((c) => c.id === selected),
    0,
  );
  const item = data.cases[index];
  function choose(target: Case) {
    setSelected(target.id);
    setDetail(true);
  }
  function close() {
    setDialog(undefined);
  }
  function created(added: Case) {
    setData((previous) =>
      previous ? { ...previous, cases: [added, ...previous.cases] } : previous,
    );
    setNow(Date.now());
    setRefresh((n) => n + 1);
    choose(added);
    close();
  }
  async function review(action: Action, note?: string) {
    const changed = await api<Case>("cases/" + item.id + "/actions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, note, version: item.version }),
    });
    updateCase(changed);
  }
  function updateCase(changed: Case) {
    setData((previous) =>
      previous
        ? {
            ...previous,
            cases: previous.cases.map((c) =>
              c.id === changed.id ? changed : c,
            ),
          }
        : previous,
    );
    setRefresh((n) => n + 1);
  }
  return (
    <>
      <header>
        <Brand />
        <nav>
          {pages
            .filter((p) => !viewer || p.name !== "Test lab")
            .map(({ name, icon: Icon }) => (
              <button
                key={name}
                aria-current={name === page ? "page" : undefined}
                onClick={() => {
                  const hash = name === "Test lab" ? "#test-lab" : "";
                  window.history.replaceState(
                    null,
                    "",
                    window.location.pathname + window.location.search + hash,
                  );
                  setPage(name);
                  setDetail(false);
                  setRefresh((n) => n + 1);
                }}
              >
                <Icon />
                {name}
              </button>
            ))}
        </nav>
        <div className="header-right">
          <button
            className="icon"
            aria-label="Refresh workspace"
            title="Refresh workspace"
            onClick={() => setRefresh((n) => n + 1)}
          >
            <RefreshCw />
          </button>
          <button
            className="icon"
            aria-label="Workspace guide"
            title="Workspace guide"
            onClick={() => setDialog("help")}
          >
            <CircleHelp />
          </button>
          <Profile user={user} />
        </div>
      </header>
      {error && <p role="alert">{error}</p>}
      {page === "Cases" ? (
        <div className={"workspace" + (detail ? " show-detail" : "")}>
          <Inbox
            data={data}
            selected={item}
            choose={choose}
            create={viewer ? undefined : () => setDialog("new")}
            now={now}
          />
          {item ? (
            <main className="desk" key={item.id}>
              <div className="desk-inner">
                <div className="line case-top">
                  <div className="tools">
                    <button
                      className="icon back"
                      aria-label="Back to inbox"
                      onClick={() => setDetail(false)}
                    >
                      <ArrowLeft />
                    </button>
                    <span className="case-id">{caseNumber(item.id)}</span>
                    <Badge status={item.status} />
                  </div>
                  <div className="tools">
                    <CaseAssistant key={item.version} item={item} />
                    <button
                      className="history"
                      aria-label="History"
                      onClick={() => setDialog("history")}
                    >
                      <History /> <span>History</span>
                    </button>
                    <div className="pager">
                      <button
                        aria-label="Previous case"
                        disabled={index === 0}
                        onClick={() => choose(data.cases[index - 1])}
                      >
                        <ChevronLeft />
                      </button>
                      <button
                        aria-label="Next case"
                        disabled={index === data.cases.length - 1}
                        onClick={() => choose(data.cases[index + 1])}
                      >
                        <ChevronRight />
                      </button>
                    </div>
                  </div>
                </div>
                <h1>{item.finding.title}</h1>
                <div className="meta">
                  <span>
                    <UserRound />
                    {item.customer}
                  </span>
                  <b>·</b>
                  <span>
                    <ShoppingBag />
                    {item.order}
                  </span>
                  <b>·</b>
                  <span>
                    <Clock3 />
                    {ago(item.created, now)}
                  </span>
                </div>
                <ServiceStatus
                  service={data.operations.cases[item.id]}
                  now={now}
                />
                <div className="columns">
                  <div className="stack">
                    <Complaint
                      item={item}
                      product={productFor(data, item)}
                      addEvidence={
                        viewer ? undefined : () => setDialog("evidence")
                      }
                    />
                    <Investigation
                      item={item}
                      flags={data.operations.flags?.[item.id]}
                    />
                  </div>
                  {viewer ? (
                    <section className="viewer-history">
                      <Timeline item={item} />
                    </section>
                  ) : (
                    <Resolution
                      key={item.id}
                      data={data}
                      item={item}
                      submit={review}
                      update={updateCase}
                      addPhoto={() => setDialog("photo")}
                    />
                  )}
                </div>
              </div>
            </main>
          ) : (
            <main className="loading">
              {viewer ? (
                <p>No cases to review yet.</p>
              ) : (
                <button className="primary" onClick={() => setDialog("new")}>
                  <Plus />
                  Create a case
                </button>
              )}
            </main>
          )}
        </div>
      ) : page === "Test lab" ? (
        <TestLab data={data} />
      ) : page === "Insights" ? (
        <Insights
          data={data}
          open={(target) => {
            setPage("Cases");
            choose(target);
          }}
        />
      ) : (
        <Resources key={page} page={page} data={data} />
      )}
      {dialog === "new" && (
        <CaseForm data={data} close={close} done={created} />
      )}
      {dialog === "evidence" && (
        <CaseForm
          data={data}
          existing={item}
          close={close}
          done={(changed) => {
            updateCase(changed);
            close();
          }}
        />
      )}
      {dialog === "history" && item && (
        <Dialog title={caseNumber(item.id)} close={close}>
          <Timeline item={item} />
        </Dialog>
      )}
      {dialog === "photo" && item && (
        <PhotoFollowUp
          item={item}
          close={close}
          done={(changed) => {
            updateCase(changed);
            close();
          }}
        />
      )}
      {dialog === "help" && (
        <Dialog title="Workspace guide" close={close}>
          <p>
            This is a demo with fictional orders and sample warranty terms. Use
            synthetic data only.
          </p>
          <h3>Investigate a complaint</h3>
          <p>
            Open Test lab to try fictional claims with sample stock. Test runs
            leave your cases and inventory unchanged.
          </p>
          <p>
            Choose New case and load an example, or enter your own. Expand a
            check to see the source.{" "}
            {data.vision
              ? "Local CLIP compares photos with catalog views and checks for damage or missing hardware. Verify the part before approval."
              : "Install the local photo model to analyze new uploads. The sample split is annotated."}
          </p>
          <h3>Review the decision</h3>
          <p>
            Approving reserves one item. Choose New case → Out of stock to try
            sourcing or send a substitute for manager approval. Find pending
            requests using the Manager review inbox filter. No emails, shipments
            or refunds are sent.
          </p>
          <p>Use Ctrl + K to search your inbox and History to trace a case.</p>
        </Dialog>
      )}
    </>
  );
}
