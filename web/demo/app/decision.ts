export type PhotoResult = {
  label: string;
  prompt: string;
  similarity: number;
  strength: number;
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
  substitutes: (Pick<Part, "name" | "sku" | "cost" | "initial_stock"> & {
    original: string;
    fit: string;
  })[];
};

function invoiceDate(value: string) {
  const match = value.match(/^(\d{1,4})[-/](\d{1,2})[-/](\d{1,4})$/);
  if (!match) return;
  const [, a, b, c] = match;
  let year = Number(a),
    month = Number(b),
    day = Number(c);
  if (a.length !== 4) {
    if (c.length !== 4 || (year !== month && Math.max(year, month) <= 12))
      return;
    day = Math.max(year, month);
    month = Math.min(year, month);
    year = Number(c);
  }
  const stamp = new Date(Date.UTC(year, month - 1, day));
  if (
    stamp.getUTCFullYear() !== year ||
    stamp.getUTCMonth() !== month - 1 ||
    stamp.getUTCDate() !== day
  )
    return;
  return stamp.toISOString().slice(0, 10);
}

export function parseInvoice(text: string) {
  const lines = text
    .toUpperCase()
    .replaceAll("\r", "")
    .split("\n")
    .map((l) => l.trim());
  let conflict = false;
  function field(label: RegExp, valid: RegExp) {
    const values = new Set<string>();
    for (const line of lines) {
      if (label.test(line)) values.add(line.replace(label, "").trim());
    }
    if (values.size > 1) conflict = true;
    const [value] = values;
    return values.size === 1 && valid.test(value) ? value : undefined;
  }
  const order = field(
    /^ORDER(?!\s*DATE\b)(?:\s*(?:ID|NO\.?|NUMBER))?(?=[\s:#])[\s:#]*/i,
    /^[A-Z0-9][A-Z0-9-]{2,31}$/,
  );
  const sku = field(
    /^(?:PRODUCT\s*)?SKU(?=[\s:#])[\s:#]*/i,
    /^[A-Z0-9][A-Z0-9-]{1,31}$/,
  );
  const date = field(
    /^(?:(?:INVOICE|PURCHASE|ORDER)\s*)?DATE(?=[\s:#])[\s:#]*/i,
    /^.+$/,
  );
  return { order, sku, purchased: invoiceDate(date ?? ""), conflict };
}

export type Evidence = {
  invoice?: ReturnType<typeof parseInvoice> & { method: string };
  photo?: PhotoResult;
};
export type Claim = {
  product: Product;
  part: Part;
  order: string;
  missing: boolean;
  reported: string;
  notes: string;
};

export function decide(claim: Claim, evidence: Evidence, catalog: Catalog) {
  const { invoice, photo } = evidence;
  const { product, part, missing, reported, notes } = claim;
  const order = claim.order.trim().toUpperCase();
  const days = invoice?.purchased
    ? (Date.parse(reported) - Date.parse(invoice.purchased)) / 86400000
    : undefined;
  const policy = missing ? "§2.2" : "§2.1";
  const review = (reason: string) => ({
    title: "Specialist review",
    reason,
    refs: ["§1.1", policy, "§3.1"],
  });
  const ask = (reason: string) => ({
    title: "Request evidence",
    reason,
    refs: ["§1.1", policy],
  });
  if (
    /\b(injur\w*|hurt|unsafe|bleed\w*|accident\w*|misuse|fell|fall|fire|burn\w*|sharp|collapsed?|hospital|pain|wound\w*)\b/i.test(
      notes,
    )
  )
    return review(
      "A possible safety concern or accident needs a human assessment.",
    );
  if (invoice?.conflict)
    return review("The invoice contains conflicting or multiple values.");
  const description =
    " " + notes.toLowerCase().replace(/[^a-z0-9]+/g, " ") + " ";
  if (
    product.parts.some(
      (p) =>
        p.sku !== part.sku &&
        p.aliases.some((alias) => description.includes(" " + alias + " ")),
    )
  )
    return review(
      "The description mentions another component. Check which parts are affected.",
    );
  if (
    (missing &&
      /\b(crack\w*|broke\w*|scratch\w*|dent\w*|snapped)\b/i.test(notes)) ||
    (!missing && /\b(missing|absent|not included)\b/i.test(notes))
  )
    return review(
      "The selected issue and complaint differ. Confirm whether the component is missing or damaged.",
    );
  if (invoice?.sku && invoice.sku !== product.sku)
    return review("The invoice SKU differs from the selected catalog product.");
  if (order && invoice?.order && invoice.order !== order)
    return review("The order numbers disagree.");
  if (photo?.mismatch)
    return review(
      "The image may show another product. Check a wider view before proceeding.",
    );
  if (!invoice?.sku || !invoice.order || days === undefined || !order)
    return ask(
      "Match the claim order with an invoice showing Order ID, SKU and an unambiguous purchase date.",
    );
  if (!Number.isFinite(days) || days < 0 || days > (missing ? 14 : 365))
    return review(
      "The purchase date is in the future or outside the sample coverage window.",
    );
  if (!missing && !photo)
    return ask("Request a clear photo of the affected component.");
  if (
    missing &&
    photo &&
    (!/kit/i.test(part.name) ||
      !["hardware", "empty"].includes(photo.label) ||
      photo.strength < 0.5)
  )
    return review(
      "The photo cannot confirm the missing component. Check the contents against the assembly guide.",
    );
  if (!missing && /kit/i.test(part.name))
    return review("A reviewer needs to verify the individual hardware pieces.");
  if (!missing && !photo?.damage)
    return review(
      "The image and catalog checks do not establish clear, consistent damage.",
    );
  if (
    !missing &&
    photo &&
    /\b(scratch\w*|dent\w*|crack\w*|broken|snapped)\b/i.test(notes)
  ) {
    const types = [/scratch/i, /dent/i, /crack|broken|snapped/i];
    if (
      types.some(
        (r, i) =>
          r.test(notes) && photo.label !== ["scratch", "dent", "break"][i],
      )
    )
      return review("The complaint and the image point to different defects.");
  }
  const refs = ["§1.1", policy, "§4.1"];
  if (part.initial_stock > 0)
    return {
      title: "Recommend a part replacement",
      reason:
        part.name +
        " · " +
        part.sku +
        " is available. Verify the component and cause before approval.",
      refs,
      cost: part.cost,
    };
  const alternative = catalog.substitutes
    .filter((s) => s.original === part.sku && s.initial_stock > 0)
    .sort((a, b) => a.cost - b.cost)[0];
  if (alternative)
    return {
      title: "Request manager approval",
      reason:
        alternative.name + " · " + alternative.sku + ". " + alternative.fit,
      refs: [...refs, "§4.2"],
      cost: alternative.cost,
    };
  return {
    title: "Source the original part",
    reason: "No approved compatible part is available.",
    refs: [...refs, "§4.3"],
  };
}
