import { useState, type FormEvent } from "react";
import {
  CalendarClock,
  Mail,
  MessagesSquare,
  PencilLine,
  Sparkles,
} from "lucide-react";
import { api, type Case, type Service, type Review } from "./data";
import { CopyButton, Dialog } from "./shared";
import { ist } from "./service";

type Panel =
  "Compose" | "Conversation" | "Follow-up" | "Log contact" | "Review reply";
type Draft = { subject: string | null; text: string; reason: string };
type Props = {
  item: Case;
  service?: Service;
  update: (item: Case) => void;
  submit: Review;
  edit: () => void;
  stockChanged: boolean;
  today: string;
};

function RemindAfter({ optional = false }: { optional?: boolean }) {
  return (
    <label>
      Next customer follow-up
      <select name="hours" defaultValue={optional ? "" : "24"}>
        {optional && <option value="">No reminder</option>}
        {[1, 4, 12, 24, 48, 72, 168].map((h) => (
          <option value={h} key={h}>
            In{" "}
            {h < 24
              ? h + " hour" + (h === 1 ? "" : "s")
              : h / 24 + " day" + (h === 24 ? "" : "s")}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Communication({
  item,
  service,
  update,
  submit,
  edit,
  stockChanged,
  today,
}: Props) {
  const [panel, setPanel] = useState<Panel>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [channel, setChannel] = useState("Email");
  const [tone, setTone] = useState("Warm");
  const [purpose, setPurpose] = useState("Update");
  const [draft, setDraft] = useState<Draft>();
  const [direction, setDirection] = useState("incoming");
  const [outgoing, setOutgoing] = useState("");
  const [notice, setNotice] = useState("");
  const closed = item.status === "Approved" || item.status === "Closed";
  const pending = !!item.contact?.pending;
  const messages = item.events.filter((e) => e.channel).toReversed();
  const follow = service?.customer_due;
  const latestDraft = item.events.findLast(
    (e) => !e.channel && !e.title.startsWith("Customer"),
  );
  const edited = latestDraft?.title === "Reply edited";
  const editedToday =
    edited &&
    new Date(latestDraft.at).toLocaleDateString("sv-SE", {
      timeZone: "Asia/Kolkata",
    }) === today;
  const elapsedEta =
    item.status === "Sourcing" &&
    item.supply?.eta &&
    item.supply.eta < today &&
    !editedToday;
  const text = draft?.subject
    ? "Subject: " + draft.subject + "\n\n" + draft.text
    : draft?.text || "";
  const base = "cases/" + item.id + "/";

  function show(next?: Panel) {
    if (busy) return;
    setPanel(next);
    setError("");
    if (next) setNotice("");
  }
  async function perform(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function generate(
    nextChannel = channel,
    nextTone = tone,
    nextPurpose = purpose,
  ) {
    void perform(async () => {
      const result = await api<Draft>(base + "compose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version: item.version,
          channel: nextChannel,
          tone: nextTone,
          purpose: nextPurpose,
        }),
      });
      setChannel(nextChannel);
      setTone(nextTone);
      setPurpose(nextPurpose);
      setDraft(result);
    });
  }
  function compose() {
    show("Compose");
    setDraft(undefined);
    generate(
      channel,
      tone,
      !pending && (follow || item.status === "Waiting")
        ? "Follow-up"
        : "Update",
    );
  }
  function log(incoming: boolean, body = "") {
    setDirection(incoming ? "incoming" : "outgoing");
    setOutgoing(body);
    show("Log contact");
  }
  function record(payload: object, code = "") {
    void perform(async () => {
      const changed = await api<Case>(base + "contact", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(code ? { "X-Manager-Code": code } : {}),
        },
        body: JSON.stringify({ version: item.version, ...payload }),
      });
      update(changed);
      setNotice(changed.events.at(-1)?.title || "Saved");
      setPanel(undefined);
    });
  }
  function saveContact(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const hours = form.get("hours") ? Number(form.get("hours")) : undefined;
    const body = String(form.get("body") || "").trim();
    if (panel === "Follow-up") return record({ action: "schedule", hours });
    if (!body) return setError("Enter the message or review note first.");
    if (panel === "Review reply")
      return record(
        { action: "reviewed", note: body },
        String(form.get("code") || "").trim(),
      );
    record({ action: direction, channel, text: body, hours });
  }

  return (
    <section className="panel reply contact-panel">
      <div className="line">
        <h3>
          <Mail />
          Customer reply
        </h3>
        <div className="tools">
          {(!stockChanged || edited) && !elapsedEta && !pending && (
            <>
              <button
                className="icon"
                aria-label="Edit reply"
                title="Edit reply"
                onClick={edit}
              >
                <PencilLine />
              </button>
              <CopyButton text={item.reply} />
            </>
          )}
        </div>
      </div>
      {pending ? (
        <div className="inbound">
          <strong>
            {item.contact?.safety
              ? "Safety concern · Manager review"
              : "New customer reply"}
          </strong>
          <p>{messages[0]?.detail}</p>
          <button
            className="secondary wide"
            onClick={() => show("Review reply")}
          >
            Review reply
          </button>
        </div>
      ) : stockChanged && !edited ? (
        <p>Stock changed. Recheck the case before offering a replacement.</p>
      ) : elapsedEta ? (
        <p>
          The warehouse estimate has passed. Prepare a fresh update before
          contacting the customer.
        </p>
      ) : (
        <>
          {stockChanged && (
            <small className="warn">
              Stock changed. Verify this draft before using it.
            </small>
          )}
          <p>{item.reply}</p>
          <small>
            Draft only ·{" "}
            {edited
              ? "Edited by reviewer"
              : item.status === "Waiting" && item.photo_requested
                ? "Photo request"
                : item.status === "In review" || item.status === "Needs info"
                  ? item.finding.writer
                  : "Case update"}
          </small>
        </>
      )}
      <div className="contact-actions">
        <button className="secondary" onClick={compose}>
          <Sparkles />
          Compose
        </button>
        <button className="secondary" onClick={() => show("Conversation")}>
          <MessagesSquare />
          Conversation{messages.length ? " (" + messages.length + ")" : ""}
        </button>
      </div>
      {!closed && !pending && (
        <button
          className="follow-line"
          data-late={!!service?.contact_due}
          onClick={() => show("Follow-up")}
        >
          <CalendarClock />
          {follow
            ? (service?.contact_due ? "Follow-up due · " : "Follow up · ") +
              ist(follow)
            : "Schedule follow-up"}
        </button>
      )}
      {notice && (
        <small className="success" role="status">
          {notice}
        </small>
      )}

      {panel && (
        <Dialog
          title={panel === "Compose" ? "Compose reply" : panel}
          close={() => show()}
        >
          <div className="contact-dialog">
            <small>
              {item.customer} · {item.order} · {item.status}
            </small>
            {panel === "Compose" && (
              <>
                <div className="composer-options">
                  <label>
                    Channel
                    <select
                      value={channel}
                      disabled={busy}
                      onChange={(e) => generate(e.target.value)}
                    >
                      <option>Email</option>
                      <option>Chat</option>
                    </select>
                  </label>
                  <label>
                    Tone
                    <select
                      value={tone}
                      disabled={busy}
                      onChange={(e) => generate(channel, e.target.value)}
                    >
                      <option>Warm</option>
                      <option>Concise</option>
                      <option>Formal</option>
                    </select>
                  </label>
                  <label>
                    Purpose
                    <select
                      value={purpose}
                      disabled={busy || closed}
                      onChange={(e) => generate(channel, tone, e.target.value)}
                    >
                      <option>Update</option>
                      <option>Follow-up</option>
                    </select>
                  </label>
                </div>
                {busy && <small role="status">Preparing draft…</small>}
                {draft && (
                  <>
                    <div className="line">
                      <strong>{draft.reason}</strong>
                      <CopyButton label="Copy composed reply" text={text} />
                    </div>
                    {draft.subject && <strong>{draft.subject}</strong>}
                    <label>
                      Message
                      <textarea
                        rows={9}
                        value={draft.text}
                        maxLength={1900}
                        disabled={busy}
                        onChange={(e) =>
                          setDraft({ ...draft, text: e.target.value })
                        }
                      />
                    </label>
                    <small>
                      Changing the options regenerates the text. Saving replaces
                      the case draft. Nothing is sent.
                    </small>
                    <div className="actions">
                      {!pending && (
                        <button
                          className="secondary"
                          disabled={busy || !draft.text.trim()}
                          onClick={() => log(false, text)}
                        >
                          Log as sent
                        </button>
                      )}
                      <button
                        className="primary"
                        disabled={busy || !draft.text.trim()}
                        onClick={() =>
                          perform(async () => {
                            await submit("save_reply", text);
                            setPanel(undefined);
                            setNotice("Draft saved");
                          })
                        }
                      >
                        Save draft
                      </button>
                    </div>
                  </>
                )}
              </>
            )}
            {(panel === "Conversation" || panel === "Review reply") && (
              <>
                <div className="conversation">
                  {messages.map((e, i) => (
                    <div
                      className="message"
                      key={i}
                      data-incoming={e.title === "Customer replied"}
                    >
                      <strong>
                        {e.title === "Customer replied"
                          ? item.customer
                          : "Support"}
                      </strong>
                      <small>
                        {e.channel} · {ist(e.at)}
                      </small>
                      <p>{e.detail}</p>
                      {e.next_contact && (
                        <small>Reminder set for {ist(e.next_contact)}</small>
                      )}
                    </div>
                  ))}
                  <div className="message" data-incoming="true">
                    <strong>Original complaint</strong>
                    <small>{ist(item.created)}</small>
                    <p>{item.complaint}</p>
                  </div>
                </div>
                {panel === "Conversation" && (
                  <>
                    <small>
                      Record messages exchanged through your own support
                      channel. Drafts and internal notes stay separate.
                    </small>
                    <div className="actions">
                      {!closed && (
                        <button className="secondary" onClick={() => log(true)}>
                          Log incoming
                        </button>
                      )}
                      {pending ? (
                        <button
                          className="primary"
                          onClick={() => show("Review reply")}
                        >
                          Review reply
                        </button>
                      ) : (
                        <button className="primary" onClick={() => log(false)}>
                          Log outgoing
                        </button>
                      )}
                    </div>
                  </>
                )}
              </>
            )}
            {panel === "Review reply" && (
              <form onSubmit={saveContact}>
                <label>
                  Review note
                  <textarea rows={3} name="body" required maxLength={500} />
                </label>
                {item.contact?.safety && (
                  <label>
                    Manager code
                    <input
                      type="password"
                      name="code"
                      autoComplete="off"
                      required
                    />
                  </label>
                )}
                <small>
                  Review all incoming messages above. Add new evidence
                  separately. This records your review and leaves the claim
                  decision unchanged.
                </small>
                <button className="primary" disabled={busy}>
                  Mark reviewed
                </button>
              </form>
            )}
            {panel === "Log contact" && (
              <form onSubmit={saveContact}>
                <label>
                  Channel
                  <select
                    value={channel}
                    onChange={(e) => setChannel(e.target.value)}
                  >
                    <option>Email</option>
                    <option>Chat</option>
                  </select>
                </label>
                <label>
                  {direction === "incoming"
                    ? "Customer message"
                    : "Message sent"}
                  <textarea
                    rows={5}
                    name="body"
                    maxLength={2000}
                    required
                    defaultValue={direction === "incoming" ? "" : outgoing}
                  />
                </label>
                {direction === "outgoing" && !closed && (
                  <RemindAfter optional />
                )}
                <label className="toggle">
                  <input required type="checkbox" />
                  {direction === "outgoing"
                    ? "I already sent this message outside ResolveIQ."
                    : "I received this message from the customer."}
                </label>
                <small>
                  {direction === "incoming"
                    ? "Receiving a reply pauses replacement approval until reviewed."
                    : "Logging contact replaces any existing customer reminder."}
                </small>
                <button className="primary" disabled={busy}>
                  Record message
                </button>
              </form>
            )}
            {panel === "Follow-up" && (
              <form onSubmit={saveContact}>
                {follow && <strong>Currently due {ist(follow)}</strong>}
                <RemindAfter />
                <small>
                  Internal reminder only. The claim deadline and supplier check
                  stay in place.
                </small>
                <div className="actions">
                  {follow && (
                    <button
                      className="secondary"
                      type="button"
                      disabled={busy}
                      onClick={() => record({ action: "cancel" })}
                    >
                      Cancel reminder
                    </button>
                  )}
                  <button className="primary" disabled={busy}>
                    Save reminder
                  </button>
                </div>
              </form>
            )}
            {error && <p role="alert">{error}</p>}
          </div>
        </Dialog>
      )}
    </section>
  );
}
