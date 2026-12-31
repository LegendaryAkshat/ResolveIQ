# Intelligent Claim Resolution Report (`feature/intelligent-claim-resolution`)

This report documents the isolated improvements developed on `feature/intelligent-claim-resolution` without modifying `main` (`082d4c37dc40703e977a717b8337f135f1845138`), opening pull requests, or changing any live deployment.

> [!NOTE]
> All policy evaluations (`evaluation_claims.csv`, `policy_v2_claims.csv`, `policy_v3_claims.csv`) are **synthetic policy-routing suites**, not human-validated real-world customer claims. Keep synthetic, controlled visual, and real-world metrics strictly separated.

## 1. Architecture: Modular Complaint & Quantity Analysis

Language interpretation is separated from invoice verification, warranty coverage, photo evidence reconciliation, and inventory planning in [`server/complaint_analysis.py`](../server/complaint_analysis.py) (pure Python stdlib only, exported verbatim to the browser Pyodide WASM worker via [`server/browser_rules.py`](../server/browser_rules.py)):

- **`QuantityInfo` & `ComplaintInterpretation`** frozen dataclasses expose structured fields (`issue_type`, `issue_status`, `customer_intent`, `requested_action`, `quantities`, `negation_scope`, `recovery_status`, `policy_bypass`, `safety_flagged`, `ambiguity_reasons`).
- **`normalize_text()` / `split_clauses()`**: normalizes curly quotes, contractions (`it's been`, `don't`, `haven't`, etc.), and splits contrast clauses (`but`, `however`, `though`, `although`).
- **`parse_number()` / `_strip_non_quantity_numbers()` / `analyze_quantities()`**: handles digits, written numbers (`zero`–`twenty`, `pair`, `couple`, `dozen`), fractions (`3/4`, `7 out of 8`), container nouns (`sets`, `pairs`, `packs`, `boxes`), leading and trailing predicates, and ignores furniture sizes (`two-seater`), break idioms (`broken in two`), and order/invoice references (`order TEST-28`, `Order ORD-55412`).
- **`classify_customer_intent()`**: detects replacement requests, explicit refusal/withdrawal, close/cancel requests (respecting negation such as `"don't close this case"`), resolved/already-replaced statements, and refund requests (respecting `"not a refund"` / `"instead of a refund"`).
- **`detect_recovery()`**: distinguishes confirmed empty containers (`"found an empty bag"`, `"found nothing"`) from active/passive recovery (`"found the missing assembly kit"`, `"it's been found"`, `"all hardware bag items are accounted for"`, `"was in the box all along"`).
- **`check_negation_scope()` / `has_part_conflict()`**: allows reassurance about unrelated parts (`"everything else looks fine"`) and spatial landmarks (`"beside the handle"`) while blocking negated targets, verb-vs-noun collisions (`"scuffing covers part of..."`), and conflicting fittings.

## 2. Confirmed Regressions Fixed (Python & Browser WASM)

All 14 newly reported false-replacement and quantity-parity regressions on `cf71b03` now safely return `refer` in both Python (`tests/test_complaint_analysis.py`) and Chromium Pyodide WASM (`web/demo/datasets.spec.ts`):

- Withdrawal & refusal: `"I don't want a replacement."`, `"I no longer need a replacement."`, `"I don't need replacements."`, `"I do not need a replacement."`, `"Please close this case."`
- Recovery & resolution: `"I have them all now."`, `"They were in the box all along."`, `"I already have a replacement."`, `"The problem is now resolved."`, `"It's been found."`, `"I located the missing assembly kit tucked inside the cardboard corner."`
- Quantity & digit/word parity: `"Five shelf pins are missing."` = `"5 shelf pins are missing."` = `refer` (`ELM-HW-02`), `"Only five of six shelf pins are missing."` = `refer`.
- Additional bugs caught during testing:
  - Order IDs inside complaints (`"For my order TEST-28 a washer is missing..."`) were previously misread as quantity `28`.
  - `"Two sets of hinges were not supplied."` previously missed quantity review because `of` blocked the standalone counter.
  - `"Courier dropped the package off without a seat cushion."` previously triggered the accidental-damage rule on `"dropped"`.
  - `"Scuffing covers part of the sofa foot."` previously tripped the `NOL-03` cushion-`covers` conflict pattern.
  - `server/browser_rules.py` export list updated for `RECEIVED_PREDICATE_RE` and `MISSING_DAMAGED_PREDICATE_RE`.

## 3. Evaluation Suites & Overlap Audit

All frozen fixtures use LF-normalized SHA-256 verification and strict input/label isolation (automated mutation tests confirm changing `expected_*` cannot alter predictions).

| Suite | Scenarios | Exact match | Outcome match | False replacements | Unnecessary escalations | Missed referrals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `evaluation_claims.csv` (no EV-033 whitelist) | 240 | 233/240 (97.1%) | 238/240 (99.2%) | 0 | 2 | 0 |
| `policy_v2_claims.csv` (before, `cf71b03`) | 600 | 576/600 (96.0%) | 588/600 (98.0%) | 0 | 12 | 0 |
| `policy_v2_claims.csv` (after) | 600 | 579/600 (96.5%) | 591/600 (98.5%) | 0 | 6 | 0 |
| `policy_v3` **DEV** (before / after) | 400 | 376 (94.0%) → **400/400 (100.0%)** | 380 (95.0%) → **400/400 (100.0%)** | 4 → **0** | 14 → **0** | 6 → **0** |
| `policy_v3` **VAL** (before / after) | 300 | 259 (86.3%) → **294/300 (98.0%)** | 267 (89.0%) → **294/300 (98.0%)** | 6 → **0** | 26 → **6** | 7 → **0** |
| `policy_v3` **HOLDOUT** (untouched, before / after) | 300 | 284 (94.7%) → **288/300 (96.0%)** | 289 (96.3%) → **291/300 (97.0%)** | 0 → **0** | 11 → **9** | 0 → **0** |

`policy_v3_claims.csv` SHA-256 (LF): `28b9bb5f41b530ff573c8dfdb67f619a24d0a610b74572b3a1aacb15e9e3b88c`

- `total=1000` (`400 dev / 300 val / 300 holdout`)
- `distinct_norm_texts=1000` (vs 211 in `policy_v2`)
- `distinct_structures=270`
- `exact_prior_overlap=0` (checked against Day 8, Day 9, `evaluation_claims.csv`, `policy_v2_claims.csv`, Dataset A, and Dataset B)
- `cross_split_exact_overlap=0`
- `policy_v3` holdout misses were **never inspected** during iteration; all fixes were guided strictly by `dev` and `val`.
- The 6 remaining `val` escalations are intentional conservative referrals (`"Have not received any replacement ... so far."` risks duplicate fulfillment; `"Prefer a replacement ... instead of a refund."` omits whether the original part is missing or damaged).

## 4. Frozen Dataset A (`082d4c3`) vs Dataset B (`db7935c`)

Neither frozen dataset was modified. Safety thresholds (`0.72` catalog similarity, `0.75` damage confidence) were NOT lowered.

| Dataset | Engine | Replace | Request | Substitute | Source / Exchange | Specialist Review | Browser/Python Agreement |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dataset A (`082d4c3`) | Python | 2 | 0 | 1 | 2 | 15 | 18/20 (90%) |
| Dataset A (`082d4c3`) | Browser WASM | 1 | 0 | 0 | 2 | 17 | 18/20 (90%) |
| Dataset B (`db7935c`) | Python | 2 | 1 | 1 | 2 | 14 | **20/20 (100%)** |
| Dataset B (`db7935c`) | Browser WASM | 2 | 1 | 1 | 2 | 14 | **20/20 (100%)** |

The only two Dataset A disagreements are borderline INT8 CLIP quantization jitter around the `0.72` product-match threshold:

- `ORD-86302` (`ELM-04`): Python `0.7627` (`replace`) vs Chromium Canvas/INT8 `0.7160` (`refer`).
- `ORD-97403` (`AAR-01`): Python `0.7229` (`refer:substitute`, `AAR-FL-03`) vs Chromium Canvas/INT8 `0.7186` (`refer`).

## 5. Memory, Upload Limits & Asset Budgets

- **Native OS RSS (isolated Windows subprocess, `clean_image()` on a `6400×5000` 32 MP JPEG, `2.17 MB`):**
  - `WorkingSet64`: `51.5 MiB → 53.8 MiB` (`+2.3 MiB` retained)
  - `PeakWorkingSet64`: `113.8 MiB` (`+62.4 MiB` native libjpeg spike; Python `tracemalloc` alone reported only `0.14 MB`)
  - Backend upload cap remains `4 MB` (`32 MP` JPEG via `image.draft("RGB", (2000, 2000))`; `16 MP` PNG/WebP) to stay well within Render's `512 MiB` RAM tier.
- **First photo investigation download budget:** `78,204,178 bytes` (`795,822 bytes` under the `79,000,000`-byte ceiling).

## 6. Remaining Limitations

- **Real wood surface benchmarks (`data/wood/`):** Not present locally. Public Zenodo archives (`DefectAtlas-20` record `21719370`, 4.92 GB; `Coated Wood` record `15679291`, multiple ~1 GB zips) were checked read-only and not downloaded; existing `surfaces.npz` weights remain unchanged.
- **Real-world customer claims:** No independently labeled, fresh customer photo+invoice validation set is committed in this repository; synthetic scores must not be quoted as real-world accuracy.
- **Explicit `resolved`/`withdrawn` outcome enum:** Currently handled safely as `outcome="refer"` with clear explanatory `detail` text rather than introducing a new API/UI outcome enum that could silently close cases without human confirmation.
- **INT8 CLIP borderline jitter:** Dataset A's two `0.716`/`0.719` vs `0.72` discrepancies remain conservative referrals rather than weakening the threshold.

## 7. Reproducible Commands

```bash
# Lint, formatting and Python regression tests
ruff check server tests training web/demo/*.py
ruff format --check server tests training web/demo/*.py
pytest -q -rs -W error

# Policy suites & overlap audit
python -m training.evaluate_fresh_claims
python -m training.evaluate_policy_v2
python -m training.evaluate_policy_v3

# Export browser rules, build demo, and run Playwright WASM checks
python -c "from pathlib import Path; from server.browser_rules import export_rules; export_rules(Path('web/demo'))"
cd web && npm run typecheck && npm run lint && npm run build && npm run build:demo
npx playwright test demo/datasets.spec.ts --config demo/playwright.config.ts
```
