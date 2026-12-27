import hmac
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Form, Header, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import assistant, communication, operations, resolutions, sourcing, store, vision
from .catalog import CATALOG, POLICIES, PRODUCTS, SUBSTITUTES, service_stock
from .evidence import saved_report
from .investigation import investigate
from .invoice import MAX_FILE_BYTES, clean_image, read_invoice
from .models import (
    Action,
    CaseQuestion,
    Claim,
    ComposeRequest,
    Invoice,
    KnowledgeQuery,
    Photo,
    PlanAction,
    StockReceipt,
    SupplierUpdate,
    TestResult,
)
from .product_index import catalog
from .retrieval import retrieve

DEFAULT_DB = store.ROOT / "data" / "cases.sqlite3"


def verified_manager(code: str) -> bool:
    expected = os.getenv("RESOLVEIQ_MANAGER_CODE", "").strip()
    return bool(expected) and hmac.compare_digest(code.encode(), expected.encode())


def require_manager(code: str) -> None:
    if not verified_manager(code):
        raise HTTPException(403, "A valid manager code is required.")


def read_upload(upload: UploadFile) -> bytes:
    data = upload.file.read(MAX_FILE_BYTES + 1)
    if not data or len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "Choose a non-empty attachment of at most 4 MB.")
    return data


def create_app(path: Path, *, seed: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store.initialize(path, seed)
        yield

    app = FastAPI(title="ResolveIQ", lifespan=lifespan)

    @app.get("/api/catalog/images/{key}")
    def catalog_image(key: str):
        photo = catalog().photos.get(key)
        if not photo or not photo.is_file() or photo.is_symlink():
            raise HTTPException(404, "Product photo unavailable.")
        return FileResponse(photo, media_type="image/jpeg", headers={"Cache-Control": "private"})

    @app.get("/api/workspace")
    def workspace(include_operations: bool = False):
        with store.connection(path) as db:
            db.execute("BEGIN")
            cases = store.cases(db)
            result = {
                "cases": cases,
                "inventory": store.inventory(db),
                "products": [asdict(p) for p in PRODUCTS],
                "substitutes": [asdict(alt) for alt in SUBSTITUTES],
                "manager_enabled": bool(os.getenv("RESOLVEIQ_MANAGER_CODE", "").strip()),
                "policies": [asdict(p) for p in POLICIES],
                "vision": vision.ready(),
                "catalog_size": len(catalog().products),
            }
            if include_operations:
                for case in cases:
                    if case["status"] == "Sourcing":
                        sourcing.active_request(case["id"], case)
                    if not case["finding"].get("report") and case["product"] in CATALOG:
                        case["finding"]["report"] = saved_report(case)
                result["operations"] = operations.snapshot(cases, store.now())
            return result

    @app.post("/api/knowledge")
    def knowledge(query: KnowledgeQuery):
        if query.product and query.product not in CATALOG:
            raise HTTPException(422, "Choose a product with a local assembly guide.")
        sources, method = retrieve(query.question, query.product)
        return {"method": method, "sources": sources[:4]}

    @app.post("/api/invoices/extract")
    def preview_invoice(invoice: UploadFile, response: Response) -> Invoice:
        """Preview the uploaded document without creating a case or retaining the file."""
        response.headers["Cache-Control"] = "no-store"
        try:
            bill, _, _ = read_invoice(read_upload(invoice), invoice.filename or "")
            return bill
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/lab/photo")
    def compare_upload(
        response: Response, product: Annotated[str, Form()], photo: UploadFile
    ) -> Photo:
        """Compare a photo with one scanned merchant SKU without opening a case."""
        response.headers["Cache-Control"] = "no-store"
        if product not in catalog().products:
            raise HTTPException(422, "Choose a merchant product from the invoice.")
        try:
            image = clean_image(read_upload(photo))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return vision.inspect_photo(image, product)

    @app.post("/api/lab/run")
    def run_test(
        response: Response,
        order: Annotated[str, Form()],
        product: Annotated[str, Form()],
        complaint: Annotated[str, Form()],
        reported: Annotated[date, Form()],
        stock_mode: Annotated[
            Literal["catalog", "restocked", "service", "unit", "empty"], Form()
        ] = "catalog",
        invoice: UploadFile | None = None,
        photo: UploadFile | None = None,
    ) -> TestResult:
        """Run the real checks with catalogue stock, no writes and no external draft calls."""
        response.headers["Cache-Control"] = "no-store"
        try:
            claim = Claim(customer="Alex", order=order, product=product, complaint=complaint)
            bill = Invoice()
            if invoice:
                bill, _, _ = read_invoice(read_upload(invoice), invoice.filename or "")
            image = clean_image(read_upload(photo)) if photo else None
        except ValidationError as exc:
            raise HTTPException(422, "Check the order ID, product and complaint.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        evidence = vision.inspect_photo(image, claim.product)
        stock = service_stock()
        if stock_mode != "catalog" and product in CATALOG:
            for part in CATALOG[product].parts:
                stock[part.sku] = int(stock_mode == "restocked")
            if stock_mode in {"unit", "empty"}:
                for alt in SUBSTITUTES:
                    stock[alt.sku] = 0
            if stock_mode == "empty":
                stock[product] = 0
        finding = investigate(claim, bill, evidence, reported, stock, local_only=True)
        return TestResult(invoice=bill, photo=evidence, finding=finding)

    @app.post("/api/cases", status_code=201)
    def create(
        customer: Annotated[str, Form()],
        order: Annotated[str, Form()],
        product: Annotated[str, Form()],
        complaint: Annotated[str, Form()],
        example: Annotated[bool, Form()] = False,
        invoice: UploadFile | None = None,
        photo: UploadFile | None = None,
    ):
        try:
            claim = Claim(customer=customer, order=order, product=product, complaint=complaint)
            document = (read_upload(invoice), invoice.filename or "") if invoice else None
            image = clean_image(read_upload(photo)) if photo else None
            with store.connection(path) as db:
                return store.create_case(db, claim, document, image, example=example)
        except ValidationError as exc:
            raise HTTPException(422, "Check the name, order ID, product and complaint.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/cases/{case_id}/evidence")
    def add_evidence(
        case_id: int,
        version: Annotated[int, Form(ge=1)],
        invoice: UploadFile | None = None,
        photo: UploadFile | None = None,
    ):
        try:
            document = (read_upload(invoice), invoice.filename or "") if invoice else None
            image = clean_image(read_upload(photo)) if photo else None
            with store.connection(path) as db:
                return store.add_evidence(db, case_id, version, document, image)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/cases/{case_id}/actions")
    def act(case_id: int, action: Action):
        try:
            with store.connection(path) as db:
                return store.review(db, case_id, action)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/compose")
    def compose(case_id: int, request: ComposeRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with store.connection(path) as db:
                db.execute("BEGIN")
                case = communication.load(db, case_id, request.version)
                return communication.compose(case, request, store.inventory(db), store.now())
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/assistant")
    def ask(case_id: int, request: CaseQuestion, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with store.connection(path) as db:
                db.execute("BEGIN")
                case = communication.load(db, case_id, request.version)
                stock = store.inventory(db)
            return assistant.answer(case_id, case, request.question, stock, store.now())
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/contact")
    def contact(
        case_id: int,
        action: communication.ContactAction,
        x_manager_code: Annotated[str, Header()] = "",
    ):
        try:
            with store.connection(path) as db:
                return communication.record(
                    db, case_id, action, manager=verified_manager(x_manager_code)
                )
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/cases/{case_id}/plan")
    def decide(case_id: int, action: PlanAction, x_manager_code: Annotated[str, Header()] = ""):
        if action.action in {"approve", "decline"}:
            require_manager(x_manager_code)
        try:
            with store.connection(path) as db:
                return resolutions.decide(db, case_id, action)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/supplier")
    def supplier(
        case_id: int,
        action: SupplierUpdate | StockReceipt,
        x_manager_code: Annotated[str, Header()] = "",
    ):
        if isinstance(action, StockReceipt):
            require_manager(x_manager_code)
        try:
            with store.connection(path) as db:
                return sourcing.update(db, case_id, action)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/cases/{case_id}/photos/{version}")
    def previous_photo(case_id: int, version: int):
        with store.connection(path) as db:
            row = db.execute(
                "SELECT photo FROM previous_photos WHERE case_id=? AND version=?",
                (case_id, version),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Previous photo not found.")
        return Response(
            row["photo"],
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/cases/{case_id}/files/{kind}")
    def attachment(case_id: int, kind: str):
        if kind not in {"photo", "invoice"}:
            raise HTTPException(404, "Attachment not found.")
        with store.connection(path) as db:
            row = db.execute(
                "SELECT photo, invoice, record FROM cases WHERE id=?", (case_id,)
            ).fetchone()
            if not row or not row[kind]:
                raise HTTPException(404, "Attachment not found.")
            suffix = "jpg" if kind == "photo" else store.get_case(db, case_id)["document"]
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if kind == "invoice":
            headers["Content-Disposition"] = f'attachment; filename="invoice-{case_id}.{suffix}"'
        return Response(
            row[kind],
            headers=headers,
            media_type="image/jpeg" if kind == "photo" else "application/octet-stream",
        )

    web = store.ROOT / "web" / "out"
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


app = create_app(
    Path(os.getenv("RESOLVEIQ_DB", DEFAULT_DB)), seed=os.getenv("RESOLVEIQ_SEED", "1") == "1"
)
