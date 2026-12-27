# Workspace access and deployment

ResolveIQ serves the web build and API together. Only the sign-in page, static demo assets, session endpoints and a database health check are public. Keep the workspace limited to fictional data. All three roles can read every case and its evidence.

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

## Hosted demo

The [Dockerfile](../Dockerfile) builds Next.js and runs FastAPI as a non-root user. The image excludes local accounts, databases, catalogs and model caches. The default build uses keyword retrieval and routes new image evidence to manual review. Build with `--build-arg INCLUDE_MODELS=1` to download the pinned CLIP and MiniLM models on a host with enough memory for inference. The local demo can load those same models with `uv run python -m server.download`.

For Render, connect the repository as a [Blueprint](https://render.com/docs/blueprint-spec) using [render.yaml](../render.yaml). Supply `RESOLVEIQ_USERS` privately during setup. The web service gets its database URL from the private PostgreSQL service. Review the [free service limits](https://render.com/docs/free) before relying on this for a pitch. Free web instances can sleep and free databases expire after 30 days. Keep a separate backup.

For another Docker host, supply `DATABASE_URL` and `RESOLVEIQ_USERS` at runtime, forward the original Host header through the HTTPS proxy and route traffic to `PORT` (default 8000). Keep `RESOLVEIQ_LOCAL_HTTP` unset for HTTPS. The value `1` is for loopback HTTP development only. Use a dedicated database and fresh accounts for public demos.

Check `/api/health` for HTTP 200, then verify that `/api/workspace` returns 401 when signed out. Test a viewer login and sign out. CI runs the [image smoke test](../tests/smoke.py) against a temporary PostgreSQL service. Set `RESOLVEIQ_TEST_POSTGRES` only on a test database where the test account can create temporary schemas. Never use a live workspace for test runs.
