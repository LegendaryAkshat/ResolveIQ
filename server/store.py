"""SQLite repository for a single support workspace."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .catalog import CATALOG, service_stock
from .investigation import investigate
from .invoice import read_invoice
from .models import Action, Claim, Invoice, Photo
from .vision import inspect_photo

ROOT = Path(__file__).resolve().parents[1]
STATUS = {"replace": "In review", "request": "Needs info", "refer": "Escalated"}
CHECKS_VERSION = 5  # Reconcile product and order references before approving older cases.


class Conflict(Exception):
    pass


def now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


@contextmanager
def connection(path: Path) -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def inventory(db: sqlite3.Connection) -> dict[str, int]:
    return dict(db.execute("SELECT sku, units FROM inventory"))


def cases(db: sqlite3.Connection) -> list[dict]:
    return [
        dict(id=row["id"], **json.loads(row["record"]))
        for row in db.execute("SELECT id, record FROM cases ORDER BY id DESC")
    ]


def get_case(db: sqlite3.Connection, case_id: int) -> dict:
    row = db.execute("SELECT record FROM cases WHERE id=?", (case_id,)).fetchone()
    if not row:
        raise KeyError(case_id)
    return json.loads(row["record"])


def save_case(db: sqlite3.Connection, case_id: int, record: dict) -> dict:
    # A reminder about old evidence or a superseded plan should never prompt
    # another message. Preserve the conversation itself in the event history.
    if "contact" in record:
        previous = get_case(db, case_id)
        if (
            previous["status"] != record["status"]
            or record["events"][-1]["title"] == "Evidence reviewed"
        ):
            record["contact"].pop("due", None)
    db.execute("UPDATE cases SET record=? WHERE id=?", (json.dumps(record), case_id))
    return dict(id=case_id, **record)


def event(title: str, detail: str, at: datetime) -> dict:
    return {"title": title, "detail": detail, "at": at.isoformat()}


def create_case(
    db: sqlite3.Connection,
    claim: Claim,
    invoice: tuple[bytes, str] | None,
    image: bytes | None,
    *,
    sample_time: datetime | None = None,
    example: bool = False,
) -> dict:
    created = sample_time or now()
    bill, document, kind = read_invoice(*invoice) if invoice else (Invoice(), None, None)
    photo = inspect_photo(image, claim.product)
    if sample_time and image and photo.result == "unavailable":
        photo = Photo(
            result="damage", detail="Sample annotation · split in the wood below the seat."
        )
    finding = investigate(claim, bill, photo, created.date(), inventory(db))
    status = STATUS[finding.outcome]
    record = {
        **claim.model_dump(),
        "created": created.isoformat(),
        "version": 1,
        "checks_version": CHECKS_VERSION,
        "status": status,
        "sample": bool(sample_time) or example,
        "invoice": bill.model_dump(mode="json"),
        "document": kind,
        "photo": photo.model_dump(),
        "finding": finding.model_dump(),
        "reply": finding.reply,
        "events": [
            event("Case opened", f"Order {claim.order} · {claim.product}", created),
            event("Investigation completed", f"{len(finding.checks)} checks · {status}", created),
        ],
    }
    cursor = db.execute(
        "INSERT INTO cases(record, photo, invoice) VALUES(?,?,?)",
        (json.dumps(record), image, document),
    )
    return dict(id=cursor.lastrowid, **record)


def stored_invoice(db: sqlite3.Connection, case_id: int, record: dict) -> Invoice:
    """Recover fields the previous parser could have discarded."""
    if record.get("checks_version") == CHECKS_VERSION or not record["document"]:
        return Invoice(**record["invoice"])
    raw = db.execute("SELECT invoice FROM cases WHERE id=?", (case_id,)).fetchone()["invoice"]
    if not raw:
        raise Conflict("The original invoice is missing. Escalate for verification.")
    try:
        return read_invoice(raw, f"invoice.{record['document']}")[0]
    except ValueError as exc:
        raise Conflict("Cannot verify the original invoice. Escalate for review.") from exc


def add_evidence(
    db: sqlite3.Connection,
    case_id: int,
    version: int,
    invoice: tuple[bytes, str] | None,
    image: bytes | None,
) -> dict:
    """Keep the original reporting date, even if proof arrives after the deadline."""
    if not invoice and not image:
        raise ValueError("Attach a photo or invoice first.")
    record = get_case(db, case_id)
    if record["version"] != version or record["status"] not in {"Needs info", "Waiting"}:
        raise Conflict("This case is no longer waiting for this evidence. Refresh to continue.")
    if record.get("photo_requested") and (invoice or not image):
        raise ValueError("Attach only the new photo. The verified invoice stays on file.")
    claim = Claim(**{key: record[key] for key in Claim.model_fields})
    if invoice:
        bill, document, kind = read_invoice(*invoice)
    else:
        bill, document, kind = stored_invoice(db, case_id, record), None, record["document"]
    photo = inspect_photo(image, claim.product) if image else Photo(**record["photo"])
    reported = datetime.fromisoformat(record["created"]).date()
    finding = investigate(claim, bill, photo, reported, inventory(db))

    # OCR and generation can be slow. Take the write lock only after they finish.
    db.execute("BEGIN IMMEDIATE")
    if get_case(db, case_id)["version"] != version:
        raise Conflict("Another reviewer updated this case. Refresh to continue.")
    if record.get("photo_requested"):
        duplicate = db.execute(
            """SELECT 1 FROM cases WHERE id=? AND photo=?
               UNION ALL SELECT 1 FROM previous_photos WHERE case_id=? AND photo=? LIMIT 1""",
            (case_id, image, case_id, image),
        ).fetchone()
        if duplicate:
            raise ValueError("This photo is already on file. Choose a different view.")
    reviewed_at = now()
    if image and record["photo"]["result"] != "missing":
        # Archive the file and the decision it informed in the same transaction
        # as the replacement. The version also identifies the archived photo.
        db.execute(
            """INSERT INTO previous_photos(case_id, version, photo)
               SELECT id, ?, photo FROM cases WHERE id=?""",
            (version, case_id),
        )
        record.setdefault("previous_photos", []).append(
            {
                "version": version,
                "replaced_at": reviewed_at.isoformat(),
                "photo": record["photo"],
                "outcome": record["finding"]["outcome"],
            }
        )
    db.execute(
        "UPDATE cases SET invoice=COALESCE(?, invoice), photo=COALESCE(?, photo) WHERE id=?",
        (document, image, case_id),
    )
    status = STATUS[finding.outcome]
    previous = record["finding"]
    detail = f"{record['status']} → {status}. Previous request: {' '.join(previous['reasons'])}"
    if record.pop("photo_requested", False):
        detail = f"New photo checked against {claim.product}. {record['status']} → {status}. "
        detail += "The original report date and invoice were retained."
    record["events"].append(event("Evidence reviewed", detail, reviewed_at))
    record.update(
        version=version + 1,
        checks_version=CHECKS_VERSION,
        status=status,
        document=kind,
        invoice=bill.model_dump(mode="json"),
        photo=photo.model_dump(),
        finding=finding.model_dump(),
        reply=finding.reply,
    )
    return save_case(db, case_id, record)


def check_order(db: sqlite3.Connection, case_id: int, record: dict, sku: str) -> None:
    """Under the write lock, guard the original part across sourcing and reservations."""
    if record.get("contact", {}).get("pending"):
        raise Conflict("Review the new customer message before reserving or sourcing stock.")
    product = CATALOG[record["product"]]
    original = record["finding"]["part"]
    existing = {
        row["sku"]
        for row in db.execute("SELECT sku FROM reservations WHERE order_id=?", (record["order"],))
    }
    if original in existing or product.sku in existing:
        raise Conflict("This order already has a reservation for that part.")
    if sku == product.sku and any(p.sku in existing for p in product.parts):
        raise Conflict("This order already has a part reserved for this product.")
    other = db.execute(
        """SELECT 1 FROM cases WHERE id <> ? AND json_extract(record, '$.status') = 'Sourcing'
           AND json_extract(record, '$.order') = ? AND json_extract(record, '$.product') = ?
           AND (? OR json_extract(record, '$.finding.part') = ?) LIMIT 1""",
        (case_id, record["order"], product.sku, sku == product.sku, original),
    ).fetchone()
    if other:
        raise Conflict("This order already has an open sourcing request for that part.")


def reserve(db: sqlite3.Connection, case_id: int, record: dict, sku: str) -> None:
    """Charge the actual SKU while protecting the original order and part."""
    check_order(db, case_id, record, sku)
    key = sku if sku == record["product"] else record["finding"]["part"]
    db.execute("INSERT INTO reservations VALUES(?, ?, ?)", (record["order"], key, case_id))
    updated = db.execute("UPDATE inventory SET units=units-1 WHERE sku=? AND units>0", (sku,))
    if updated.rowcount != 1:
        raise Conflict("Stock has changed. Refresh the case to check alternatives.")


def review(
    db: sqlite3.Connection, case_id: int, action: Action, *, at: datetime | None = None
) -> dict:
    # Recheck pending decisions from older releases before taking the write
    # lock. The version check below still protects against concurrent edits.
    if action.action == "approve":
        pending = get_case(db, case_id)
        if (
            pending["version"] == action.version
            and pending["status"] == "In review"
            and pending.get("checks_version") != CHECKS_VERSION
        ):
            current = investigate(
                Claim(**{key: pending[key] for key in Claim.model_fields}),
                stored_invoice(db, case_id, pending),
                Photo(**pending["photo"]),
                datetime.fromisoformat(pending["created"]).date(),
                inventory(db),
                local_only=True,
            )
            if current.outcome != "replace" or current.part != pending["finding"]["part"]:
                raise Conflict("The saved recommendation no longer passes. Escalate for review.")

    # Serialize the version check, stock decrement and decision in one transaction.
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    record = get_case(db, case_id)
    if action.version != record["version"]:
        raise Conflict("This case has changed. Refresh before continuing.")
    status, finding = record["status"], record["finding"]
    if action.action in {"close", "request", "request_photo"} and record.get("contact", {}).get(
        "pending"
    ):
        raise Conflict("Review the new customer message before continuing.")
    next_status = status
    detail = action.note
    if action.action == "save_reply" and action.note:
        title = "Reply edited"
        record["reply"] = action.note
    elif action.action == "approve" and status == "In review" and finding["outcome"] == "replace":
        sku = finding["part"]
        reserve(db, case_id, record, sku)
        next_status, title, detail = "Approved", "Replacement approved", f"Reserved 1 × {sku}"
        record["reply"] = (
            f"Hi {record['customer'].split()[0]}, your replacement for order {record['order']} "
            "has been approved and reserved. Please confirm your delivery address."
        )
        if finding["issue"] == "Damage":
            record["reply"] += " Please avoid using the item until the issue is resolved."
    elif action.action == "request" and status == "Needs info":
        next_status, title = "Waiting", "Evidence request prepared"
        detail = record["reply"]
    elif (
        action.action == "request_photo"
        and status == "Escalated"
        and finding.get("photo_request")
        and not record.get("photo_requested")
    ):
        next_status, title = "Waiting", "Photo request prepared"
        record["photo_requested"] = True
        detail = record["reply"] = finding["photo_request"]
    elif (
        action.action == "escalate"
        and status in {"In review", "Needs info", "Waiting"}
        and action.note
    ):
        next_status, title = "Escalated", "Escalated for specialist review"
        record["reply"] = (
            f"Hi {record['customer'].split()[0]}, our team needs to review your "
            f"case for order {record['order']}. We’ll follow up with the next steps."
        )
    elif action.action == "close" and status in {"Waiting", "Escalated"} and action.note:
        next_status, title = "Closed", "Closed after review"
        record["reply"] = (
            f"Hi {record['customer'].split()[0]}, our review of order {record['order']} is complete. "
            "Please quote your order number if you need more help."
        )
    else:
        raise Conflict("This action is unavailable or needs a note.")
    record["status"] = next_status
    record["version"] += 1
    record["events"].append(event(title, detail, at or now()))
    return save_case(db, case_id, record)


def initialize(path: Path, seed: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS inventory (sku TEXT PRIMARY KEY, units INTEGER NOT NULL CHECK(units>=0));
            CREATE TABLE IF NOT EXISTS cases (id INTEGER PRIMARY KEY, record TEXT NOT NULL, photo BLOB, invoice BLOB);
            CREATE TABLE IF NOT EXISTS previous_photos (
                case_id INTEGER NOT NULL REFERENCES cases(id),
                version INTEGER NOT NULL,
                photo BLOB NOT NULL,
                PRIMARY KEY(case_id, version)
            );
            CREATE TABLE IF NOT EXISTS reservations (
                order_id TEXT, sku TEXT, case_id INTEGER UNIQUE, PRIMARY KEY(order_id, sku)
            );
            CREATE TABLE IF NOT EXISTS stock_receipts (
                reference TEXT NOT NULL, sku TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                received_at TEXT NOT NULL, case_id INTEGER NOT NULL,
                PRIMARY KEY (reference, sku)
            );
        """)
        db.execute("BEGIN IMMEDIATE")
        empty = not db.execute("SELECT 1 FROM inventory").fetchone()
        db.executemany("INSERT OR IGNORE INTO inventory VALUES (?,?)", service_stock().items())
        if empty and seed:
            seed_examples(db)


def seed_examples(db: sqlite3.Connection) -> None:
    from .invoice import clean_image

    # The example inbox goes through the same investigation and approval path.
    examples = [
        ("Aditi Mehta", "SOL-07", "One table leg is missing from the box.", 3, 1420, True),
        ("Kabir Joshi", "RIV-06", "The left armrest has a crack along its edge.", 18, 680, False),
        ("Isha Verma", "VED-05", "The door hinge was missing from the packet.", 6, 224, True),
        ("Arjun Kapoor", "ELM-04", "There is a chipped shelf panel in the box.", 52, 108, False),
        (
            "Ananya Rao",
            "NOL-03",
            "The seat cushion on my sofa has torn along the seam.",
            24,
            54,
            False,
        ),
        (
            "Rohan Desai",
            "LYN-02",
            "I opened my desk today and the hardware kit is missing. Can you send the screws?",
            4,
            21,
            False,
        ),
        (
            "Priya Sharma",
            "AAR-01",
            "Hi, my dining chair arrived today and I noticed a deep crack in the front left leg just below the seat. Can I get a replacement leg instead of sending the whole chair back?",
            8,
            6,
            False,
        ),
    ]
    for i, (name, sku, text, days, minutes, approved) in enumerate(examples):
        opened = now() - timedelta(minutes=minutes)
        order = f"ORD-{48285 + i}"
        claim = Claim(customer=name, product=sku, order=order, complaint=text)
        purchased = opened.date() - timedelta(days=days)
        receipt = (
            f"Sample invoice\nOrder ID: {order}\nSKU: {sku}\nDate: {purchased}\n{CATALOG[sku].name}"
        )
        image = (
            clean_image((ROOT / "web/public/products/split.webp").read_bytes())
            if sku == "AAR-01"
            else None
        )
        record = create_case(
            db, claim, (receipt.encode(), "invoice.txt"), image, sample_time=opened
        )
        if approved:
            review(
                db,
                record["id"],
                Action(action="approve", version=1),
                at=opened + timedelta(minutes=5),
            )
