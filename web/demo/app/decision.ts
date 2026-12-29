type Vote = { label: string; margin: number };
export type Measurement = {
  scores: Record<string, number>;
  similarities: Record<string, number>;
  combined: Vote;
  scene: Vote;
  detail: Vote;
  lower?: Vote;
  hardwareGap: number;
  slots: [number, number, number][];
};
export type PhotoResult = {
  label: string;
  prompt: string;
  similarity: number | null;
  margin: number;
  damage: boolean;
  mismatch: boolean;
};
export type Part = {
  sku: string;
  name: string;
  step: string;
  cost: number;
  initial_stock: number;
  aliases: string[];
};
export type Product = {
  sku: string;
  name: string;
  image: string;
  replacement_cost: number;
  parts: Part[];
};
export type Catalog = {
  products: Product[];
  policies: { ref: string; title: string; text: string }[];
  merchants: { sku: string; name: string }[];
};
export type Check = {
  title: string;
  passed: boolean;
  detail: string;
  evidence: string;
  summary: string;
};
export type Decision = {
  photos: PhotoResult[];
  invoice: {
    order?: string;
    product?: string;
    purchased?: string;
    method: string;
    item_note?: string;
    items?: { model_number: string; description: string }[];
  };
  finding: {
    issue: string;
    part: string | null;
    title: string;
    reasons: string[];
    checks: Check[];
    outcome: "request" | "replace" | "refer";
    options?: {
      kind: "substitute" | "source" | "exchange";
      sku: string;
      name: string;
      cost: number;
      reason: string;
      policy: string;
    }[];
    photo_request?: string;
    reply: string;
  };
  steps: { stage: string; confidence: string; basis: string; refs: string[] }[];
  hours: number;
  priority: string;
  next: string;
  units: number;
};

type Claim = {
  order: string;
  sku: string;
  notes: string;
  reported: string;
  stock: string;
};
export type Run = Decision & {
  product: Product;
  seconds: number;
};

export const signals: Record<string, string> = {
  break: "Crack or broken component",
  scratch: "Scratch or scuff",
  dent: "Dent or indentation",
  intact: "No clear damage",
  uncertain: "Inconclusive",
  unrelated: "Possibly unrelated",
  hardware: "Hardware visible",
  empty: "Possible empty packet",
  missing_hardware: "Possible missing hardware",
};

// A form runs one investigation at a time. Keep Python ready for revisions to
// that claim, and release it on Clear, navigation, cancellation or failure.
export class DecisionEngine {
  private worker?: Worker;

  close() {
    this.worker?.terminate();
    this.worker = undefined;
  }

  async decide(
    claim: Claim,
    measurements: Measurement[],
    document: unknown,
    signal: AbortSignal,
  ) {
    signal.throwIfAborted();
    this.worker ??= new Worker("./runtime/policy-worker.mjs", {
      type: "module",
    });
    const worker = this.worker;
    const result = Promise.withResolvers<Decision>();
    const abort = () => result.reject(signal.reason);
    try {
      signal.addEventListener("abort", abort, { once: true });
      worker.onerror = () =>
        result.reject(
          new Error(
            "Couldn’t load the local rules. Check your connection and retry.",
          ),
        );
      worker.onmessage = ({ data }) => {
        const error = data.error || data.result?.error;
        if (error) result.reject(new Error(error));
        else result.resolve(data.result);
      };
      worker.postMessage({ ...claim, document, measurements });
      return await result.promise;
    } catch (error) {
      this.close();
      throw error;
    } finally {
      signal.removeEventListener("abort", abort);
      worker.onmessage = worker.onerror = null;
    }
  }
}
