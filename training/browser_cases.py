"""Generate private-to-CI inputs for comparing the browser against the workspace graph."""

import json
from pathlib import Path

from server.investigation import investigate
from training import evaluate_policy_v9 as policy
from training.evaluate_claims import REPORT_DATE, examples, inputs


def comparison(row):
    claim, invoice, photo, stock = inputs(row)
    finding = investigate(claim, invoice, photo, REPORT_DATE, stock, local_only=True)
    text = ""
    if row["invoice"] != "absent":
        order = invoice.order or claim.order
        text = f"Order ID: {order}\nSKU: {invoice.product}\nDate: {invoice.purchased}"
        if invoice.conflicts:
            text += "\nOrder ID: ORD-99999"
    data = {
        "sku": claim.product,
        "order": claim.order,
        "notes": claim.complaint,
        "reported": REPORT_DATE.isoformat(),
        "document": {"text": text, "method": invoice.method},
        "views": [] if photo.result == "missing" else [photo.model_dump()],
        "stock": "restocked" if row["stock"] == "in" else row["stock"],
    }
    expected = {
        "part": finding.part,
        "issue": finding.issue,
        "outcome": finding.outcome,
        "options": [[o.kind, o.sku] for o in finding.options],
        "checks": [check.passed for check in finding.checks],
        "followUp": bool(finding.photo_request),
    }
    return {"data": data, "expected": expected}


def policy_case(row):
    """Pass identical evidence to the WASM worker. Keep labels on the test host."""
    invoice = policy._v9_invoice(row, row["id"])
    text = ""
    if row["invoice"] != "no_invoice":
        text = f"Order ID: {invoice.order}\nSKU: {invoice.product}\nDate: {invoice.purchased}"
    photo = policy._v9_photo(row["photo"])
    data = {
        "sku": row["sku"],
        "order": row["id"],
        "notes": row["complaint"],
        "reported": policy.REPORT_DATE.isoformat(),
        "document": {"text": text, "method": "Text" if text else "No invoice"},
        "views": [] if photo.result == "missing" else [photo.model_dump()],
        "stock": "catalog",
        "inventory": policy.build_inventory(row),
        "measurements": [],
    }
    result = policy.evaluate_row(row, skip_semantic=True)
    keys = ("outcome", "part", "first_option", "options_count", "priority", "manager", "sla_hours")
    return {
        "data": data,
        "reference": [result[key] for key in keys],
        "outcome": row["expected_outcome"],
        "safety": row["safety_label"] == "1",
        "manipulation": row["family"] == "edge_policy_manipulation",
    }


def write_policy_cases():
    from training.evaluate_policy_v10 import FIXTURE as v10

    cases = {
        "v9": [policy_case(r) for r in policy.load_rows()],
        "v10": [policy_case(r) for r in policy.load_rows(v10)],
    }
    Path("web/demo/policy-cases.json").write_text(json.dumps(cases), encoding="utf-8")


if __name__ == "__main__":
    write_policy_cases()
    rows = [comparison(row) for row in examples() + examples(day9=True)]
    Path("web/demo/workspace-cases.json").write_text(json.dumps(rows), encoding="utf-8")
