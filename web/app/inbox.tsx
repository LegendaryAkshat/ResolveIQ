import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import { Box, Check, Plus, Search, SlidersHorizontal, X } from "lucide-react";
import {
  ago,
  caseNumber,
  productFor,
  productImage,
  type Product,
  type Case,
  type Status,
  type Workspace,
} from "./data";
import { Badge } from "./shared";
import { byPriority } from "./service";

function ProductThumbnail({ product }: { product: Product }) {
  const src = productImage(product);
  if (!src)
    return (
      <span className="thumb missing-photo">
        <Box />
      </span>
    );
  return (
    <Image
      className="thumb"
      src={src}
      alt=""
      width={54}
      height={54}
      style={product.merchant ? { objectFit: "contain" } : undefined}
    />
  );
}

type Filter =
  | "All cases"
  | "Manager attention"
  | "Overdue"
  | "Follow-ups"
  | "Follow-ups due"
  | "New replies"
  | Status;
const filters: Filter[] = [
  "All cases",
  "Manager attention",
  "Overdue",
  "New replies",
  "Follow-ups due",
  "Follow-ups",
  "In review",
  "Manager review",
  "Sourcing",
  "Needs info",
  "Escalated",
  "Waiting",
  "Approved",
  "Closed",
];

export function Inbox({
  data,
  selected,
  choose,
  create,
  now,
}: {
  data: Workspace;
  selected?: Case;
  choose: (item: Case) => void;
  create?: () => void;
  now: number;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<Filter>("All cases");
  const [open, setOpen] = useState(false);
  const [priorityFirst, setPriorityFirst] = useState(false);
  const service = data.operations.cases;
  const overdue = data.cases.filter((c) => service[c.id]?.overdue).length;
  const pending = data.cases.filter(
    (item) => item.status === "Manager review",
  ).length;
  const shown = data.cases.filter((item) => {
    const haystack = [
      caseNumber(item.id),
      item.order,
      item.customer,
      item.finding.title,
      productFor(data, item).name,
      item.product,
      item.supply?.supplier,
      item.supply?.reference,
      item.finding.part,
    ].join(" ");
    return (
      (filter === "All cases" ||
        item.status === filter ||
        (filter === "New replies" && item.contact?.pending) ||
        (filter === "Follow-ups due" && service[item.id]?.contact_due) ||
        (filter === "Follow-ups" && service[item.id]?.customer_due) ||
        (filter === "Manager attention" && service[item.id]?.manager) ||
        (filter === "Overdue" && service[item.id]?.overdue)) &&
      haystack.toLowerCase().includes(search.trim().toLowerCase())
    );
  });
  if (filter.startsWith("Follow-ups")) {
    shown.sort(
      (a, b) =>
        Date.parse(service[a.id].customer_due!) -
        Date.parse(service[b.id].customer_due!),
    );
  } else if (
    priorityFirst ||
    filter === "Manager attention" ||
    filter === "Overdue"
  ) {
    shown.sort(byPriority(service));
  }
  useEffect(() => {
    const focus = (e: KeyboardEvent) => {
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key === "k" &&
        !document.querySelector("dialog[open]")
      ) {
        e.preventDefault();
        input.current?.focus();
      }
    };
    document.addEventListener("keydown", focus);
    return () => document.removeEventListener("keydown", focus);
  }, []);
  return (
    <aside className="inbox">
      <div className="inbox-head">
        <div className="line">
          <h2>
            Case inbox <span className="count">{shown.length}</span>
          </h2>
          {create ? (
            <button className="primary small" onClick={create}>
              <Plus /> New case
            </button>
          ) : (
            <span className="viewer-note">Read only</span>
          )}
        </div>
        <div className="search-row">
          <label className="search">
            <Search />
            <input
              aria-label="Search cases"
              ref={input}
              placeholder="Search cases..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {!search && <kbd>Ctrl K</kbd>}
          </label>
          <div
            className="filter"
            onBlur={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") setOpen(false);
            }}
          >
            <button
              aria-expanded={open}
              aria-label="Filter cases"
              className="secondary"
              onClick={() => setOpen(!open)}
            >
              <SlidersHorizontal />
            </button>
            {open && (
              <div className="menu">
                {filters.map((f) => (
                  <button
                    key={f}
                    onClick={() => {
                      setOpen(false);
                      setFilter(f);
                    }}
                  >
                    {f}
                    {filter === f && <Check />}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
        <div className="inbox-priority">
          <button
            className="priority-toggle"
            aria-pressed={priorityFirst}
            onClick={() => setPriorityFirst(!priorityFirst)}
          >
            Priority first
          </button>
          {overdue > 0 && (
            <button
              className="late-link"
              onClick={() => {
                setFilter("Overdue");
                setSearch("");
              }}
            >
              {overdue} overdue
            </button>
          )}
        </div>
        {filter === "All cases" && pending > 0 && (
          <button
            className="chip"
            onClick={() => {
              setFilter("Manager review");
              setSearch("");
            }}
          >
            {pending} awaiting manager review
          </button>
        )}
        {filter !== "All cases" && (
          <button className="chip" onClick={() => setFilter("All cases")}>
            {filter}
            <X />
          </button>
        )}
      </div>
      <div className="case-list">
        {shown.map((item) => (
          <button
            key={item.id}
            className="case"
            aria-current={selected?.id === item.id}
            onClick={() => choose(item)}
          >
            <ProductThumbnail product={productFor(data, item)} />
            <span className="case-content">
              <span className="line">
                <strong>{item.finding.title}</strong>
                <time>{ago(item.created, now)}</time>
              </span>
              <span className="case-label">
                {caseNumber(item.id)} <b>·</b> {item.customer}
              </span>
              <span className="case-flags">
                <Badge status={item.status} />
                {item.contact?.pending ? (
                  <small className="contact-flag">New reply</small>
                ) : (
                  service[item.id]?.contact_due && (
                    <small className="contact-flag">Follow-up due</small>
                  )
                )}
                {service[item.id]?.due && (
                  <span
                    className="priority-label"
                    data-level={service[item.id].priority}
                  >
                    {service[item.id].overdue
                      ? "Overdue"
                      : service[item.id].priority}
                  </span>
                )}
              </span>
            </span>
          </button>
        ))}
        {!shown.length && (
          <div className="empty">
            <p>
              {data.cases.length ? "No matching cases" : "Your inbox is empty."}
            </p>
            {data.cases.length > 0 && (
              <button
                className="link"
                onClick={() => {
                  setSearch("");
                  setFilter("All cases");
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
