from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .catalog import CATALOG
from .product_index import ProductMatch, catalog


class Claim(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    customer: str = Field(min_length=2, max_length=80)
    order: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{2,31}$")
    product: str
    complaint: str = Field(min_length=8, max_length=3000)

    @field_validator("order")
    @classmethod
    def normalize_order(cls, value: str) -> str:
        return value.upper()

    @field_validator("product")
    @classmethod
    def known_product(cls, value: str) -> str:
        if value not in CATALOG and value not in catalog().products:
            raise ValueError("Choose a product from the catalogue.")
        return value


class InvoiceItem(BaseModel):
    model_number: str
    description: str
    page: int = Field(ge=1)


InvoiceField = Literal["order", "product", "purchased"]


class Invoice(BaseModel):
    number: str | None = None
    order: str | None = None
    product: str | None = None
    purchased: date | None = None
    method: str = "No invoice"
    conflicts: list[InvoiceField] = Field(default_factory=list)
    items: list[InvoiceItem] = Field(default_factory=list)
    catalog_matches: list[ProductMatch] = Field(default_factory=list)
    needs_review: bool = False
    item_note: str | None = None


class Photo(BaseModel):
    views: list["Photo"] = Field(default_factory=list)
    conflict: str | None = None
    result: Literal["missing", "damage", "unclear", "unavailable"] = "missing"
    detail: str = "No photo supplied."
    score: float | None = None
    prompt_signal: Literal["break", "dent", "scratch", "intact"] | None = None
    class_margin: float | None = None
    signal: (
        Literal[
            "break",
            "scratch",
            "dent",
            "missing_hardware",
            "hardware",
            "intact",
            "unrelated",
            "uncertain",
        ]
        | None
    ) = None
    comparison: Literal["similar", "uncertain", "mismatch", "unavailable"] = "unavailable"
    similarity: float | None = None
    reference: str | None = None
    compared: int = 0


class Check(BaseModel):
    summary: str = ""
    title: str
    detail: str
    passed: bool
    source: str
    evidence: str
    guide_ref: str | None = None


class Source(BaseModel):
    ref: str
    title: str
    text: str
    product: str | None = None


class KnowledgeQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=2, max_length=500)
    product: str | None = None


class EvidenceStep(BaseModel):
    stage: str
    confidence: Literal["High", "Moderate", "Low", "Unrated"]
    basis: str
    refs: list[str]


class EvidenceReport(BaseModel):
    timings_ms: dict[str, float] = Field(default_factory=dict)
    summary: str
    conflicts: list[str]
    steps: list[EvidenceStep]
    sources: list[Source]
    method: str


class Option(BaseModel):
    kind: Literal["substitute", "source", "exchange"]
    sku: str
    name: str
    cost: int
    savings: int
    policy: str
    reason: str


class Finding(BaseModel):
    title: str
    issue: str
    part: str | None
    checks: list[Check]
    outcome: Literal["replace", "request", "refer"]
    reasons: list[str]
    reply: str
    writer: str = "Local template"
    photo_request: str | None = None
    options: list[Option] = Field(default_factory=list)
    report: EvidenceReport | None = None
    safety_probability: float | None = None
    safety_source: Literal["rules", "minilm", "hybrid"] | None = None


class TestResult(BaseModel):
    invoice: Invoice
    photo: Photo
    finding: Finding


class Action(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    action: Literal["approve", "request", "request_photo", "escalate", "close", "save_reply"]
    version: int = Field(ge=1)
    note: str = Field(default="", max_length=2000)


class CaseRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    version: int = Field(ge=1, strict=True)


class ComposeRequest(CaseRequest):
    channel: Literal["Email", "Chat"] = "Email"
    tone: Literal["Warm", "Concise", "Formal"] = "Warm"
    purpose: Literal["Update", "Follow-up"] = "Update"


class ContactMessage(CaseRequest):
    action: Literal["incoming", "outgoing"]
    channel: Literal["Email", "Chat"]
    text: str = Field(min_length=1, max_length=2000)
    hours: int | None = Field(default=None, ge=1, le=168, strict=True)


class Reminder(CaseRequest):
    action: Literal["schedule"]
    hours: int = Field(ge=1, le=168, strict=True)


class CancelReminder(CaseRequest):
    action: Literal["cancel"]


class Acknowledge(CaseRequest):
    action: Literal["reviewed"]
    note: str = Field(min_length=1, max_length=500)


class CaseQuestion(CaseRequest):
    question: str = Field(min_length=2, max_length=400)


class PlanAction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    action: Literal["propose", "source", "refresh", "approve", "decline", "withdraw"]
    version: int = Field(ge=1)
    sku: str | None = Field(default=None, min_length=1, max_length=40)
    note: str = Field(default="", max_length=1000)


class SupplierUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    version: int = Field(ge=1)
    action: Literal["confirm", "delay", "follow_up", "unavailable", "cancel"]
    note: str = Field(min_length=1, max_length=1000)
    eta: date | None = None


class StockReceipt(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    version: int = Field(ge=1)
    action: Literal["receive"]
    note: str = Field(min_length=1, max_length=1000)
    reference: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9/-]{2,39}$")
    quantity: int = Field(strict=True, ge=1, le=1000)
