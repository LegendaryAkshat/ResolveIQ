# Workspace access and deployment

Share the [public walkthrough](https://legendaryakshat.github.io/ResolveIQ/) for presentations. GitHub Pages serves the walkthrough, photos and reports independently of the [Render workspace](https://resolveiq-cuqw.onrender.com/). The workspace serves the web build and API together. Its sign-in page, sample assets, fixed demo endpoints, session endpoints and database health check are public. Keep the workspace limited to fictional data. All three roles can read every case and its evidence.

## Public investigations

The default page runs on the visitor's device. The [model exporter](../server/browser_model.py) extracts the image encoder from the pinned CLIP model, encodes the fixed prompts and catalog photos, and exports the defect classifier and fictional policy data. The [browser worker](../web/demo/vision-worker.mjs) runs two image passes with ONNX Runtime Web. PDF.js extracts PDF text. Tesseract.js handles printed English invoices and PDF pages without text. All runtime assets come from this site. The app sends no evidence to an API, stores no case and requires no API key.

The first photo check loads roughly 89 MB of weights and 15 MB of WebAssembly. OCR loads separately. Use a recent browser with WebAssembly SIMD and OffscreenCanvas. Processing time and available memory vary. [GitHub Pages usage limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) apply, including a soft monthly bandwidth limit of 100 GB. This is a public hackathon demonstration.

The [browser rules](../web/demo/app/decision.ts) check the selected product and component, invoice fields, date window, visual evidence and fictional stock. They use a subset of the workspace checks. OCR can misread a value, a close-up may obscure the product and a text description may be ambiguous. Review the evidence before acting. Custom uploads do not run the Python workflow or create PDF reports. The signed-in workspace handles those tasks.

### Guided examples

GitHub Actions runs the [exporter](../server/export_demo.py) in a fresh container with networking disabled and no database credentials. It runs the same four fictional cases as the public API and renders each PDF. Next.js includes the recorded evidence in the page. Choices, simulated approvals and timings stay in the browser. Opening the walkthrough never wakes Render. The original Render link can still [sleep after 15 idle minutes](https://render.com/docs/free#spinning-down-on-idle).

In the repository, **Settings → Pages → Source** is set to **GitHub Actions**. Only a successful push to `main` publishes `web/demo/out/ResolveIQ`. A failure leaves the previously published demo in place. No Render token, keep-alive job or database secret is needed.

After the [local setup](../README.md#run-locally), build and test the same site from the repository root.

```sh
uv run python -m server.export_demo web/demo
uv run --group demo python -m server.browser_model web/demo
cd web
npm run build:demo
npx playwright test --config demo/playwright.config.ts
python -m http.server 8118 --bind 127.0.0.1 --directory demo/out
```

Open [the local walkthrough](http://127.0.0.1:8118/ResolveIQ/). To test the published build instead, set `DEMO_SITE_URL` to the GitHub Pages URL including the final slash and rerun the Playwright command.

![Sign-in screen](sign-in.png)

## Accounts

Run the [local setup](../README.md#run-locally) once. Provision each person from a private terminal. For example, a small support team could use the following accounts.

```sh
uv run python -m server.accounts meera agent
uv run python -m server.accounts dev viewer
uv run python -m server.accounts akshat manager
```

The command shows a generated password once. Save it privately. Only the Argon2id hash and role go into the ignored `data/accounts.json` file. Keep that file private too. To reset a password or change a role, run the command with the new role and `--rotate`. Remove an account by deleting its entry from the file. Restart all app instances after updating accounts. On hosted instances replace the private `RESOLVEIQ_USERS` value with the updated JSON and redeploy. Environment configuration takes priority over the local file.

| Role | Permitted work |
| --- | --- |
| Viewer | Read cases, attachments, inventory, policies and insights. Ask the investigation assistant about a case. |
| Agent | All viewer actions, plus test claims, create or update cases, record contact, approve eligible original parts, request alternatives and track suppliers. |
| Manager | All agent actions, plus decide alternative proposals, record deliveries and acknowledge incoming safety concerns. |

![Read-only case history and evidence](viewer.png)

To try the handoff, sign in as an agent and open **New case → Out of stock**. Request a substitute. Sign out from the initials at the top right and sign in as a manager. Review the proposal and open **History** to see both names. Earlier events without a username keep their original history.

Sessions expire after eight hours. Only a digest of each random cookie is stored in the database. Logout revokes the session. A password or role change invalidates older sessions when the new configuration loads. Writes require a same-origin request with the workspace header. Five attempts in a minute trigger a temporary login limit. Usernames outside the account list share one limit.

## PostgreSQL

Use a PostgreSQL URL in `DATABASE_URL`. With no URL, a local process uses the SQLite file at `RESOLVEIQ_DB`. Render requires PostgreSQL. Use a new database for a new workspace. The first startup initializes the schema, opening stock and seven sample claims. Set `RESOLVEIQ_SEED=0` for an empty inbox. On an existing schema, the service account can use read and write grants on the workspace tables and usage on the identity sequence. Schema changes require a database owner or appropriate DDL privileges.

### Import saved cases

1. Stop writes and back up the source. Use a current ResolveIQ SQLite file with all five workspace tables. Launch the earlier version on a copy first if the schema predates supplier receipts.
2. Set `DATABASE_URL` to a **new, empty database** before the first server startup. An initialized inventory counts as existing data. Keep the connection string out of source control and logs.
3. Run `uv run python -m server.migrate data/cases.sqlite3`. To test with fictional claims, first generate a separate source with `uv run python -m training.seed_communication data/sample.sqlite3` and import that file instead.
4. Check the printed row counts for cases, inventory, reservations, previous photos and stock receipts. Start the app with the same URL. Inspect a saved attachment and a decision, then open a new case and check the next ID.

The importer opens the source read-only and copies the rows inside one PostgreSQL transaction. A failed import rolls back. Session data stays behind. To return to the original SQLite snapshot before taking new writes, stop the app, unset the URL and point `RESOLVEIQ_DB` at the source. Later PostgreSQL edits require a separate reconciliation.

### Back up and rehearse a restore

1. Supply the PostgreSQL source through `DATABASE_URL` in a private shell. Choose a new file in an access-controlled directory outside the public web root. Run `uv run python -m server.backup data/rehearsal.sqlite3`. The tool reads a consistent snapshot, checks all five table counts and SQLite integrity, and refuses to overwrite a file.
2. Treat the archive as sensitive. It includes claim text, evidence, inventory, reservations and receipts. Sessions, login attempts and account configuration are excluded. Encrypt the archive before moving it off the machine.
3. In a **separate shell**, point `DATABASE_URL` at a disposable empty PostgreSQL database. Verify the destination before running `uv run python -m server.migrate data/rehearsal.sqlite3`. Compare the counts and inspect a restored case, attachment and stock reservation in isolation.
4. Keep the live service on the original database during a rehearsal. For real recovery, stop writes and reconcile changes since the snapshot before switching. A snapshot alone cannot recover later transactions.

## Hosted demo on Render and Neon

The [Blueprint](../render.yaml) creates one free Docker web service in Singapore. The database is independent of Render's filesystem. This setup uses [Neon's Free plan](https://neon.com/pricing) to avoid the 30-day expiration of a [free Render database](https://render.com/docs/free). Both services can sleep when idle. Open the demo before a presentation and allow time for startup.

1. In Neon, create a PostgreSQL 17 project in Singapore on the Free plan. Use a dedicated database. Copy its direct connection string privately and keep TLS enabled.
2. For the full demo, generate and import the 25 fictional cases using the instructions above **before** starting the service. Use the database owner for this one-time migration. The running service only needs schema usage, table read/write access and usage on the case ID sequence. A fresh database that starts without a prior import gets seven examples instead.
3. Generate separate accounts for the hosted demo. In Render, connect the repository as a [Blueprint](https://render.com/docs/blueprint-spec) and supply the Neon URL as `DATABASE_URL` and the account JSON as `RESOLVEIQ_USERS`. For CLI deployments use [runtime secret files](https://render.com/docs/configure-environment-variables) with those same names. Keep credentials out of the repository. Never expose the Neon URL to the web client.
4. Keep `RESOLVEIQ_LOCAL_HTTP` unset. Render terminates HTTPS and routes traffic to the container's `PORT`. Check `/api/health` for HTTP 200 and confirm that `/api/workspace` returns 401 when signed out. Verify a test case still appears after redeploying.

### Automatic deployments from main

Give the [Render GitHub App](https://github.com/apps/render/installations/new) access to just the repository you deploy. Link the service to its `main` branch and set **Settings → Deploy → Auto-Deploy** to **After CI Checks Pass**. The Blueprint calls this setting `checksPass`. A service created separately through the CLI needs the same setting in Render.

On each push to `main`, [GitHub Actions](../.github/workflows/checks.yml) tests the app and the deployment image. [Render waits for the checks](https://render.com/docs/deploys#integrating-with-ci) before building. Compare the commit in Actions with the **Live** commit in Render's **Deploys** tab. If a passing commit never appears, check the app's repository access and the linked branch first. No deploy hook or Render API key is needed in GitHub.

Keep the web service on Free and the build pipeline on Starter. Check **Billing → Monthly Included Usage** before a demo. Without a payment method, exhausting the [included build minutes](https://render.com/docs/free) pauses new builds until the monthly reset.

### Container and smoke tests

The [Dockerfile](../Dockerfile) builds Next.js and runs FastAPI as a non-root user. It includes two fictional bench SKUs, the public sample assets and checksum-verified CLIP and MiniLM models. Local databases, accounts and imported catalogs stay outside the image. On a small host, `RESOLVEIQ_LOW_MEMORY=1` serializes memory-intensive work and releases native model sessions after each use. A larger instance can set it to `0` to cache sessions for faster responses. A build with `--build-arg INCLUDE_MODELS=0` uses keyword retrieval and routes new photo evidence to manual review.

CI starts the container under a 512 MiB limit and runs the [smoke test](../tests/smoke.py) against an isolated PostgreSQL service. This verifies sign-in, protected routes, real OCR, guide search, photo comparison and sign-out. To check a hosted 25-case demo, set `DEMO_URL`, `DEMO_AGENT` and `DEMO_PASSWORD` privately and run `uv run python tests/smoke.py`. The test leaves cases and stock unchanged. Use `RESOLVEIQ_TEST_POSTGRES` only on a test database where the test account can create temporary schemas.
