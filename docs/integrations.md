# Investigations, search and diagnostics

## Try a local multimodal review

In the [public demo](https://legendaryakshat.github.io/ResolveIQ/), load the sample files and run an investigation. Expand **References** under **Take a second look**. The sample retrieves the front-leg assembly step and the damage clause (§2.1). Choose **Review first photo** to generate a separate observation using those passages and the first image. This is rule-based retrieval followed by vision-language generation. The model cannot choose a policy, set stock, edit the draft or approve a claim.

The control appears on damage cases with a known part, an applicable clause and a photo, unless a product mismatch is flagged. [Tailwind CSS](../web/demo/app/review.css) is scoped to this panel and omits its global reset. The existing CLIP, Tesseract and Python rules still run without the review.

The [worker](../web/demo/review-worker.mjs) runs [SmolVLM-256M-Instruct](https://huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct/tree/d039ab0d4b9311b617e8ffec1d06c8464364aeb3) through Transformers.js. The first use downloads roughly 242 MB, including model files from Hugging Face and an ONNX runtime from the static site. Each model file has a pinned revision and SHA-256 digest. The cache is best-effort. The worker reads the image locally and sends no claim data to the model host. Expect additional memory use, especially on phones. Cancel the review or skip it on a slow connection. A generated description can be vague, repetitive or wrong. Always check the original photo.

## Search the workspace guides

The authenticated `POST /api/knowledge` endpoint uses a [LangChain tool](../server/knowledge.py) with a Pydantic input schema. It returns up to four assembly or policy passages. Only the server chooses a database. The tool has no action for changing a case or reserving a part.

[Hybrid search](../server/retrieval.py) combines term overlap with MiniLM cosine similarity. Product, reference and decision constraints still apply. PostgreSQL guide search uses pgvector when the complete revision is readable. SQLite, a missing index, a different catalog revision or a query failure use local NumPy. Missing MiniLM weights leave keyword search available. The investigation graph retains its local lookup so it can run offline.

### Build the optional index

Use a database administrator connection to a dedicated PostgreSQL database with the pgvector extension available. Install the pinned models with `uv run python -m server.download` first. Supply the administrator URL only to the indexing process in `RESOLVEIQ_INDEX_DATABASE`. Pass the existing application role to `--reader` when it differs from the owner.

```sh
uv run python -m server.guide_index --reader resolveiq_app
```

The [indexer](../server/guide_index.py) enables `vector` in the public schema, creates `resolveiq_guides` in the current schema and upserts 384-dimensional embeddings of public manual and policy passages. It grants the reader SELECT on that table. It never reads cases or invoices. Keep the owner connection out of the web service and clear the temporary environment variable after use. Run the command again when passages or the encoder change. Old revisions remain available during a rollout.

Check the method returned for a known guide query. With an active index the response says `MiniLM + keywords (pgvector)`. Without it the local model returns `MiniLM + keywords`. CI tests the extension against a disposable PostgreSQL 17 service, including missing rows, stale revisions and repeat installation.

## Inspect synthetic LangSmith traces

```sh
uv run python -m training.trace_demo
```

[The trace runner](../training/trace_demo.py) records four built-in scenarios with the LangSmith SDK. Inspect the local JSON Lines output in `data/demo-traces.jsonl` for route, source and conflict counts, and measured stage timings. A saved photo lookup is labeled separately. These are machine timings, not measured human effort.

Publishing is opt-in. With a signed-in LangSmith CLI profile, use the following command, substituting your own profile name. It sends just the fields in the local export to the private `resolveiq-synthetic` project. Each invocation generates four new runs.

```sh
uv run python -m training.trace_demo --publish --profile resolveiq
```

Alternatively, supply `LANGSMITH_API_KEY` through your secret manager and omit `--profile`. The default local command sends nothing. The workspace graph and guide tool disable automatic tracing around customer inputs. No hosted tracing credential is needed for the application or CI.

## Automatic Vercel deployments

[GitHub Actions](../.github/workflows/checks.yml) publishes the [Vercel mirror](https://resolveiq-demo-mu.vercel.app/) after the tests and Pages deployment succeed on a push to `main`. Pull requests and other branches only build and test. Both publishing jobs check the branch head to skip superseded runs.

The verification job runs `npm run package:vercel` in `web` and saves only the public [Build Output API v3](https://vercel.com/docs/build-output-api/v3/configuration) directory for one day. The deployment job checks the artifact digest and commit, then sends the prebuilt files to `resolveiq-demo` on Hobby. The 100 MB upload budget stays in place. Pages serves the video, optional review runtime binary and workspace entry. The core investigation can run while Render sleeps.

### Access and recovery

The repository variables `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` and `VERCEL_POLICY_ID` are identifiers. Vercel’s [OIDC policy](https://vercel.com/docs/cli/oidc) `resolveiq-main` grants short-lived deployment access to this project. It matches the GitHub issuer, repository name and ID, push event, main ref, workflow path, audience and `vercel-production` environment. Keep these in sync if you rename the repository, workflow or project. No personal token or second Git deployment trigger is needed.

After deployment, the job compares [the production revision](https://resolveiq-demo-mu.vercel.app/ResolveIQ/revision.txt) with the tested commit. For a transient failure, rerun the failed job while the artifact is available. After expiry, rerun the complete workflow on the current `main` commit. To roll back a code change, revert it on `main` and let it pass the same checks.
