import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import (
    assistant,
    auth,
    communication,
    demo,
    operations,
    photos,
    report,
    resolutions,
    review,
    sourcing,
    store,
    vision,
)
from .accounts import Accounts, load_accounts
from .catalog import CATALOG, POLICIES, PRODUCTS, SUBSTITUTES, service_stock
from .database import Database, begin_snapshot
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
from .runtime import secret

DEFAULT_DB = store.ROOT / "data" / "cases.sqlite3"


def read_upload(upload: UploadFile) -> bytes:
    data = upload.file.read(MAX_FILE_BYTES + 1)
    if not data or len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "Choose a non-empty attachment of at most 4 MB.")
    return data


def read_photos(uploads: list[UploadFile] | None) -> bytes | None:
    if len(uploads or []) > photos.MAX_VIEWS:
        raise ValueError("Choose up to three product photos.")
    return photos.bundle([clean_image(read_upload(f)) for f in uploads or []])


def view_at(raw: bytes, index: int) -> bytes:
    images = photos.views(raw)
    if not 0 <= index < len(images):
        raise HTTPException(404, "Photo view not found.")
    return images[index]


def create_app(
    path: Database, *, seed: bool = True, accounts: Accounts | None = None, local_http: bool = False
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        app.state.accounts = accounts or load_accounts()
        store.initialize(path, seed)
        yield

    app = FastAPI(
        title="ResolveIQ", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    auth.install(app, path, local_http=local_http)
    workspace_api = APIRouter(dependencies=[Depends(auth.authorize)])

    @app.get("/api/demo/{scenario}")
    def public_demo(scenario: demo.Scenario):
        return demo.walkthrough(scenario)

    def download_pdf(content: bytes, name: str):
        return Response(
            content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{name}.pdf"',
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/demo/{scenario}/report")
    def sample_pdf(scenario: demo.Scenario):
        return download_pdf(demo.pdf(scenario), "ResolveIQ-" + scenario)

    @workspace_api.get("/api/cases/{case_id}/report")
    def case_pdf(case_id: int, version: int):
        try:
            with store.connection(path) as db:
                begin_snapshot(db)
                case = communication.load(db, case_id, version)
                case["id"] = case_id
                flags = review.flags_for(store.cases(db))[case_id]
                image = db.execute("SELECT photo FROM cases WHERE id=?", (case_id,)).fetchone()[
                    "photo"
                ]
            return download_pdf(
                report.render(case, image, flags), f"ResolveIQ-{case_id}-v{version}"
            )
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @workspace_api.get("/api/catalog/images/{key}")
    def catalog_image(key: str):
        photo = catalog().photos.get(key)
        if not photo or not photo.is_file() or photo.is_symlink():
            raise HTTPException(404, "Product photo unavailable.")
        return FileResponse(photo, media_type="image/jpeg", headers={"Cache-Control": "private"})

    @workspace_api.get("/api/workspace")
    def workspace(request: Request, include_operations: bool = False):
        with store.connection(path) as db:
            begin_snapshot(db)
            cases = store.cases(db)
            result = {
                "cases": cases,
                "inventory": store.inventory(db),
                "products": [asdict(p) for p in PRODUCTS],
                "substitutes": [asdict(alt) for alt in SUBSTITUTES],
                "manager_enabled": request.state.user.role == "manager",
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
                result["operations"]["flags"] = review.flags_for(cases)
            return result

    @workspace_api.post("/api/knowledge")
    def knowledge(query: KnowledgeQuery):
        if query.product and query.product not in CATALOG:
            raise HTTPException(422, "Choose a product with a local assembly guide.")
        sources, method = retrieve(query.question, query.product)
        return {"method": method, "sources": sources[:4]}

    @workspace_api.post("/api/invoices/extract")
    def preview_invoice(invoice: UploadFile, response: Response) -> Invoice:
        """Preview the uploaded document without creating a case or retaining the file."""
        response.headers["Cache-Control"] = "no-store"
        try:
            bill, _, _ = read_invoice(read_upload(invoice), invoice.filename or "")
            return bill
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @workspace_api.post("/api/lab/photo")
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

    @workspace_api.post("/api/lab/run")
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
        photo: list[UploadFile] | None = None,
    ) -> TestResult:
        """Run the real checks with catalogue stock, no writes and no external draft calls."""
        response.headers["Cache-Control"] = "no-store"
        try:
            claim = Claim(customer="Alex", order=order, product=product, complaint=complaint)
            bill = Invoice()
            if invoice:
                bill, _, _ = read_invoice(read_upload(invoice), invoice.filename or "")
            image = read_photos(photo)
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

    @workspace_api.post("/api/cases", status_code=201)
    def create(
        customer: Annotated[str, Form()],
        order: Annotated[str, Form()],
        product: Annotated[str, Form()],
        complaint: Annotated[str, Form()],
        example: Annotated[bool, Form()] = False,
        invoice: UploadFile | None = None,
        photo: list[UploadFile] | None = None,
    ):
        try:
            claim = Claim(customer=customer, order=order, product=product, complaint=complaint)
            document = (read_upload(invoice), invoice.filename or "") if invoice else None
            image = read_photos(photo)
            with store.connection(path) as db:
                return store.create_case(db, claim, document, image, example=example)
        except ValidationError as exc:
            raise HTTPException(422, "Check the name, order ID, product and complaint.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @workspace_api.post("/api/cases/{case_id}/evidence")
    def add_evidence(
        case_id: int,
        version: Annotated[int, Form(ge=1)],
        invoice: UploadFile | None = None,
        photo: list[UploadFile] | None = None,
    ):
        try:
            document = (read_upload(invoice), invoice.filename or "") if invoice else None
            image = read_photos(photo)
            with store.connection(path) as db:
                return store.add_evidence(db, case_id, version, document, image)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @workspace_api.post("/api/cases/{case_id}/actions")
    def act(case_id: int, action: Action):
        try:
            with store.connection(path) as db:
                return store.review(db, case_id, action)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @workspace_api.post("/api/cases/{case_id}/compose")
    def compose(case_id: int, request: ComposeRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with store.connection(path) as db:
                begin_snapshot(db)
                case = communication.load(db, case_id, request.version)
                return communication.compose(case, request, store.inventory(db), store.now())
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @workspace_api.post("/api/cases/{case_id}/assistant")
    def ask(case_id: int, request: CaseQuestion, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with store.connection(path) as db:
                begin_snapshot(db)
                case = communication.load(db, case_id, request.version)
                stock = store.inventory(db)
                now = store.now()
                totals = (
                    review.monthly_costs(store.cases(db), now)
                    if "month" in request.question.casefold()
                    else None
                )
            return assistant.answer(case_id, case, request.question, stock, now, totals=totals)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @workspace_api.post("/api/cases/{case_id}/contact")
    def contact(
        case_id: int,
        action: communication.ContactAction,
        request: Request,
    ):
        try:
            with store.connection(path) as db:
                return communication.record(
                    db, case_id, action, manager=request.state.user.role == "manager"
                )
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @workspace_api.post("/api/cases/{case_id}/plan")
    def decide(case_id: int, action: PlanAction, request: Request):
        if action.action in {"approve", "decline"}:
            auth.require_manager(request)
        try:
            with store.connection(path) as db:
                return resolutions.decide(db, case_id, action)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @workspace_api.post("/api/cases/{case_id}/supplier")
    def supplier(
        case_id: int,
        action: SupplierUpdate | StockReceipt,
        request: Request,
    ):
        if isinstance(action, StockReceipt):
            auth.require_manager(request)
        try:
            with store.connection(path) as db:
                return sourcing.update(db, case_id, action)
        except KeyError as exc:
            raise HTTPException(404, "Case not found.") from exc
        except store.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @workspace_api.get("/api/cases/{case_id}/photos/{version}")
    def previous_photo(case_id: int, version: int, view: int = 0):
        with store.connection(path) as db:
            row = db.execute(
                "SELECT photo FROM previous_photos WHERE case_id=? AND version=?",
                (case_id, version),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Previous photo not found.")
        return Response(
            view_at(row["photo"], view),
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @workspace_api.get("/api/cases/{case_id}/files/{kind}")
    def attachment(case_id: int, kind: str, view: int = 0):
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
            view_at(row[kind], view) if kind == "photo" else row[kind],
            headers=headers,
            media_type="image/jpeg" if kind == "photo" else "application/octet-stream",
        )

    app.include_router(workspace_api)
    web = store.ROOT / "web" / "out"
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


def configured_database() -> Database:
    url = secret("DATABASE_URL")
    if url is not None or os.getenv("RENDER"):
        if not url or not url.startswith(("postgresql://", "postgres://")):
            raise ValueError("Supply a PostgreSQL DATABASE_URL.")
        return url
    return Path(os.getenv("RESOLVEIQ_DB", DEFAULT_DB))


app = create_app(
    configured_database(),
    seed=os.getenv("RESOLVEIQ_SEED", "1") == "1",
    local_http=os.getenv("RESOLVEIQ_LOCAL_HTTP") == "1" and not os.getenv("RENDER"),
)
