import { api, loadSample, type Case } from "./data";

export type TestInput = {
  product: string;
  order: string;
  complaint: string;
  reported: string;
  stockMode?: string;
  text: string;
  samplePdf?: boolean;
  invoice?: File;
  photo?: File;
  morePhotos?: File[];
  samplePhoto?: string;
};

export type TestResult = Pick<Case, "invoice" | "photo"> & {
  finding: Case["finding"] & { reply: string };
};

export type Scenario = {
  name: string;
  why: string;
  input: TestInput;
  expected: Case["finding"]["outcome"];
  part: string;
  tryPhotos?: boolean;
};

const desk: TestInput = {
  product: "LYN-02",
  order: "ORD-61234",
  complaint:
    "The hardware kit is missing from my desk. Can you send the bolts?",
  reported: "2026-12-22",
  text: "Order ID: ORD-61234\nSKU: LYN-02\nDate: 2026-12-08",
};

const chair: TestInput = {
  product: "AAR-01",
  order: "ORD-48291",
  complaint: "The front leg cracked when I unpacked the chair.",
  reported: desk.reported,
  text: "Order ID: ORD-48291\nSKU: AAR-01\nDate: 2026-12-13",
};

export const photoExamples = [
  { label: "Broken leg", image: "snapped", claim: chair },
  {
    label: "Scratched drawer",
    image: "scratches",
    claim: { ...desk, complaint: "The drawer is scratched across the front." },
  },
  {
    label: "Dented drawer",
    image: "dent",
    claim: { ...desk, complaint: "There is a dent on the drawer." },
  },
  {
    label: "Missing bolt",
    image: "short",
    claim: {
      ...chair,
      complaint: "The hardware kit is missing one of the bolts.",
    },
  },
  {
    label: "Full tray",
    image: "full",
    claim: {
      ...chair,
      complaint: "The hardware kit is missing one of the bolts.",
    },
  },
  { label: "Wrong product", image: "sofa", claim: chair },
];

export const scenarios: Scenario[] = [
  {
    name: "Missing hardware",
    input: desk,
    expected: "replace",
    part: "LYN-HW-01",
    why: "Day 14 is the last covered day. Move the report date forward one day to test the limit.",
  },
  {
    name: "Wrong order",
    input: { ...desk, order: "ORD-61235" },
    expected: "refer",
    part: "LYN-HW-01",
    why: "The customer and invoice have different order IDs. Correct the claim to ORD-61234 and rerun.",
  },
  {
    name: "Two-item PDF",
    input: {
      ...chair,
      complaint: "The chair arrived without the bolts.",
      text: "",
      samplePdf: true,
    },
    expected: "request",
    part: "AAR-HW-02",
    why: "The PDF has two item codes but no order SKU. The reviewer needs proof of the product.",
  },
  {
    name: "Conflicting SKUs",
    input: { ...desk, text: desk.text + "\nSKU: ELM-04" },
    expected: "refer",
    part: "LYN-HW-01",
    why: "Two distinct SKUs appear on one invoice. Remove the last line and compare the result.",
  },
  {
    name: "Late report",
    input: { ...desk, reported: "2026-12-23" },
    expected: "refer",
    part: "LYN-HW-01",
    why: "A missing part reported on day 15 is outside the 14-day window.",
  },
  {
    name: "No damage photo",
    input: chair,
    tryPhotos: true,
    expected: "request",
    part: "AAR-FL-01",
    why: "Run without a photo first. Then compare the cracked leg and the whole chair with the same complaint.",
  },
  {
    name: "Out of stock",
    input: {
      ...desk,
      product: "NOL-03",
      order: "ORD-86540",
      complaint: "The seat cushion is missing from the sofa.",
      text: "Order ID: ORD-86540\nSKU: NOL-03\nDate: 2026-12-18",
    },
    expected: "refer",
    part: "NOL-SC-01",
    why: "The original cushion is unavailable. Compare a compatible cushion with sourcing the original. Change simulated stock to test the fallback options.",
  },
  {
    name: "Missing shelf pins",
    input: {
      ...desk,
      product: "ELM-04",
      order: "ORD-90511",
      complaint: "I didn't receive the shelf pins for the bookshelf.",
      text: "Order ID: ORD-90511\nSKU: ELM-04\nDate: 2026-12-20",
    },
    expected: "replace",
    part: "ELM-HW-02",
    why: "A pin kit is available. Clear the invoice text and rerun to see what proof is required.",
  },
];

export function matches(scenario: Scenario, result: TestResult) {
  return (
    scenario.expected === result.finding.outcome &&
    scenario.part === result.finding.part &&
    (!scenario.input.samplePdf || result.invoice.items?.length === 2)
  );
}

export async function runTest(input: TestInput) {
  const form = new FormData();
  form.set("product", input.product);
  form.set("order", input.order);
  form.set("complaint", input.complaint);
  form.set("reported", input.reported);
  if (input.stockMode) form.set("stock_mode", input.stockMode);
  if (input.photo) {
    form.set("photo", input.photo);
    for (const extra of input.morePhotos ?? []) form.append("photo", extra);
  } else if (input.samplePhoto) {
    form.set("photo", await loadSample(input.samplePhoto), "sample.webp");
  }
  if (input.invoice) {
    form.set("invoice", input.invoice);
  } else if (input.samplePdf) {
    form.set("invoice", await loadSample("/samples/chairs.pdf"), "chairs.pdf");
  } else if (input.text.trim()) {
    form.set(
      "invoice",
      new Blob([input.text], { type: "text/plain" }),
      "invoice.txt",
    );
  }
  return api<TestResult>("lab/run", { method: "POST", body: form });
}
