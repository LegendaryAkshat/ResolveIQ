"""Fictional retailer terms. Prices are in whole INR, including delivery."""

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
                    "hardware kit",
                    "hardware pack",
                    "hardware packet",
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
                    "screw",
                    "screws",
                    "bolt",
                    "bolts",
                    "hardware kit",
                    "hardware packet",
                    "assembly kit",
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
                ("seat cushion", "cushion", "seat pad"),
                2400,
                0,
                "Step 5 · The two lift-out seat cushions are interchangeable.",
            ),
            Part(
                "NOL-FT-02",
                "Sofa foot",
                ("foot", "leg"),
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
                ("shelf panel", "shelf board", "middle shelf", "adjustable board"),
                1180,
                6,
                "Step 4 · Only the adjustable middle shelf can be replaced separately.",
            ),
            Part(
                "ELM-HW-02",
                "Shelf pin kit",
                ("pins", "pegs", "shelf pin", "shelf peg"),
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
                ("door hinge", "hinge"),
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
                ("table leg", "leg"),
                990,
                5,
                "Step 2 · All four legs are interchangeable.",
            ),
        ),
    ),
)
CATALOG = {product.sku: product for product in PRODUCTS}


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
POLICIES = (PROOF, DAMAGE, MISSING, REVIEW, STOCK)
