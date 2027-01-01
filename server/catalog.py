"""Fictional retailer terms. Catalog item estimates are in whole INR."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    sku: str
    name: str
    aliases: tuple[str, ...]
    cost: int
    initial_stock: int
    step: str


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    image: str
    replacement_cost: int
    parts: tuple[Part, ...]


PRODUCTS = (
    Product(
        "AAR-01",
        "Aarhus Dining Chair",
        "chair",
        6490,
        (
            Part(
                "AAR-FL-01",
                "Front leg",
                (
                    "front leg",
                    "front legs",
                    "front left leg",
                    "front right leg",
                    "front chair leg",
                    "wooden support at the front",
                    "one of the wooden supports at the front",
                ),
                650,
                12,
                "Step 3 · The two front legs are the wooden supports below the seat. Both use the same threaded fitting. Rear legs belong to the back frame.",
            ),
            Part(
                "AAR-HW-02",
                "Hardware kit",
                (
                    "screw",
                    "screws",
                    "bolt",
                    "bolts",
                    "washer",
                    "washers",
                    "packet of fixings",
                    "bag of fixings",
                    "chair hardware",
                    "fittings pack",
                    "fastener pack",
                    "fixing kit",
                    "hardware kit",
                    "hardware pack",
                    "hardware packet",
                    "hardware bag",
                ),
                180,
                24,
                "Step 1 · Check the packet for four M6 bolts and four washers.",
            ),
        ),
    ),
    Product(
        "LYN-02",
        "Lynx Writing Desk",
        "desk",
        12490,
        (
            Part(
                "LYN-HW-01",
                "Hardware kit",
                (
                    "hardware pack",
                    "screw",
                    "screws",
                    "bolt",
                    "bolts",
                    "hardware kit",
                    "hardware packet",
                    "hardware bag",
                    "assembly kit",
                    "desk fixings",
                    "fittings bag",
                    "fittings kit",
                    "fixing kit",
                    "fittings pack",
                    "fastener",
                    "fasteners",
                ),
                240,
                8,
                "Step 1 · Check the hardware packet for the screws, bolts and fittings used in assembly.",
            ),
            Part(
                "LYN-DR-02",
                "Drawer",
                (
                    "drawer",
                    "sliding storage compartment under the desktop",
                    "sliding storage compartment under the desk top",
                ),
                1790,
                3,
                "Step 6 · The drawer is a sliding storage compartment under the desk top. Pull the box out as one unit.",
            ),
        ),
    ),
    Product(
        "NOL-03",
        "Nola Two-Seater Sofa",
        "sofa",
        28990,
        (
            Part(
                "NOL-SC-01",
                "Seat cushion",
                ("seat cushion", "seat cushions", "cushion", "cushions", "seat pad"),
                2400,
                0,
                "Step 5 · The two lift-out seat cushions are interchangeable.",
            ),
            Part(
                "NOL-FT-02",
                "Sofa foot",
                ("foot", "feet", "leg", "sofa foot", "sofa feet"),
                440,
                4,
                "Step 2 · Use the pre-drilled base fitting.",
            ),
        ),
    ),
    Product(
        "ELM-04",
        "Elma Bookshelf",
        "shelf",
        8790,
        (
            Part(
                "ELM-PN-01",
                "Shelf panel",
                (
                    "shelf panel",
                    "shelf board",
                    "middle shelf",
                    "adjustable board",
                    "adjustable middle board",
                ),
                1180,
                6,
                "Step 4 · Only the adjustable middle shelf can be replaced separately.",
            ),
            Part(
                "ELM-HW-02",
                "Shelf pin kit",
                (
                    "pins",
                    "pegs",
                    "shelf pin",
                    "shelf peg",
                    "shelf pin kit",
                    "shelf peg kit",
                    "pin kit",
                    "peg kit",
                    "pegs for the shelves",
                    "shelf support kit",
                    "support pins",
                ),
                130,
                18,
                "Step 3 · Use four pins per shelf.",
            ),
        ),
    ),
    Product(
        "VED-05",
        "Veda Sideboard",
        "cabinet",
        16990,
        (
            Part(
                "VED-HG-01",
                "Door hinge",
                ("door hinge", "hinge", "door hinges", "hinges"),
                390,
                7,
                "Step 7 · The hinges fit either door.",
            ),
        ),
    ),
    Product(
        "RIV-06",
        "Riva Lounge Chair",
        "lounge",
        18990,
        (
            Part(
                "RIV-AR-01",
                "Left armrest",
                ("left armrest", "left arm rest"),
                1850,
                2,
                "Step 4 · Confirm the left side from the seated position.",
            ),
        ),
    ),
    Product(
        "SOL-07",
        "Sol Dining Table",
        "table",
        14790,
        (
            Part(
                "SOL-LG-01",
                "Table leg",
                ("table leg", "table legs", "leg", "legs"),
                990,
                5,
                "Step 2 · All four legs are interchangeable.",
            ),
        ),
    ),
)
CATALOG = {product.sku: product for product in PRODUCTS}


@dataclass(frozen=True)
class Substitute:
    original: str
    sku: str
    name: str
    cost: int
    initial_stock: int
    fit: str


# Merchant-approved service parts. Similar names or photos cannot establish fit.
SUBSTITUTES = (
    Substitute(
        "NOL-SC-01",
        "NOL-SC-02",
        "Revised seat cushion",
        2650,
        3,
        "Same seat dimensions, fabric and shade. Fits either seat on the Nola sofa.",
    ),
    Substitute(
        "LYN-HW-01",
        "LYN-HW-04",
        "Hardware kit with spare washers",
        320,
        2,
        "Includes the matched Lynx assembly kit and two extra washers.",
    ),
    Substitute(
        "LYN-HW-01",
        "LYN-HW-03",
        "Service hardware kit",
        295,
        4,
        "Same fastener sizes and quantities as the Lynx assembly kit.",
    ),
    Substitute(
        "AAR-FL-01",
        "AAR-FL-03",
        "Service front leg",
        760,
        2,
        "Same height, finish and threaded fitting. Front positions only.",
    ),
    Substitute(
        "ELM-PN-01",
        "ELM-PN-03",
        "Revised shelf panel",
        1290,
        2,
        "Fits the adjustable Elma shelf pins. Excludes fixed shelves.",
    ),
)


def service_stock() -> dict[str, int]:
    """Opening balances for the fictional warehouse, including whole units."""
    return {
        **{p.sku: 1 for p in PRODUCTS},
        **{part.sku: part.initial_stock for p in PRODUCTS for part in p.parts},
        **{alt.sku: alt.initial_stock for alt in SUBSTITUTES},
    }


def lab_stock(product: str, mode: str) -> dict[str, int]:
    """Apply the selected test scenario to an isolated stock snapshot."""
    stock = service_stock()
    if mode != "catalog" and product in CATALOG:
        for part in CATALOG[product].parts:
            stock[part.sku] = int(mode == "restocked")
        if mode in {"unit", "empty"}:
            for alt in SUBSTITUTES:
                stock[alt.sku] = 0
        if mode == "empty":
            stock[product] = 0
    return stock


@dataclass(frozen=True)
class Clause:
    ref: str
    title: str
    text: str
    days: int | None = None


PROOF = Clause(
    "§1.1",
    "Proof of purchase",
    "Match the order ID, product SKU and purchase date on one invoice before reserving a part.",
)
DAMAGE = Clause(
    "§2.1",
    "Component damage",
    "For damage reported within 365 days of purchase, check a clear damage photo and replace the affected component at no charge. Accidental damage and misuse require review.",
    365,
)
MISSING = Clause(
    "§2.2",
    "Missing components",
    "Supply a missing component at no charge within 14 days of purchase. The assembly guide must identify the part. A photo is optional.",
    14,
)
REVIEW = Clause(
    "§3.1",
    "Specialist review",
    "Refer unclear, conflicting, unsafe, multi-part or out-of-window claims to a specialist. Never infer a rejection.",
)
STOCK = Clause(
    "§4.1",
    "Replacement stock",
    "Reserve one compatible part on approval. If unavailable, refer for sourcing before considering a full return.",
)
COMPATIBLE = Clause(
    "§4.2",
    "Compatible replacements",
    "When the original is unavailable, prefer the lowest cost in-stock service part certified for that exact component. A manager must approve the substitution.",
)
SOURCING = Clause(
    "§4.3",
    "Source the original",
    "A reviewer may open a sourcing request for the original part. Reserve nothing and promise no delivery date until stock is confirmed.",
)
EXCHANGE = Clause(
    "§4.4",
    "Whole product exception",
    "Only consider a whole unit if no compatible part is available. Document why the customer cannot wait for sourcing. A manager must approve the exchange.",
)
POLICIES = (PROOF, DAMAGE, MISSING, REVIEW, STOCK, COMPATIBLE, SOURCING, EXCHANGE)
