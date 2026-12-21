# ResolveIQ

A customer opens a box and finds a split in the front leg of a dining chair. Should the retailer collect the whole chair? ResolveIQ gives a support agent the invoice match, photo signal, compatible part, warranty clause and stock count in one place. The agent can approve a part, ask for evidence or escalate.

![A furniture claim in the ResolveIQ review workspace](docs/inbox.png)

The sample chair costs ₹6,490 to replace. The compatible leg costs ₹650. **₹5,840 is the estimated difference for this fictional order.** Actual savings would depend on shipping, labor and the outcome of the claim.

## Run locally

Install Python 3.12, [uv](https://docs.astral.sh/uv/) and Node.js 24 or newer. From the repository root, run the following commands.

```sh
uv sync --frozen --python 3.12
uv run python -m server.download
cd web
npm ci
npm run build
cd ..
uv run uvicorn server.main:app --host 127.0.0.1 --port 8099
```

Open [the inbox](http://127.0.0.1:8099) or [the API explorer](http://127.0.0.1:8099/docs). The production build is a static Next.js export served by FastAPI. During frontend development, keep the API on port 8099 and run `npm run dev` in `web`.

The model download is optional and uses about 180 MB. The first run creates a local SQLite database with seven fictional cases. Set `RESOLVEIQ_DB` to a fresh path to run an independent demo or set `RESOLVEIQ_SEED=0` before creating a new database to start empty. Existing databases keep their original decisions.

## Try three paths

1. Open **Cracked front leg**. Inspect the customer photo beside the catalogue photo. Expand **Within warranty** and **Component identified** to read the source. Approve and open History. One unit of AAR-FL-01 is reserved.
2. Select **New case → Load example → Investigate case**. The hardware kit is missing, so a photo is optional. Try escalating with a note. The stock count stays unchanged.
3. Open **Damaged shelf panel**. The invoice matches but the photo is missing. Prepare a request, then add evidence to the same case. The reporting window is measured from the original report.

For custom cases, use a listed product and fictional order. The invoice reader accepts a UTF-8 text file, text PDF of up to three pages, or a clear JPEG, PNG or WebP. Files are limited to 4 MB each. For a scanned PDF, upload an image of the page. Use one label per line, with a purchase date appropriate for the test.

```text
Order ID: ORD-48291
SKU: AAR-01
Date: 2026-12-13
```

## How a decision is made

- [The LangGraph workflow](server/investigation.py) identifies the issue and checks invoice fields in parallel. Coverage uses the selected clause and purchase date. Stock lookup uses the catalogue part number. Planning waits for both checks.
- [The catalogue](server/catalog.py) holds the sample prices, reporting windows, exclusions and guide text. A compatible part and the applicable checks must agree before the reviewer can approve. Unknowns, mismatches and out-of-stock parts take another path.
- [RapidOCR and PDF extraction](server/invoice.py) read supplied documents. Matching the order and SKU checks consistency. It cannot prove an invoice is authentic.
- [CLIP](server/vision.py) compares a photo with three candidate descriptions. The score is relative to those descriptions. A reviewer must check the actual defect and part. Without the model, new damage photos need manual review and the example split uses a labeled fixture.
- [MiniLM](server/retrieval.py) searches the selected product’s assembly steps when a part name is missing. A semantic suggestion is a lead for a specialist. It cannot authorize a reservation.
- [The case store](server/store.py) checks the case version, prevents duplicate reservations for an order and part, and decrements stock atomically. History records the decision, notes and draft edits.

The default response writer is a local template. To opt into generated wording, set both `OPENAI_API_KEY` and `RESOLVEIQ_DRAFT_MODEL` in the server environment. The writer sends selected reference excerpts and a draft body to the OpenAI Responses API. This can incur charges. Its output is editable and has no inventory permissions. A timeout leaves the template in place.

## Verification

```sh
uv run ruff check server tests
uv run ruff format --check server tests
uv run pytest -q
cd web
npm run lint
npm run build
npx playwright install chromium
npx playwright test
```

Browser tests use a separate database. Two Python inference tests skip if the corresponding model files are missing. The [debugging walkthrough](docs/debugging.md) explains where to set breakpoints and how to reproduce uncertain cases.

## Scope

This is a single-workspace local prototype for synthetic data. The app has no sign-in or tenant isolation. It stores evidence in a local database and uses simulated inventory. Keep it on loopback. No message, refund, shipment or external ticket is issued. Authentication, private file storage, real order verification and merchant integrations remain open work.

Model downloads use pinned revisions and SHA-256 checksums for [CLIP ViT-B/32](https://huggingface.co/Xenova/clip-vit-base-patch32) and [all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2). The [sample product imagery](docs/assets.md) is synthetic.
