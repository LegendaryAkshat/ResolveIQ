"""Generate private-to-CI inputs for comparing the browser against the workspace graph."""

import json
from pathlib import Path

from server.investigation import investigate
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


if __name__ == "__main__":
    rows = [comparison(row) for row in examples() + examples(day9=True)]
    Path("web/demo/workspace-cases.json").write_text(json.dumps(rows), encoding="utf-8")
