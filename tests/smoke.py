"""Verify the running demo with an agent account and fictional, unsaved evidence."""

import os
from io import BytesIO
from pathlib import Path
from time import sleep

import httpx
from PIL import Image, ImageDraw, ImageFont

LOCAL = "http://127.0.0.1:8000"


def sample_invoice() -> bytes:
    image = Image.new("RGB", (900, 1200), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=38)
    for row, text in enumerate(["Order ID: ORD-48291", "SKU: AAR-01", "Date: 2026-12-19"]):
        draw.text((45, 45 + 85 * row), text, fill="black", font=font)
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def check_models(client: httpx.Client) -> None:
    guide = (
        client.post(
            "/api/knowledge",
            json={"question": "How do I attach the chair leg?", "product": "AAR-01"},
        )
        .raise_for_status()
        .json()
    )
    assert (
        guide["method"] in {"MiniLM + keywords", "MiniLM + keywords (pgvector)"}
        and guide["sources"]
    )
    if os.getenv("RESOLVEIQ_EXPECT_PGVECTOR") == "1":
        assert guide["method"] == "MiniLM + keywords (pgvector)"
    print(f"Guide search used {guide['method']}.")
    scan = (
        client.post("/api/invoices/extract", files={"invoice": ("receipt.png", sample_invoice())})
        .raise_for_status()
        .json()
    )
    assert scan["method"] == "Image OCR" and scan["order"] == "ORD-48291", scan
    result = (
        client.post(
            "/api/lab/run",
            data={
                "order": "ORD-48291",
                "product": "AAR-01",
                "reported": "2026-12-22",
                "complaint": "The front left leg has a deep crack.",
            },
            files={"photo": ("split.webp", Path("web/public/products/split.webp").read_bytes())},
        )
        .raise_for_status()
        .json()
    )
    assert result["photo"]["result"] == "damage" and result["photo"]["compared"] >= 1
    folder = Path(__file__).resolve().parents[1] / "web/public/products"
    pair = (
        client.post(
            "/api/lab/run",
            data={
                "order": "ORD-48291",
                "product": "AAR-01",
                "reported": "2026-12-22",
                "complaint": "The front left leg has a deep crack.",
            },
            files=[
                ("invoice", ("bill.txt", b"Order ID: ORD-48291\nSKU: AAR-01\nDate: 2026-12-19")),
                ("photo", ("one.webp", (folder / "split.webp").read_bytes())),
                ("photo", ("two.webp", (folder / "chair.webp").read_bytes())),
            ],
        )
        .raise_for_status()
        .json()
    )
    assert len(pair["photo"]["views"]) == 2 and pair["finding"]["outcome"] == "refer"
    print("Mixed photo views referred for review.")
    print("MiniLM, invoice OCR and catalog photo analysis passed.")


def smoke(base: str, username: str, password: str, expected: int) -> None:
    assert base == LOCAL or base.startswith("https://")
    with httpx.Client(base_url=base, timeout=90, headers={"X-ResolveIQ": "workspace"}) as client:
        for attempt in range(60):
            try:
                if client.get("/api/health").json() == {"status": "ok"}:
                    break
            except (httpx.TransportError, ValueError):
                pass
            if attempt == 59:
                raise RuntimeError("Database health check failed")
            sleep(1)
        assert "ResolveIQ" in client.get("/").raise_for_status().text
        for mode, route in (
            ("repair", "replace"),
            ("shortage", "refer"),
            ("conflict", "refer"),
            ("no-photo", "request"),
        ):
            preview = client.get(f"/api/demo/{mode}").raise_for_status().json()
            assert preview["finding"]["outcome"] == route
            if mode != "no-photo":
                assert preview["photo"]["signal"] == "break"
            assert ("manager" in preview["drafts"]) == (mode == "shortage")
        assert "resolveiq_session" not in client.cookies
        sample = client.get("/api/demo/repair/report").raise_for_status()
        assert sample.content.startswith(b"%PDF-")
        assert client.get("/api/cases/1/report?version=1").status_code == 401
        print("Four isolated walkthroughs passed before sign-in.")
        assert client.get("/api/workspace").status_code == 401
        result = client.post("/api/auth/login", json={"username": username, "password": password})
        assert result.raise_for_status().json() == {"username": username, "role": "agent"}
        assert (
            "Secure" in result.headers["Set-Cookie"] and "HttpOnly" in result.headers["Set-Cookie"]
        )
        if base == LOCAL:
            # CI talks directly to the internal HTTP container port behind the HTTPS proxy.
            client.headers["Cookie"] = result.headers["Set-Cookie"].split(";", 1)[0]
        try:
            data = client.get("/api/workspace").raise_for_status().json()
            assert len(data["cases"]) == expected and not data["manager_enabled"] and data["vision"]
            assert data["catalog_size"] >= 2
            case = data["cases"][0]
            pdf = client.get(
                f"/api/cases/{case['id']}/report?version={case['version']}"
            ).raise_for_status()
            assert pdf.content.startswith(b"%PDF-") and "no-store" in pdf.headers["cache-control"]
            print("Public and private PDF checks passed.")
            check_models(client)
            after = client.get("/api/workspace").raise_for_status().json()
            assert data["inventory"] == after["inventory"] and data["cases"] == after["cases"]
        finally:
            client.post("/api/auth/logout").raise_for_status()
        assert client.get("/api/workspace").status_code == 401
    print("Image serves the web build and authenticated PostgreSQL workspace.")


if __name__ == "__main__":
    base = os.getenv("DEMO_URL", LOCAL).rstrip("/")
    if base == LOCAL:
        smoke(LOCAL, "tester", "ci-only", 7)
    else:
        smoke(base, os.environ["DEMO_AGENT"], os.environ["DEMO_PASSWORD"], 25)
