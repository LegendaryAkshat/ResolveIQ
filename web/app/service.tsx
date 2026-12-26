import { Clock3, ShieldAlert, CheckCircle2 } from "lucide-react";
import type { Case, Service } from "./data";

const priority = { Urgent: 0, High: 1, Normal: 2, Done: 3 };

export function byPriority(service: Record<number, Service>) {
  return (a: Case, b: Case) => {
    const x = service[a.id],
      y = service[b.id];
    if (!x || !y) return b.id - a.id;
    return (
      priority[x.priority] - priority[y.priority] ||
      Date.parse(x.due ?? x.target) - Date.parse(y.due ?? y.target) ||
      Date.parse(a.created) - Date.parse(b.created) ||
      a.id - b.id
    );
  };
}

export function ist(iso: string) {
  return (
    new Date(iso).toLocaleString("en-IN", {
      day: "numeric",
      month: "short",
      hour: "numeric",
      minute: "2-digit",
      timeZone: "Asia/Kolkata",
    }) + " IST"
  );
}

export function elapsed(seconds: number) {
  const minutes = Math.floor(Math.abs(seconds) / 60);
  if (!minutes) return "<1m";
  if (minutes < 60) return minutes + "m";
  const hours = Math.floor(minutes / 60);
  return hours >= 24
    ? Math.floor(hours / 24) + "d " + (hours % 24) + "h"
    : hours + "h " + (minutes % 60) + "m";
}

export function deadline(service: Service, now: number) {
  if (!service.due)
    return service.on_time == null
      ? "Completed"
      : service.on_time
        ? "On time"
        : "Completed late";
  const time = elapsed((Date.parse(service.due) - now) / 1000);
  return service.overdue ? time + " overdue" : time + " left";
}

export function ServiceStatus({
  service,
  now,
}: {
  service?: Service;
  now: number;
}) {
  if (!service) return null;
  if (!service.due)
    return (
      <div
        className="sla-finished"
        data-level={service.on_time === false ? "High" : "Done"}
      >
        <CheckCircle2 /> {deadline(service, now)}
        {service.duration != null &&
          " · Decision in " + elapsed(service.duration)}
      </div>
    );
  return (
    <div className="service-status" data-level={service.priority}>
      <div className="service-summary">
        <strong>
          {service.manager ? <ShieldAlert /> : <Clock3 />}
          {service.priority} · {deadline(service, now)}
        </strong>
        <span>
          {service.reason} · {ist(service.due)}
        </span>
      </div>
      <p>
        {service.manager && <b>Manager attention · </b>}
        {service.next}
      </p>
      {service.due !== service.target && (
        <small>Decision due {ist(service.target)}</small>
      )}
    </div>
  );
}
