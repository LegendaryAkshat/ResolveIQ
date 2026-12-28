import { useState } from "react";
import Image from "next/image";
import { FileDown, Flag, Timer } from "lucide-react";
import { type Case, type EvidenceReport } from "./data";
import { Dialog } from "./shared";

export function ReportLink({ path }: { path: string }) {
  return (
    <a className="report-link" href={"/api/" + path} download>
      <FileDown aria-hidden="true" /> Download PDF
    </a>
  );
}

export function ReviewFlags({ flags }: { flags?: string[] }) {
  if (!flags?.length) return null;
  return (
    <section className="review-flags">
      <h3>
        <Flag /> Check before approval
      </h3>
      <ul>
        {flags.map((f, i) => (
          <li key={i}>{f}</li>
        ))}
      </ul>
      <small>
        These matches can have ordinary explanations. Verify them before
        deciding.
      </small>
    </section>
  );
}

export function Timings({ report }: { report: EvidenceReport }) {
  const values = Object.entries(report.timings_ms ?? {});
  if (!values.length) return null;
  const peak = Math.max(0.001, ...values.map(([, v]) => v));
  return (
    <details className="stage-times">
      <summary>
        <Timer /> Stage timings
      </summary>
      {values.map(([label, time]) => (
        <div key={label}>
          <span>{label}</span>
          <span className="stage-track">
            <span style={{ width: (100 * time) / peak + "%" }} />
          </span>
          <strong>
            {time < 1 ? "<1" : Math.round(time).toLocaleString("en-IN")} ms
          </strong>
        </div>
      ))}
      <small>
        Measured processing time. Parallel checks overlap. Network and human
        review time are excluded.
      </small>
    </details>
  );
}

export function Views({ photo, src }: { photo: Case["photo"]; src: string }) {
  const [open, setOpen] = useState<number>();
  const views = photo.views;
  if (!views?.length) return null;
  const image = (i: number) =>
    src + (src.includes("?") ? "&" : "?") + "view=" + i;
  return (
    <div className="claim-angles">
      <strong>{views.length} views compared</strong>
      <p>{photo.detail}</p>
      {views.map((view, i) => (
        <button key={i} onClick={() => setOpen(i)}>
          <Image src={image(i)} height={60} width={74} alt="" />
          <span>
            <b>
              View {i + 1} · {view.comparison}
            </b>
            {view.detail}
          </span>
        </button>
      ))}
      {open !== undefined && views[open] && (
        <Dialog
          title={"Customer view " + (open + 1)}
          close={() => setOpen(undefined)}
        >
          <Image
            className="preview"
            src={image(open)}
            width={580}
            height={480}
            alt={"Customer view " + (open + 1)}
          />
          <p>{views[open].detail}</p>
        </Dialog>
      )}
    </div>
  );
}
