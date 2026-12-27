"""Build a fresh copy of the operations demo with fictional conversations."""

import argparse
import os
from datetime import timedelta
from pathlib import Path

from server import communication, store
from server.models import ContactMessage

from .seed_operations import seed


def seed_contacts(path: Path) -> None:
    seed(path)
    now = store.now()
    with store.connection(path) as db:
        orders = {case["order"]: case for case in store.cases(db)}
    conversations = [
        (
            "DEMO-2017",
            "outgoing",
            "Email",
            20,
            12,
            "Hi Kiran, we’re checking the revised date for your original seat cushion. I’ll keep you updated.",
        ),
        (
            "DEMO-2015",
            "outgoing",
            "Chat",
            4,
            12,
            "Hi Arya, we’re waiting for confirmation that the original cushion has arrived at our warehouse.",
        ),
        (
            "DEMO-2012",
            "outgoing",
            "Email",
            26,
            24,
            "Hi Ravi, could you share a clear photo of the left armrest and the area around the scratch?",
        ),
        (
            "DEMO-2012",
            "incoming",
            "Email",
            1,
            None,
            "Can I send a photo of the whole chair as well as the close-up?",
        ),
        (
            "DEMO-2016",
            "incoming",
            "Chat",
            2,
            None,
            "Please check that the replacement matches my sofa fabric before approving it.",
        ),
    ]
    for order, action, channel, ago, hours, text in conversations:
        case = orders[order]
        message = ContactMessage(
            action=action, version=case["version"], channel=channel, text=text, hours=hours
        )
        with store.connection(path) as db:
            orders[order] = communication.record(
                db, case["id"], message, at=now - timedelta(hours=ago)
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="New SQLite file for fictional contact history")
    args = parser.parse_args()
    os.environ.pop("RESOLVEIQ_DRAFT_MODEL", None)
    try:
        seed_contacts(args.database)
    except FileExistsError:
        parser.error("Choose a new file. Existing workspaces are preserved.")
