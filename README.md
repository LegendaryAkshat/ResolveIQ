# ResolveIQ

**[Run a live investigation](https://legendaryakshat.github.io/ResolveIQ/)** · [Watch the narrated walkthrough (2:51)](https://legendaryakshat.github.io/ResolveIQ/resolveiq.mp4) · [Read a sample report](https://legendaryakshat.github.io/ResolveIQ/repair.pdf) · [See the test results](docs/day10-evaluation.md)

A chair arrives with a cracked front leg. Should the retailer collect the whole chair? ResolveIQ checks the complaint, invoice and photos, identifies the part, and looks up warranty coverage and available stock. The agent gets a recommendation, the evidence behind it and a draft reply.

In the example, a leg costs **₹650** and a chair costs **₹6,490**. The ₹5,840 difference is an estimate for one fictional order. Freight, labor and the outcome of a real repair would change the economics.

[![Live claim investigation with a catalog chair and a photo of its split leg](docs/live-investigation.png)](https://legendaryakshat.github.io/ResolveIQ/)

## Try the same claim three ways

Open the [public demo](https://legendaryakshat.github.io/ResolveIQ/) or its [Vercel mirror](https://resolveiq-demo-mu.vercel.app/) without signing in. **Run sample** analyzes the displayed claim in your browser. **Load sample files** fills the form with a different fictional claim on each click. Try all 20 across seven products before the sequence repeats. Each has its own photo, invoice and complaint. Edit the inputs and choose **Run investigation** to test your changes.

| Try this | What to look for |
| --- | --- |
| Run the original claim | Compare the catalog chair with the customer photo. Open the component and coverage checks to see why the front leg qualifies. |
| Change **Simulated stock** to **Original parts unavailable**, then run again | A compatible service leg needs a manager’s approval. |
| Change **Claim order ID** to `ORD-99046` and run again | The invoice still has the original order number. A specialist must check the conflict before an offer can be made. |

**Using your own files** — Select a product, enter the order and complaint, and attach up to three photos. JPEG photos can be up to 8 MB and 32 megapixels. PNG and WebP photos and English invoices have a 4 MB limit. Invoices can be text, images or PDFs of up to three pages. Use separate lines for **Order ID**, **SKU** and **Date** (YYYY-MM-DD). The demo checks against a fictional catalog. Unrecognized items need review.

Files stay on the device. The first photo check downloads about 78 MB of model and decision files, which the browser can cache. OCR and PDF tools load on demand. **Guided examples** skips the photo model and opens four recorded scenarios with reports and simulated approvals. Use [Workspace sign-in](https://legendaryakshat.github.io/ResolveIQ/workspace.html) for saved cases, approvals and stock reservations. It waits for the free Render instance and database to be ready before opening sign-in. The public demo works during that wait.

## What we tested

On [220 held-out phone photos of wood surfaces](docs/surface-evaluation.md), the browser correctly classified 166 as damaged or intact, up from 148. It detected 104 of 138 damaged surfaces. It still confused some scratches and dents, so close calls go to a reviewer with a request for a side-lit photo. The report includes a separate 263-photo replication.

The [photo benchmark](docs/photo-evaluation.md) checks 240 synthetic photos. The browser also runs 620 controlled cases against the workspace rules. The [real-file checks](docs/day10-evaluation.md) cover catalog views, large phone photos and invoice layouts. They measure different things. The project still needs independently labeled customer claims and a timed human comparison.

## What happens when the evidence changes?

Upload up to three distinct product photos in **New case** or **Test lab**. A mismatched product, conflicting defect or weak image prevents a part recommendation. The agent can inspect each view separately. Repeated order and invoice numbers, identical normalized photographs and frequent claims surface as review prompts. A match alone never denies a claim.

In **Insights → Service performance**, compare the last 7 or 30 days with the preceding period. Check which parts were reserved, why claims were referred and which suppliers have delayed requests.

The [Day 9 evaluation](docs/day9-evaluation.md) covers 380 new synthetic cases, including 76 reserved for a separate run. It distinguishes controlled routing tests from model inference and documents the initial misses. Independent human validation remains open.

See the [architecture, investigation graph and API](docs/engineering.md), [deployment and restore guide](docs/deployment.md) and [debugging walkthrough](docs/debugging.md).

## Run locally

Install Python 3.12, [uv](https://docs.astral.sh/uv/) and Node.js 24 or newer. From the repository root, run the following commands.

```sh
uv sync --frozen --python 3.12
uv run python -m server.download
cd web
npm ci
npm run build
cd ..
uv run python -m server.accounts alex manager
RESOLVEIQ_LOCAL_HTTP=1 uv run uvicorn server.main:app --host 127.0.0.1 --port 8099
```

In PowerShell, set `$env:RESOLVEIQ_LOCAL_HTTP = '1'` and run the last command starting at `uv run uvicorn`. Save the password shown once when creating the account. Skip account creation on subsequent runs. Open [ResolveIQ](http://127.0.0.1:8099) and sign in as `alex`. FastAPI serves the static Next.js build and the API from one origin.

[Workspace access and deployment](docs/deployment.md) covers agent, manager and viewer accounts, SQLite import, PostgreSQL 17, Docker and Render.

The optional 180 MB download enables photo analysis and assembly guide search. Invoice extraction works from a fresh checkout after installing the dependencies. The first run creates a local SQLite database with seven fictional cases. Set `RESOLVEIQ_DB` to a fresh path to run an independent demo or set `RESOLVEIQ_SEED=0` before creating a new database to start empty. Existing databases keep their original decisions.

## Test a claim without saving it

Open the [Test lab](http://127.0.0.1:8099/#test-lab) and choose **Run all 8 examples**. Each example checks the recommendation and part against an expected result. The PDF example also checks the item count. **Export results** saves the eight example runs as JSON. The report excludes custom tests and attachments.

| Example | Try this | Expected result |
| --- | --- | --- |
| Missing hardware | Move the report date from 22 to 23 December 2026 | The 14-day window has passed. A specialist reviews the claim. |
| Wrong order | Change the claim order to ORD-61234 | The invoice matches and the desk hardware kit is recommended. |
| Two-item PDF | Run with the attached invoice | Two descriptions are extracted. The missing order SKU prevents approval. |
| Conflicting SKUs | Remove the last SKU line | The conflicting values clear and the remaining SKU matches the desk. |
| Out of stock | Change **Simulated stock** to **Whole products only**, then **No stock available** | A manager can consider exchanging the sofa in the first run. Only sourcing remains in the second. |
| No damage photo | Run without a photo, then select **Cracked leg** and **Whole chair** in turn | With CLIP installed, the results are a photo request, a part recommendation and specialist review, respectively. |

Edit any example and choose **Run test** to try your own fictional complaint, invoice or photo. An uploaded invoice takes precedence over the text. **Reset** restores the selected example. Use **New case** in the inbox only when you want a record saved.

The lab sends each claim to `POST /api/lab/run`. It uses the same invoice reader, photo analysis and investigation graph as a saved case, with the selected reporting date, initial catalogue stock and a local reply template. It never saves a case or reserves a part. These eight synthetic scenarios are regression checks and cannot establish production accuracy.

## Compare a claim photo with the catalog

In **Test lab**, choose a **Photo example** and press **Run test**. Try **Wrong product** to see why a sofa photo triggers review on a chair claim. Compare **Missing bolt** with **Full tray**. The six photo examples are separate from the eight fixed claim tests.

For an imported catalog, choose **Scan invoice**, upload a sample invoice, pick a matched SKU and select **Customer photo → Compare photo**. The lab sends the SKU and image to the local `POST /api/lab/photo` endpoint. This preview does not create a case or reserve stock. Saved cases also show the closest available catalog view. Merchant warranty and stock decisions still require specialist review.

The local defect classifier compares a wider view with a central crop to distinguish breaks, scratches, dents and intact furniture. If it disagrees with the text prompts, the claim goes to a reviewer. See the [photo evaluation and limits](docs/vision.md) and [comparison screenshot](docs/photo-comparison.png).

## Resolve a shortage

Choose **New case → Out of stock → Investigate case**. Sara received a sofa with one missing seat cushion. The original is unavailable. The revised cushion costs ₹2,650 and fits either seat. Replacing the sofa costs ₹28,990. The estimated difference is ₹26,340 for this fictional order.

![Comparing a compatible cushion with sourcing the original](docs/resolution-plan.png)

1. Choose **Compatible part** and **Request manager approval**. Record why the proposed SKU fits. The case enters the manager queue without holding stock.
2. Open **Manager review** from the inbox filter. Sign in as a manager, check the proposal and enter a decision note. **Approve and reserve** takes one revised cushion from inventory. **Return for revision** keeps the claim open and reserves nothing.
3. Open **History** for the reasons, SKU and policy reference. **Inventory** shows the remaining units. **Insights** uses the cost of the item actually reserved.

Managers also confirm supplier receipts and review safety concerns. Select the initials at the top right to check your role or sign out. See the [approval rules and edge cases](docs/resolution-planning.md).

For a repeatable demo without changing the inbox, use **Test lab → Out of stock**. Try the different stock settings and run the test again.

## Follow a delayed part

Choose **Source original → Start sourcing** to create a request for the missing cushion. Copy the supplier inquiry, record an expected date or delay, then use **Priority first** to see which customer needs a follow-up. A manager can record a delivery. The reviewer still checks the claim before reserving stock.

Open **Insights** to see overdue work, approval requests, decision times and estimated savings. Select a day, damaged part or product to inspect the cases behind the count. The [operations walkthrough](docs/operations.md) includes a separate 25-case demo and the service targets used for prioritization.

![Operations dashboard with case activity and the open queue](docs/operations.png)

## Respond to a customer

Open **Ask about case** to check the next action, look up stock or read a cited warranty clause. **Compose** prepares an email or chat reply using the current case. **Conversation** records messages exchanged in your own support channel. Saving a draft never counts as customer contact.

In **Insights**, use **New replies** and **Follow-ups** to see who needs attention. A new message pauses approval until a reviewer records a note. See the [Day 7 walkthrough](docs/communication.md) for a separate 25-case demo with delayed deliveries, reminders and customer replies.

## Trace a recommendation

Open **Test lab → Wrong product → Run test** with local photo analysis enabled. The invoice and warranty window can pass while the photograph blocks approval. Expand **Component identified** to open the exact assembly step, then inspect **§3.1** to see why a specialist is needed.

In **Knowledge base**, select the Aarhus Dining Chair and ask “Do I need a photo for a cracked front leg?” The results link to the warranty clause and the chair’s assembly instructions. See [how evidence is ranked, checked and evaluated](docs/investigations.md).

## Walk through a photo mix-up

With the local photo model installed, choose **New case → Photo mix-up → Investigate case**. Nina reports a split chair leg but attaches a photo of a sofa. The matching invoice alone cannot authorize a replacement.

1. Choose **Request new photo** and confirm the draft. The case moves to Waiting. No message goes out.
2. Choose **Add new photo → Use sample chair photo → Recheck photo**. ResolveIQ checks the new upload against the chair and reruns the investigation using the original invoice and report date.
3. Open either photo to inspect its result. Verify the damaged part and check **History**. Only **Approve replacement** reserves a leg.

![The original sofa photo and corrected chair photo on the same case](docs/photo-follow-up.png)

If a second issue blocks the claim, such as a conflicting invoice or expired coverage, it stays with a specialist. See the [component evaluation and photo checks](docs/component-matching.md).

## Try three more paths

1. Open **Cracked front leg**. Inspect the customer photo beside the catalogue photo. Expand **Within warranty** and **Component identified** to read the source. Approve and open History. One unit of AAR-FL-01 is reserved.
2. Select **New case → Load example → Investigate case**. The hardware kit is missing, so a photo is optional. Try escalating with a note. The stock count stays unchanged.
3. Open **Damaged shelf panel**. The invoice matches but the photo is missing. Prepare a request, then add evidence to the same case. The reporting window is measured from the original report.

For custom cases, use a listed product and fictional order. The invoice reader accepts a UTF-8 text file, an unlocked PDF of up to three pages (including scans), or a clear JPEG, PNG or WebP. Files are limited to 4 MB each. Before saving, the form compares the uploaded order ID, SKU and date with the claim. Missing fields can prompt a request for proof. Conflicting values go to specialist review. Use one label per line with a purchase date appropriate for the test.

```text
Order ID: ORD-48291
SKU: AAR-01
Date: 2026-12-13
```

## Match an invoice to local products

Prepare a UTF-8 CSV with one row per reviewed photo. Repeat a SKU to add another view, in display order. Leave the photo cell empty to identify a model by code alone. Preserve leading zeros in the 12-digit UPC column.

```csv
sku,name,upc,photo
BENCH-482-OAK,Sample bench in oak,012345678901,bench-front.jpg
BENCH-482-OAK,Sample bench in oak,012345678901,bench-side.jpg
BENCH-482-WHT,Sample bench in white,012345678902,
```

Place the CSV and the reviewed photo folder under the ignored `data/` directory. Run the import from the repository root, then restart the API.

```sh
uv run python -m server.import_catalog data/inventory.csv data/photos
```

The importer builds uncropped JPEG previews and replaces the active product list in `data/catalog`. It leaves the originals alone. Use `--output` and the matching `RESOLVEIQ_CATALOG` server environment variable for a separate directory. Keep the app on loopback. All signed-in users share one catalog.

Open **Test lab → Scan invoice** for a read-only check, or attach an invoice to **New case**. The scanner looks for full model numbers and UPCs in the extracted text. It hides images shared by multiple products. Review possible OCR corrections and select the affected item on multi-product invoices. The selected product stays with the case. A specialist checks merchant warranty and stock separately.

## Extract invoice items

In **New case** or **Add evidence**, select a PDF or image under **Invoice**. ResolveIQ previews each detected model number, product description and page locally. After saving, open **View invoice** to see the items again. The predictions never select a catalogue SKU or authorize a claim.

Try the [two-chair sample](web/public/samples/chairs.pdf). The preview should show MX-202 (Green chair) and MX-204 (Blue chair). This invoice omits the order SKU so the claim still needs verification. The same preview is available by sending a multipart `invoice` to `POST /api/invoices/extract`. Saving a case repeats extraction from the file. TXT uploads provide order details and catalog matches without layout-based item pairing.

ResolveIQ reads selectable text directly and renders scanned pages locally with PDFium. On Windows, the English OCR language pack supplies word positions and RapidOCR checks likely codes. RapidOCR handles full pages when Windows OCR is unavailable. Both paths use the same table and field labels. Check OCR results against the original, especially O and 0. Conflicting order IDs across pages leave the order unverified.

The [bundled random forest](server/assets/invoice-items.json) stores numeric decision trees and feature definitions. You can run it against a text PDF without starting the app.

```sh
uv run python -m server.invoice_items web/public/samples/chairs.pdf
```

For training, [the training script](training/train_invoice_items.py) expects a directory or ZIP with annotated invoices, `labels.jsonl` and `annotations.jsonl`. It writes a separate model and metrics to the ignored `.models/invoice-items/` directory. To compare a trained model, pass `--model .models/invoice-items/model.json` to the command above. The training documents stay local.

## Optional photo review and guide search

For a damage claim with a known part, try **Review first photo** after the investigation. SmolVLM reads the photo, the retrieved guide step and the applicable policy on the device. Its first use adds roughly 242 MB of downloads. Check the observation against the original photo. It cannot change a recommendation or send a reply.

The workspace uses a read-only LangChain tool for guide search. See [investigations, search and diagnostics](docs/integrations.md) for the optional PostgreSQL vector index, synthetic LangSmith traces, Tailwind panel and Vercel mirror.

## How a decision is made

- [The LangGraph workflow](server/investigation.py) identifies the issue and checks invoice fields in parallel. Coverage uses the selected clause and purchase date. Stock lookup uses the catalogue part number. Planning waits for both checks.
- [The catalogue](server/catalog.py) holds the sample prices, reporting windows, exclusions and guide text. A compatible part and the applicable checks must agree before the reviewer can approve. Unknowns, mismatches and out-of-stock parts take another path.
- [RapidOCR and PDF extraction](server/invoice.py) read supplied documents. Matching the order and SKU checks consistency. It cannot prove an invoice is authentic.
- [Local CLIP](server/vision.py) ranks evidence descriptions and compares the image with the selected SKU’s reference views. Weak evidence and conflicting photos go to a specialist. A reviewer checks the actual part and cause. Without the model, new uploads need manual review and the seed split uses a labeled fixture.
- [Local retrieval](server/retrieval.py) combines keyword search and optional MiniLM embeddings across warranty clauses and product guides. The [evidence report](server/evidence.py) links each check to its references and explains its confidence. A semantic suggestion is a lead for a specialist. It cannot authorize a reservation.
- [The resolution planner](server/resolutions.py) rechecks the evidence and stock against the proposal. The [case store](server/store.py) checks the case version, prevents duplicate reservations for an order and part, and decrements stock atomically. Before approving an older pending recommendation, it rechecks the complaint and original invoice using the original reporting date. An invalid recommendation must be escalated. History records the decision, notes and draft edits.

The default response writer is a local template. To opt into generated wording, set both `OPENAI_API_KEY` and `RESOLVEIQ_DRAFT_MODEL` in the server environment. The writer sends selected reference excerpts and a draft body to the OpenAI Responses API. This can incur charges. Its output is editable and has no inventory permissions. A timeout leaves the template in place.

## Verification

```sh
uv run ruff check server tests training
uv run ruff format --check server tests training
uv run pytest -q -W error
uv run python -m training.evaluate_claims
uv run python -m training.evaluate_claims --day9
cd web
npm run lint
npm run typecheck
npm run build
npx playwright install chromium
npx playwright test
```

Set `RESOLVEIQ_TEST_POSTGRES` to a dedicated PostgreSQL test URL to exercise both engines. Each integration run uses its own schema. Browser tests use a separate database or schema with temporary accounts. Model-dependent Python tests skip if the corresponding model files are missing. The [debugging walkthrough](docs/debugging.md) explains where to set breakpoints and how to reproduce uncertain cases.

## Scope

This demo supports one workspace with fictional claims. The database stores evidence and simulated stock. Each signed-in user can see all cases. Merchant isolation, external order verification and production integrations remain open work. No message, refund, shipment or external ticket is issued.

Model downloads use pinned revisions and SHA-256 checksums for [CLIP ViT-B/32](https://huggingface.co/Xenova/clip-vit-base-patch32) and [all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2). The [sample product imagery](docs/assets.md) is synthetic.
