export type Status =
  | "In review"
  | "Needs info"
  | "Waiting"
  | "Escalated"
  | "Approved"
  | "Closed"
  | "Sourcing"
  | "Manager review";
export type PlanOption = {
  kind: "source" | "substitute" | "exchange";
  sku: string;
  name: string;
  cost: number;
  savings: number;
  reason: string;
  policy: string;
};
export type Part = { sku: string; name: string; cost: number; step: string };
export type Product = {
  sku: string;
  name: string;
  image: string;
  merchant?: boolean;
  replacement_cost: number;
  parts: Part[];
};
export type ProductMatch = {
  sku: string;
  name: string;
  upc: string;
  images: string[];
  code: string;
  via: "SKU" | "UPC" | "Formatted SKU" | "Check OCR";
};
export type Check = {
  summary: string;
  title: string;
  detail: string;
  passed: boolean;
  source: string;
  evidence: string;
};
export type Source = {
  ref: string;
  title: string;
  text: string;
  product: string | null;
};
export type EvidenceReport = {
  timings_ms?: Record<string, number>;
  summary: string;
  conflicts: string[];
  steps: {
    stage: string;
    confidence: "High" | "Moderate" | "Low" | "Unrated";
    basis: string;
    refs: string[];
  }[];
  sources: Source[];
  method: string;
};
export type Invoice = {
  product: string | null;
  order: string | null;
  purchased: string | null;
  method: string;
  conflicts?: ("order" | "product" | "purchased")[];
  // Existing cases may predate line-item extraction.
  items?: { model_number: string; description: string; page: number }[];
  catalog_matches?: ProductMatch[];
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
  supply?: {
    reference: string;
    supplier: string;
    sku: string;
    state: string;
    requested_at: string;
    eta: string | null;
    follow_up_at: string | null;
    last_note?: string;
    delivery?: string;
  };
  proposal?: { option: PlanOption; note: string };
  fulfillment?: PlanOption;
  photo_requested?: boolean;
  previous_photos?: {
    version: number;
    replaced_at: string;
    photo: Case["photo"];
    outcome: Case["finding"]["outcome"];
  }[];
  document: string | null;
  invoice: Invoice;
  photo: {
    views?: Case["photo"][];
    result: string;
    detail: string;
    score: number | null;
    prompt_signal?: "break" | "dent" | "scratch" | "intact" | null;
    class_margin?: number | null;
    signal?: string | null;
    comparison?: "similar" | "uncertain" | "mismatch" | "unavailable";
    reference?: string | null;
    similarity?: number | null;
    compared?: number;
  };
  finding: {
    title: string;
    report?: EvidenceReport | null;
    issue: string;
    checks: Check[];
    part: string | null;
    outcome: "replace" | "refer" | "request";
    reasons: string[];
    writer: string;
    photo_request?: string | null;
    options?: PlanOption[];
  };
  reply: string;
  contact?: { due?: string | null; pending?: string; safety?: boolean };
  events: {
    actor?: string;
    title: string;
    detail: string;
    at: string;
    channel?: string;
    next_contact?: string;
  }[];
};
export type Service = {
  priority: "Normal" | "High" | "Urgent" | "Done";
  target: string;
  due?: string;
  next?: string;
  reason?: string;
  overdue: boolean;
  manager: boolean;
  completed?: string;
  duration?: number;
  on_time?: boolean;
  customer_due?: string | null;
  contact_due?: boolean;
  opened_day: string;
  resolved_day?: string;
  savings: number;
};
export type Workspace = {
  operations: {
    as_of: string;
    today: string;
    cases: Record<number, Service>;
    flags?: Record<number, string[]>;
  };
  catalog_size: number;
  products: Product[];
  inventory: Record<string, number>;
  substitutes: {
    original: string;
    sku: string;
    name: string;
    cost: number;
    fit: string;
  }[];
  manager_enabled: boolean;
  policies: { ref: string; title: string; text: string }[];
  cases: Case[];
  vision: boolean;
};

export type Action =
  "approve" | "request" | "request_photo" | "escalate" | "close" | "save_reply";
export type Review = (action: Action, note?: string) => Promise<void>;

export function casePhoto(item: Case) {
  return `/api/cases/${item.id}/files/photo?v=${item.version}`;
}

export async function loadSample(path: string) {
  const response = await fetch(path);
  if (!response.ok) throw new Error("Could not load the sample attachment.");
  return response.blob();
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/" + path, {
    cache: "no-store",
    ...options,
    headers: { ...options?.headers, "X-ResolveIQ": "workspace" },
  });
  if (response.status === 401 && !path.startsWith("auth/"))
    window.dispatchEvent(new Event("session-ended"));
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

export function productFor(data: Workspace, item: Case): Product {
  const demo = data.products.find((p) => p.sku === item.product);
  if (demo) return demo;
  const match = item.invoice.catalog_matches?.find(
    (m) => m.sku === item.product,
  );
  return {
    sku: item.product,
    name: match?.name ?? item.product,
    image: match?.images[0] ?? "",
    merchant: true,
    parts: [],
    replacement_cost: 0,
  };
}

export function productImage(product: Product) {
  if (product.merchant)
    return product.image ? "/api/catalog/images/" + product.image : "";
  return "/products/" + product.image + ".webp";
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
