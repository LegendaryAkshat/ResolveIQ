"""Render an investigation from its saved evidence. No inference or network access."""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from PIL import Image as Pillow
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .catalog import CATALOG
from .photos import views

FONT_DIR = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Vera", str(FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("VeraBold", str(FONT_DIR / "VeraBd.ttf")))

INK = "#142139"
VIOLET = "#5137BC"
MUTED = "#475A74"


def paragraph(text, size=10, color=INK, bold=False, gap=6):
    style = ParagraphStyle(
        "report",
        fontName="VeraBold" if bold else "Vera",
        fontSize=size,
        leading=size * 1.45,
        textColor=colors.HexColor(color),
        spaceAfter=gap,
        keepWithNext=bold and size >= 13,
    )
    plain = str(text).replace("₹", "INR ").replace("→", " to ")
    return Paragraph(escape(plain), style)


def thumbnail(raw):
    with Pillow.open(BytesIO(raw)) as image:
        image.thumbnail((480, 280))
        data = BytesIO()
        image.convert("RGB").save(data, "JPEG", quality=85)
        scale = min(148 / image.width, 92 / image.height)
        return Image(data, width=image.width * scale, height=image.height * scale)


def render(case: dict, raw: bytes | None, flags: list[str], *, sample=False) -> bytes:
    output = BytesIO()
    label = "Demo" if sample else f"RQ-{case['id']:04d}"
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=38,
        rightMargin=38,
        topMargin=72,
        bottomMargin=54,
        title=f"ResolveIQ | {label} | Investigation",
        author="ResolveIQ",
    )

    def frame(canvas, document):
        canvas.setFillColor(colors.HexColor(VIOLET))
        canvas.rect(0, A4[1] - 5, A4[0], 5, fill=1, stroke=0)
        canvas.setFont("VeraBold", 14)
        canvas.drawString(44, 802, "ResolveIQ")
        canvas.setFont("Vera", 9)
        canvas.drawRightString(550, 803, f"INVESTIGATION     /     {label}")
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(
            44,
            29,
            "Fictional walkthrough  /  Simulation only"
            if sample
            else "Private workspace  /  Internal review",
        )
        canvas.drawRightString(550, 29, f"Page {document.page}")

    finding = case["finding"]
    report = finding.get("report") or {}
    product = CATALOG.get(case["product"])
    invoice = case["invoice"]
    flow = []

    def heading(text):
        flow.extend([Spacer(1, 6), paragraph(text, 13, VIOLET, True)])

    def line(text):
        flow.append(paragraph(text))

    def grid(rows, widths):
        table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT", splitByRow=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDE9FF")),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#F4F6FA")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        flow.extend([table, Spacer(1, 8)])

    flow.append(paragraph(finding["title"], 19, INK, True))
    flow.append(
        paragraph(
            f"{case['order']}   /   {case['product']}   /   {case['status']}   /   {case['created'][:10]}",
            10,
            VIOLET,
            True,
        )
    )
    line(f"{case['customer']}  ·  {case['complaint']}")
    line(
        f"Invoice order {invoice.get('order') or 'unverified'}   /   SKU {invoice.get('product') or 'unverified'}   /   Purchased {invoice.get('purchased') or 'unverified'}"
    )
    images = views(raw)
    if images:
        captions = [f"Customer view {i + 1}" for i in range(len(images))]
        if product and len(images) < 3:
            catalog = (
                Path(__file__).resolve().parents[1]
                / "web/public/products"
                / f"{product.image}.webp"
            )
            if catalog.exists():
                images.insert(0, catalog.read_bytes())
                captions.insert(0, "Catalog")
        grid(
            [
                [paragraph(name, 9, VIOLET, True) for name in captions],
                [thumbnail(photo) for photo in images],
            ],
            [168] * len(images),
        )
        line(case["photo"]["detail"])
        for i, view in enumerate(case["photo"].get("views", []), 1):
            line(f"View {i}  ·  {view['detail']}")
    heading("Recommendation")
    line(report.get("summary") or " ".join(finding["reasons"]) or finding["title"])
    for reason in dict.fromkeys(finding["reasons"] + flags):
        line(reason)
    if flags:
        line("These matches need a human check. They do not establish misconduct.")
    option = case.get("fulfillment")
    if product and (finding["outcome"] == "replace" or option):
        part = next((p for p in product.parts if p.sku == finding["part"]), None)
        if option or part:
            cost = option["cost"] if option else part.cost
            sku = option["sku"] if option else part.sku
            line(
                f"{sku}  INR {cost:,}   /   Whole unit  INR {product.replacement_cost:,}   /   Difference  INR {product.replacement_cost - cost:,}"
            )
            flow.append(
                paragraph(
                    "Catalog estimate before shipping and labor. Approval is recorded separately.",
                    8,
                    MUTED,
                )
            )
    for choice in finding.get("options", []):
        line(
            f"{choice['kind'].title()}  ·  {choice['sku']}  ·  INR {choice['cost']:,}  ·  {choice['policy']}  ·  {choice['reason']}"
        )
    heading("Evidence and checks")
    rows = [[paragraph(v, 9, VIOLET, True) for v in ("Check", "Evidence", "Confidence")]]
    for i, check in enumerate(finding["checks"]):
        steps = report.get("steps", [])
        step = steps[i] if i < len(steps) else {}
        rows.append(
            [
                paragraph(check["title"], 9, INK, True),
                paragraph(check["detail"] + "  " + " ".join(step.get("refs", [])), 9),
                paragraph(step.get("confidence", "Unrated"), 9, MUTED),
            ]
        )
    grid(rows, [144, 266, 96])
    flow.append(CondPageBreak(290))
    if report.get("sources"):
        heading("Guide and warranty references")
        for source in report["sources"]:
            line(f"{source['ref']}  ·  {source['title']}  ·  {source['text']}")
    if times := report.get("timings_ms"):
        heading("Investigation timings")
        line("  /  ".join(f"{label} {value:g} ms" for label, value in times.items()))
        flow.append(
            paragraph(
                "Stage durations can overlap. Network and human review time are excluded.", 9, MUTED
            )
        )
    heading("Decision history")
    if sample:
        line("Illustrative recommendation only. No reservation or customer contact occurred.")
    for event in case["events"]:
        # Exclude private correspondence and notes from the portable history.
        line(
            f"{event['at'][:16].replace('T', ' ')} UTC  ·  {event['title']}  ·  {event.get('actor', 'System')}"
        )
    doc.build(flow, onFirstPage=frame, onLaterPages=frame)
    return output.getvalue()
