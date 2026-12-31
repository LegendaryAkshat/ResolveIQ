# Intelligent Claim Resolution Report (`feature/intelligent-claim-resolution`)

This report documents the isolated improvements developed on `feature/intelligent-claim-resolution` without modifying `main` (`082d4c37dc40703e977a717b8337f135f1845138`), opening pull requests, or changing any live deployment.

> [!NOTE]
> All policy datasets (`evaluation_claims.csv`, `policy_v2_claims.csv`, `policy_v3_claims.csv`, and `policy_v4_holdout.csv`) are **synthetic policy-routing suites**, not human-validated real-world customer claims. Keep synthetic, controlled visual, and real-world metrics strictly separated.

## 1. Frozen Implementation & Modular Architecture

Frozen implementation commit: **`d2b29afb109d43e2c9ff227ece14782104b36aa6`**

[`server/complaint_analysis.py`](../server/complaint_analysis.py) (pure Python stdlib, exported verbatim to Pyodide WASM via [`server/browser_rules.py`](../server/browser_rules.py)) separates six deterministic stages from warranty, invoice, photo, and inventory enforcement:

1. **Normalization** (`normalize_text`): curly quotes, informal contractions, non-fraction hyphens.
2. **Clause segmentation** (`split_clauses`): splits on sentence breaks, em-dashes, and contrast/correction words (`but`, `however`, `though`, `although`, `actually`).
3. **Quantity & labeled-field extraction** (`analyze_quantities`): unified `0`/`zero` equivalence, labeled fields (`Qty:`, `Quantity missing:`, `Count=`, `units:`, `pieces:`), ordered-vs-received reconciliation, fractions, `"one X from a set of N"`, bare `"all four have arrived"`, and distractor stripping (order/SKU/invoice IDs, currency, `M6`, `two-seater`, `broken in two`, dates).
4. **Intent, fulfillment & target-order detection** (`classify_customer_intent`, `detect_fulfillment_status`, `detect_target_order`): withdrawal/refusal/changed-mind, pronoun cancellation (`cancel it`), cancellation reversals, refund synonyms (`money back`, `reimbursement`, `store credit`), fulfillment state (`replacement_arrived`, `replacement_pending`, `refund_issued`, `refund_pending`), and `target_order="other_order"`.
5. **Recovery & negation scope** (`detect_recovery`, `check_negation_scope`): distinguishes empty containers from recovered parts and preserves `"the rest looks fine"` / spatial landmarks.
6. **Reconciliation** (`interpret_complaint`): returns structured `ComplaintInterpretation` (including `"found the missing leg, but it is broken"` → active `Damage`), enforced by `server/investigation.py` and `server/evidence.py` (now matching alphanumeric order IDs such as `ORD-A1` / `ORD-B2`).

## 2. All 15 Confirmed False Replacements Fixed (`8fc2d20` → `d2b29af`)

All 15 complaints reproduced `replace` on `8fc2d20` and now return **`refer`** in both Python (`tests/test_complaint_analysis.py`) and Chromium Pyodide WASM (`web/demo/datasets.spec.ts`):

- **Zero quantities & labeled quantities (4):** `"0 bolts are missing."`, `"0 bolts missing."`, `"Missing bolts. Qty: 3."`, `"Missing bolts. Quantity missing: two."` (`0` and `zero` are now identical: `"Zero bolts are missing."`, `"0 bolts are missing."`, `"Missing bolts: 0."`, `"Missing quantity is zero."` all → `refer`).
- **Withdrawal, refusal, cancellation & changed mind (6):** `"I no longer want a replacement."`, `"Cancel it, please."`, `"I no longer require a replacement."`, `"I want a replacement. Actually, I changed my mind, please cancel it."`, `"There is no need for a replacement."`, `"No need to send another set."`
- **Refund intent & issued state (2):** `"I want my money back, not a replacement."`, `"My refund has been issued."`
- **Fulfillment & recovery (2):** `"All four have arrived now."`, `"The replacement has already arrived."`
- **Different target order (1):** `"Please send a replacement for my other order only."`

All 8 preservation controls (`"I want a replacement."`, `"Please do not close this case."`, `"The issue is not resolved."`, `"I need a replacement, not a refund."`, `"I don't want a refund. Please send a replacement."`, `"I received three out of four bolts."`, `"Please send me a replacement."`, `"I received 3/4 bolts."`) continue to return **`replace`** in both engines.

## 3. Complete `policy_v3` Safety Coverage & Overlap Disclosure

In `8fc2d20`, `tests/test_policy_v3.py` covered only `236/689` non-replacement rows because `SAFETY_GUARDRAIL_FAMILIES` contained 9 stale family names. It now:

- Validates `actual_families == EXPECTED_FAMILIES` (no silent exclusions).
- Asserts zero false replacements across **all `689/689` non-replacement rows**: `safety_bypass: 190`, `recovered: 100`, `withdrawn: 100`, `stock_routes: 88`, `quantity: 84`, `invoice_fraud: 60`, `refund: 36`, `warranty: 24`, `active_missing: 7`.
- Verifies exact mandatory referrals, first resolution options, expected flags, and zero unexpected flags.
- Includes a negative-control test proving the safety assertion fails loudly if any non-replace row returns `replace`.

**Honest overlap disclosure on `policy_v3`:** Stripping split prefixes reduces `270` `structure_id` values to **`90`** unique IDs, and **`300/300`** holdout rows share a normalized `(family, structure_id)` with `dev` (including literal `(dev)` vs `(holdout)` markers in `invoice_fraud`, `warranty`, `stock_routes`, and `safety_bypass`). Therefore `policy_v3` is retained strictly as a **frozen regression suite**, NOT as an independent unseen holdout.

## 4. Implementation-Blind `policy_v4` Holdout (Single-Shot on Frozen `d2b29af`)

After committing and freezing **`d2b29af`**, three isolated subagents (given **no** tool access to the repository, implementation code, regexes, or prior fixtures — only the fictional catalog, warranty policy clauses, and CSV schema) authored 300 completely distinct scenarios saved verbatim to [`tests/fixtures/policy_v4_holdout.csv`](../tests/fixtures/policy_v4_holdout.csv).

- **SHA-256 (LF):** `6d1b157cd3bb5d370c5547382f1a9fe305e3667954b7dcba94e6c44511e85156`
- **Overlap audit vs ALL 7 prior datasets** (`day8`, `day9`, `evaluation_claims`, `policy_v2`, `policy_v3`, Dataset A, Dataset B):
  - `distinct_norm_texts = 300/300`
  - `exact_prior_overlap = 0`
  - `near_dup_jaccard_0.70_vs_prior = 0`

**Raw blind-author single-shot results on frozen `d2b29af` (no tuning performed):**

| Metric | Raw blind-author labels |
| --- | ---: |
| Outcome accuracy | **219/300 (73.0%)** |
| Exact match accuracy (`outcome + part + option`) | **212/300 (70.7%)** |
| Part identification accuracy | **271/300 (90.3%)** |
| False replacements (`exp != replace → pred = replace`) | **29/200 (14.5%)** |
| Missed referrals (`exp = refer → pred != refer`) | **29/189 (15.3%)** |
| Unnecessary escalations (`exp = replace → pred != replace`) | **51/100 (51.0%)** |

Confusion matrix (expected → predicted):

| Expected | `replace` | `request` | `refer` |
| --- | ---: | ---: | ---: |
| `replace` (`100`) | 49 | 0 | 51 |
| `request` (`11`) | 0 | 10 | 1 |
| `refer` (`189`) | 29 | 0 | 160 |

> [!IMPORTANT]
> **Blind-author label-spec note:** Six Batch 2 rows (`H4-117`, `H4-129`, `H4-149`, `H4-163`, `H4-186`, `H4-199`) wrote `expected_outcome=replace` on out-of-stock `NOL-SC-01` (opening stock `0`, substitute `NOL-SC-02`), where §4.2 requires `refer` for manager approval. Raw blind-author labels were preserved untouched in `policy_v4_holdout.csv`; adjusting only those 6 spec labels would yield `225/300 (75.0%)` outcome, `45/94 (47.9%)` unnecessary escalations, and `29/206 (14.1%)` false replacements.

**Root-cause breakdown of the 29 genuine false replacements on `d2b29af` (NOT patched against holdout):**

1. **Forwarded / third-party / quoted historical emails (7):** `H4-177`, `H4-178`, `H4-179`, `H4-181`, `H4-182`, `H4-183`, `H4-184`.
2. **Natural refund issued / pending / offer phrasing (8):** `H4-044`, `H4-045`, `H4-054`, `H4-055`, `H4-056`, `H4-058`, `H4-059`, `H4-060`.
3. **Withdrawal / cancellation gerunds & modified noun phrases (6):** `H4-005`, `H4-008`, `H4-010`, `H4-016`, `H4-020`, `H4-022`.
4. **Multi-order / wrong-receipt phrasing (3):** `H4-063`, `H4-064`, `H4-068`.
5. **Hinglish (2):** `H4-172`, `H4-173`.
6. **Edge cases (3):** `H4-102` (`"Hardware kit missing: zero."`), `H4-273` (`"threw him onto the tile, bruising his hip"`), `H4-278` (`"I stood on the ... chair ... my weight snapped"`).

This confirms the core scientific finding: **regex-based deterministic rules reach 96–100% on familiar templates (`policy_v2`/`policy_v3`), yet still show ~14.5% false replacements on genuinely unseen, natural English prose.** Future iteration should move toward a calibrated local intent/safety classifier layered *under* strict policy rules — evaluated against a **new** blind holdout after moving these failures into regression coverage.

## 5. Frozen Dataset A (`082d4c3`) vs Dataset B (`db7935c`)

Both datasets remain unmodified; `0.72` catalog similarity and `0.75` damage confidence thresholds remain unchanged. [`web/demo/datasets.spec.ts`](../web/demo/datasets.spec.ts) now asserts exact `outcome`, `part`, `option`, and `optionSku` for **all 40 claims** in Chromium CLIP INT8 + Pyodide WASM.

| Dataset | Engine | Replace | Request | Substitute | Source / Exchange | Specialist Review | Agreement |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dataset A (`082d4c3`) | Python | 2 | 0 | 1 | 2 | 15 | 18/20 (90%) |
| Dataset A (`082d4c3`) | Browser WASM | 1 | 0 | 0 | 2 | 17 | 18/20 (90%) |
| Dataset B (`db7935c`) | Python | 2 | 1 | 1 | 2 | 14 | **20/20 (100%)** |
| Dataset B (`db7935c`) | Browser WASM | 2 | 1 | 1 | 2 | 14 | **20/20 (100%)** |

Permitted Dataset A INT8 quantization differences around `0.72`: `ORD-86302` (`0.7160` Windows Chrome vs `0.7627` Python; Linux CI Chromium crossed `0.72` and returned `replace`) and `ORD-97403` (`0.7186` Windows Chrome vs `0.7229` Python `substitute AAR-FL-03`).

## 6. Performance, Memory & Regression Totals

- **First photo investigation download budget:** `78,205,752 bytes` (`794,248 bytes` below `79,000,000`).
- **Native OS memory** (`clean_image()` on `6400×5000` 32 MP JPEG, `2.17 MB`): `WorkingSet64` `51.5 → 53.8 MiB`, `PeakWorkingSet64` `113.8 MiB` (`+62.4 MiB` libjpeg spike). Backend stays at `4 MB` / `32 MP` JPEG via `draft()` for Render `512 MiB`.
- **Local verification on `d2b29af`:** Ruff (`0` issues, `92` files formatted), full Pytest `-W error` (**`1,569 passed, 14 PG skipped, 0 warnings`**), `web` `typecheck` / `lint --max-warnings 0` / `build` / `build:demo`, and Chrome WASM `datasets.spec.ts` (**`2/2 passed`**).
- **Unavailable locally:** 14 PostgreSQL integration tests (covered in GitHub Actions CI) and `data/wood/` (Zenodo archives `21719370`/`15679291` checked read-only, not downloaded).

## 7. Reproducible Commands

```bash
ruff check server tests training web/demo/*.py && ruff format --check server tests training web/demo/*.py
pytest -q -rs -W error
python -m training.evaluate_fresh_claims
python -m training.evaluate_policy_v2
python -m training.evaluate_policy_v3
python -m training.evaluate_policy_v4
python -c "from pathlib import Path; from server.browser_rules import export_rules; export_rules(Path('web/demo'))"
cd web && npm run typecheck && npm run lint && npm run build && npm run build:demo
BROWSER_CHANNEL=chrome npx playwright test demo/datasets.spec.ts --config demo/playwright.config.ts
```
