# Following one decision through ResolveIQ

## System boundaries

```mermaid
flowchart LR
    UI[Next.js static app] --> API[FastAPI]
    API --> Public[Fixed fictional walkthrough]
    API --> Auth[Workspace session and role]
    Auth --> Files[Invoice reader and photo inspection]
    Files --> Graph[LangGraph investigation]
    Public --> Graph
    Graph --> Local[Catalog, warranty and assembly guide]
    Graph --> Result[Recommendation and references]
    Result --> UI
    Auth --> Review[Human decision and stock checks]
    Review --> DB[(PostgreSQL or SQLite)]
    DB --> Auth
```

The public route resolves only four named examples. It never accepts customer files, opens a case or reserves a unit. The three pictured variations reuse inference on the same fixed chair. No uploaded customer image is cached this way. A labeled fallback is allowed only for the known walkthrough sample. An unavailable model on an uploaded image requires review.

The optional external writer is disabled on the free demo. The local assistant uses questions, case facts and references. A monthly question receives an aggregate computed from approval timestamps in IST, including a count of marked samples. No other case transcript is sent to the assistant.

## Investigation graph

```mermaid
flowchart TD
    Evidence[Text, parsed receipt, photo results and stock snapshot] --> Part[Identify component]
    Evidence --> Proof[Validate invoice]
    Part --> Stock[Check stock]
    Part --> Policy[Check coverage]
    Proof --> Policy
    Proof --> Conflict[Reconcile evidence]
    Part --> Conflict
    Stock --> Plan[Choose permitted routes]
    Policy --> Plan
    Conflict --> Plan
    Plan --> Trace[Build evidence report]
    Trace --> Draft[Prepare editable reply]
```

The nodes are specialized checks implemented in [investigation.py](../server/investigation.py). Several run in parallel. Timings measure individual node execution and can overlap. Invoice extraction and photo inference happen before the graph. The demo distinguishes a saved photo lookup from fresh inference. Historical cases can lack these measurements.

[Photo handling](../server/photos.py) keeps one JPEG in the original format. For two or three angles the server stores normalized JPEGs together in an uncompressed archive in the existing binary column. Only individual images leave the API. An unavailable view, weak evidence, different products or disagreeing visual labels cannot authorize a recommendation. When strong views agree, the weakest supporting score is retained. The low-contrast and soft-edge checks are heuristics.

[Review flags](../server/review.py) compare each case with earlier submissions in the same sample category. Names are normalized for a rolling seven-day frequency check. Matching names can belong to different people. Image comparisons use exact normalized JPEG fingerprints recorded on new uploads. Crops, re-encoding and older records without fingerprints may escape detection. Invoice numbers require an explicit readable label. Flags never reserve inventory or deny a claim. Separate order and part guards run under the reservation lock.

## Storage

```mermaid
erDiagram
    CASES ||--o| RESERVATIONS : reserves
    CASES ||--o{ PREVIOUS_PHOTOS : archives
    CASES ||--o{ STOCK_RECEIPTS : tracks
    INVENTORY ||--o{ STOCK_RECEIPTS : replenished
    CASES {
        int id PK
        text record
        binary photo
        binary invoice
    }
    RESERVATIONS {
        text order_id PK
        text sku PK
        int case_id UK
    }
    INVENTORY {
        text sku PK
        int units
    }
    PREVIOUS_PHOTOS {
        int case_id PK
        int version PK
        binary photo
    }
    STOCK_RECEIPTS {
        text reference PK
        text sku PK
        int case_id
        int quantity
    }
```

These are logical links. The [schema](../server/database.py) defines the constraints. The case record stores versioned findings, history and fulfillment details. A reservation guards the original component while the actual substitute is decremented from inventory. Sessions and login attempts are separate and excluded from [backups](deployment.md#back-up-and-rehearse-a-restore).

## HTTP reference

Use the same origin and send `X-ResolveIQ: workspace` on POST requests. The login response sets an HTTP-only session cookie. The public demo and health check need no credentials. Other case routes require a workspace account. Viewers can read cases and reports, search the knowledge base and ask the assistant. Only managers can approve or decline a substitute proposal and record stock receipts.

| Method and route | Input or result |
| --- | --- |
| GET `/api/health` | Database readiness |
| GET `/api/demo/{scenario}` | One of `repair`, `conflict`, `shortage`, `no-photo` |
| GET `/api/demo/{scenario}/report` | Public fictional PDF |
| POST `/api/auth/login`, `/api/auth/logout` | JSON username and password for login, empty logout |
| GET `/api/auth/session` | Current identity or null |
| GET `/api/workspace?include_operations=true` | Cases, inventory, catalog, deadlines and review flags |
| POST `/api/invoices/extract` | Multipart invoice preview |
| POST `/api/knowledge` | JSON question and optional product |
| POST `/api/lab/run` | Multipart claim fields with a report date and simulated stock mode. No writes |
| POST `/api/lab/photo` | One merchant catalog comparison |
| POST `/api/cases` | Multipart customer, order, product, complaint, optional invoice and up to three repeated photo fields |
| POST `/api/cases/{id}/evidence` | Current version and new multipart evidence |
| POST `/api/cases/{id}/actions` | Versioned review, request, escalation, edit or approval |
| POST `/api/cases/{id}/plan`, `/api/cases/{id}/supplier` | Proposal, stock refresh, sourcing or delivery events |
| POST `/api/cases/{id}/assistant`, `/compose`, `/contact` | Versioned question, reply draft or communication history under the case |
| GET `/api/cases/{id}/files/photo?view=0` | Current zero-based image. Use `files/invoice` for the original receipt |
| GET `/api/cases/{id}/photos/{version}?view=0` | Archived image |
| GET `/api/cases/{id}/report?version=1` | Private PDF for the given current version. Includes claim evidence and decision titles, excludes private conversations and note bodies |

For exact payload shapes see [models.py](../server/models.py) and [routes](../server/main.py). Each file is limited to 4 MB. Images are decoded, oriented and normalized. A stale decision or report version returns 409. Refresh before retrying. A database interruption can return 503. Check the saved case first because the last write may already have committed. Automatic retries are unsafe for stock changes.

## Rehearsal

Open [the demo](https://legendaryakshat.github.io/ResolveIQ/) and choose **Guided examples**. Open a reference, review the estimated price difference and download the PDF. Select the invoice conflict, missing image and out-of-stock example in turn. In the shortage example, compare the reply before and after simulated approval. All examples are fictional. See [the test results](day9-evaluation.md) for known limits.
