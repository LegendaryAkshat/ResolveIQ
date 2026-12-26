"""Build a separate, fictional operations demo without touching a saved workspace."""

import argparse
import os
from datetime import timedelta
from pathlib import Path

from server import resolutions, sourcing, store
from server.models import Action, Claim, PlanAction, SupplierUpdate
from server.operations import IST

# Customer, product, complaint, hours since opening, next event.
EXAMPLES = [
    ("Aarav Sen", "LYN-02", "The assembly kit is missing.", 147, "approve"),
    ("Mia Paul", "AAR-01", "The front leg is cracked.", 139, "close"),
    ("Rehan Roy", "ELM-04", "A shelf peg is missing.", 133, "approve"),
    ("Ana Pinto", "VED-05", "The door hinge is missing.", 120, "approve"),
    ("Asha Rao", "RIV-06", "My left armrest has a dent.", 112, "close"),
    ("Ira Bose", "AAR-01", "A washer is missing.", 102, "approve"),
    ("Dev Ali", "LYN-02", "The drawer arrived dented.", 99, "close"),
    ("Aman Desai", "SOL-07", "One table leg is missing.", 96, "approve"),
    ("Omar Nath", "ELM-04", "The adjustable middle shelf cracked.", 92, "close"),
    ("Leah Khan", "AAR-01", "The front leg is cracked.", 84, "close"),
    ("Sana Jain", "AAR-01", "A screw is missing.", 71, "approve"),
    ("Riya Kapoor", "LYN-02", "The assembly kit is missing.", 67, "approve"),
    ("Ravi Seth", "RIV-06", "My left armrest has a scratch.", 55, "wait"),
    ("Nora Bhat", "AAR-01", "The front leg has split.", 51, "close"),
    ("Neha Iyer", "ELM-04", "One shelf peg is missing.", 48, "approve"),
    ("Arya Das", "NOL-03", "A seat cushion is missing.", 12, "confirm"),
    ("Amit Rao", "NOL-03", "The seat cushion is missing from the sofa.", 7, "propose"),
    (
        "Kiran Shah",
        "NOL-03",
        "I am missing a seat cushion. Can I get the original fabric?",
        36,
        "delay",
    ),
]


def seed(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=False)
    store.initialize(path, seed=True)
    now = store.now()
    for index, (customer, sku, text, hours, step) in enumerate(EXAMPLES):
        opened = now - timedelta(hours=hours)
        order = f"DEMO-{2000 + index}"
        claim = Claim(customer=customer, product=sku, order=order, complaint=text)
        bill = f"Order: {order}\nSKU: {sku}\nDate: {opened.date() - timedelta(days=2)}"
        with store.connection(path) as db:
            item = store.create_case(
                db, claim, (bill.encode(), "invoice.txt"), None, sample_time=opened
            )
        case_id = item["id"]
        when = opened + timedelta(hours=1 + index % 4)
        if step in {"approve", "wait", "close"}:
            with store.connection(path) as db:
                action = "approve" if step == "approve" else "request"
                store.review(db, case_id, Action(action=action, version=1), at=when)
                if step == "close":
                    store.review(
                        db,
                        case_id,
                        Action(
                            action="close", version=2, note="The customer withdrew the request."
                        ),
                        at=when + timedelta(hours=5 + index),
                    )
            continue
        proposal = step == "propose"
        action = PlanAction(
            action="propose" if proposal else "source",
            version=1,
            sku="NOL-SC-02" if proposal else None,
            note="Customer accepts the revised cushion."
            if proposal
            else "Customer prefers the original fabric.",
        )
        with store.connection(path) as db:
            resolutions.decide(db, case_id, action, at=when)
        if not proposal:
            delayed = step == "delay"
            update = SupplierUpdate(
                action=step,
                version=2,
                eta=now.astimezone(IST).date() + timedelta(days=4 if delayed else 1),
                note="Fabric dispatch delayed. Check the revised date with the supplier."
                if delayed
                else "Supplier confirmed dispatch.",
            )
            with store.connection(path) as db:
                sourcing.update(db, case_id, update, at=when + timedelta(hours=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="New SQLite file for fictional cases")
    args = parser.parse_args()
    os.environ.pop("RESOLVEIQ_DRAFT_MODEL", None)
    try:
        seed(args.database)
    except FileExistsError:
        parser.error("Choose a new file. Existing workspaces are preserved.")
