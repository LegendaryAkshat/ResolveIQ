export type Status =
  "In review" | "Needs info" | "Waiting" | "Escalated" | "Approved" | "Closed";
export type Part = { sku: string; name: string; cost: number; step: string };
export type Product = {
  sku: string;
  name: string;
  image: string;
  replacement_cost: number;
  parts: Part[];
};
export type Check = {
  summary: string;
  title: string;
  detail: string;
  passed: boolean;
  source: string;
  evidence: string;
};
export type Invoice = {
  product: string | null;
  order: string | null;
  purchased: string | null;
  method: string;
  conflicts?: ("order" | "product" | "purchased")[];
  // Existing cases may predate line-item extraction.
  items?: { model_number: string; description: string; page: number }[];
  needs_review?: boolean;
  item_note?: string | null;
};
export type Case = {
  id: number;
  version: number;
  created: string;
  order: string;
  product: string;
  customer: string;
  complaint: string;
  status: Status;
  sample: boolean;
  document: string | null;
  invoice: Invoice;
  photo: { result: string; detail: string; score: number | null };
  finding: {
    title: string;
    issue: string;
    checks: Check[];
    part: string | null;
    outcome: "replace" | "refer" | "request";
    reasons: string[];
    writer: string;
  };
  reply: string;
  events: { title: string; detail: string; at: string }[];
};
export type Workspace = {
  products: Product[];
  inventory: Record<string, number>;
  policies: { ref: string; title: string; text: string }[];
  cases: Case[];
  vision: boolean;
};

export type Action =
  "approve" | "request" | "escalate" | "close" | "save_reply";
export type Review = (action: Action, note?: string) => Promise<void>;

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/" + path, {
    cache: "no-store",
    ...options,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(
      typeof body?.detail === "string"
        ? body.detail
        : "Unable to complete the request. Check your input and try again.",
    );
  }
  return response.json();
}

export function productFor(data: Workspace, item: Case) {
  return data.products.find((p) => p.sku === item.product)!;
}
export function money(amount: number) {
  return "₹" + amount.toLocaleString("en-IN");
}
export function caseNumber(id: number) {
  return "RQ-" + String(id).padStart(4, "0");
}
export function ago(created: string, now: number) {
  const minutes = Math.floor((now - Date.parse(created)) / 60000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return minutes + "m ago";
  if (minutes < 1440) return Math.floor(minutes / 60) + "h ago";
  return Math.floor(minutes / 1440) + "d ago";
}
export function formattedDate(value: string) {
  return new Date(value).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
