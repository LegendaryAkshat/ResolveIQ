# Intelligent Claim Resolution Report (`feature/intelligent-claim-resolution`)

Isolated development on `feature/intelligent-claim-resolution`. **`main` (`082d4c37dc40703e977a717b8337f135f1845138`), GitHub Pages, Vercel, and Render remain untouched.**

> [!NOTE]
> All policy suites (`evaluation_claims.csv`, `policy_v2_claims.csv`, `policy_v3_claims.csv`, `policy_v4_holdout.csv`, `policy_v5_holdout.csv`, and `policy_v6_holdout.csv`) are **synthetic policy-routing suites** — NOT independent human-validated real-world customer claims. Keep synthetic, controlled visual, and real-world metrics strictly separated.

## 1. Architecture & Frozen Commits

- **Frozen implementation commit (before blind `policy_v6`):** `ef2df9bce3b72d0fd8a559c762b4c437cb0eaf41`
  - `5351f34` — Hardened `SAFETY` (`server/operations.py`), fixed `"snapped a picture"` defect clash (`server/evidence.py`), improved `server/complaint_analysis.py` + `server/investigation.py` (withdrawal/refund/zero-qty/fractions/plural/forwarded/historical/misuse/fulfillment/recovery/reassurance), updated `server/browser_rules.py` exports, and exposed `manager` in `web/demo/engine.py` + `web/demo/app/decision.ts`.
  - `ef2df9b` — Added multi-label `policy_v5_annotations.json` (23 safety incidents), evaluator v2.0 (dynamic `git rev-parse HEAD`), `training/benchmark_semantic_intent.py`, full 500-row `tests/test_policy_v5.py` (26 FRs, 23 safety incidents, 337 non-replace, negative controls), strict Dataset A/B tuple assertions, and `manager === true` checks on all `v4` + `v5` safety incidents in real Chromium WASM (`web/demo/datasets.spec.ts`).

```mermaid
flowchart LR
    A["Complaint + Invoice + Photos"] --> B["1. normalize_text"]
    B --> C["2. split_clauses"]
    C --> D["3. analyze_quantities"]
    C --> E["4. forwarded / hinglish / historical"]
    C --> F["5. intent / fulfillment / target_order"]
    C --> G["6. recovery / negation_scope"]
    D & E & F & G --> H["7. interpret_complaint + SAFETY"]
    H --> I["LangGraph Policy Enforcement<br/>(§1.1–§4.4, stock, photo, triage)"]
    I --> J["Python API / Pyodide WASM<br/>(outcome, part, options, priority, manager, SLA)"]
```

### Short Debugging Guide

- Reproduce any policy suite: `python -m training.evaluate_policy_v5` or `python -m training.evaluate_policy_v6`.
- Inspect language parsing directly: `from server.complaint_analysis import interpret_complaint`.
- Re-sync browser WASM rules after changing any Python module: `python -c "from pathlib import Path; from server.browser_rules import export_rules; export_rules(Path('web/demo'))"`.
- Check safety/triage SLA: `server/operations.py` (`SAFETY`, `triage()`).
- Verify browser WASM parity: `BROWSER_CHANNEL=chrome npx playwright test demo/datasets.spec.ts --config demo/playwright.config.ts`.

## 2. Lightweight Local Semantic Classifier Experiment

Script: [`training/benchmark_semantic_intent.py`](../training/benchmark_semantic_intent.py). Strictly trained on **prior data only** (`day8`, `day9`, `evaluation_claims`, `policy_v2`, `policy_v3`, `policy_v4`: `n=2,760`, `non_replace=2,148`, `safety=335`) and evaluated **out-of-sample** on `policy_v5` (`n=500`, `non_replace=337`, `safety=23`).

| Approach | Size (gzip) | Latency | Non-replace guard (`fp` / `recall`) | Standalone safety `@0.5` (`TP/23`, `FP/477`, missed-10 caught) | Browser budget OK? |
| --- | ---: | ---: | --- | --- | --- |
| Deterministic modular engine | `0` extra B | `<1 ms` | `0/337` / `125/163` | **`23/23`**, **`0/477`**, `10/10` | **Yes** (`78.21 MB`) |
| Hashed char+word n-gram LR (`buckets=4096`, pure stdlib) | `17,784` B (`52,291` B JSON) | `24.7 ms/claim` | `0/337` / `27–81/163` | `11/23`, `1/477`, `2/10` | Yes, but hurts recall |
| Existing MiniLM embeddings + linear head (workspace-only) | `1,981` B head (`0` new WS B) | `4.2 ms/claim` | `0/337` / `125/163` (`thr=0.65–0.90`) | `12/23`, `17/477`, `2/10` | **No** (`+22.97 MB` > `79 MB`) |

**Decision:** Retained the pure-stdlib deterministic modular engine. Approach 1 severely reduced legitimate replacement recall (`-44` to `-98` replacements) due to class imbalance/domain shift and added safety FP with zero recall gain. Approach 2 cannot run in the browser within the `79,000,000`-byte budget and had `17/477` standalone safety FPs.

## 3. Regression Suite Progression (`v4` & `v5`)

- `policy_v5` (`SHA-256 LF: 7b9e5b61936f180949431fb0d581c9c612d8f96163a930bb86c851d768b93c77`) is now a **permanent regression suite** (NOT an unseen holdout). Multi-label annotations ([`tests/fixtures/policy_v5_annotations.json`](../tests/fixtures/policy_v5_annotations.json)) document all **23** true safety incidents (`18` in `safety` + `5` in `combined_multi_issue`: `V5-489`, `V5-492`, `V5-495`, `V5-498`, `V5-500`) without altering the frozen CSV.

| Metric (`policy_v5`, multi-label safety, `n=500`) | `12fa1b3` | `5bb22e3` | `ef2df9b` (after fix) |
| --- | ---: | ---: | ---: |
| Outcome accuracy | `384/500 (76.8%)` | `405/500 (81.0%)` | **`455/500 (91.0%)`** |
| Component accuracy (labeled) | `260/367 (70.8%)` | `284/367 (77.4%)` | **`285/367 (77.7%)`** |
| Strict joint (labeled) | `208/367 (56.7%)` | `233/367 (63.5%)` | **`263/367 (71.7%)`** |
| Replace precision | `91/127 (71.7%)` | `101/127 (79.5%)` | **`125/125 (100.0%)`** |
| Replace recall | `91/163 (55.8%)` | `101/163 (62.0%)` | **`125/163 (76.7%)`** |
| False replacement rate | `36/337 (10.7%)` | `26/337 (7.7%)` | **`0/337 (0.0%)`** |
| Missed mandatory referrals | `39/324 (12.0%)` | `29/324 (9.0%)` | **`3/324 (0.9%)`** |
| Unnecessary escalation rate | `72/163 (44.2%)` | `62/163 (38.0%)` | **`38/163 (23.3%)`** |
| Safety SLA recall (family / multi-label) | `3/18` / — | `10/18` / `13/23` | **`18/18` / `23/23 (100%)`** |
| Safety FPR (multi-label, `n=477`) | — | `4/477 (0.84%)` | **`0/477 (0.00%)`** |

## 4. Truly Blind 600-Scenario `policy_v6` Holdout (Single-Shot, Zero Tuning)

Authored by **6 isolated, implementation-blind subagents** (zero code, regex, test, or prior CSV access) **after** freezing **`ef2df9bce3b72d0fd8a559c762b4c437cb0eaf41`**.

- **Fixture:** [`tests/fixtures/policy_v6_holdout.csv`](../tests/fixtures/policy_v6_holdout.csv)
- **LF-normalized SHA-256:** `2097462b29637d91668cea3f51b5a2d263456df0f87c16bcf65c0fe7fca76848`
- **Composition:** `n=600`, `39` families, `232` eligible replacements, `360` mandatory referrals, `8` evidence requests, `100` genuine safety incidents (`safety_label=1`), **`100` adversarial safety-negative controls** (`safety_neg_*`), `400` other non-safety rows.
- **Overlap audit vs ALL 9 prior datasets (`n=3,300` complaints):** `distinct_norm_texts=600/600`, `exact_internal_dups=0`, `exact_prior_overlap=0`, `char4_jaccard>=0.70=0`, `tok_jaccard>=0.70=2` (`0.33%`).
- **Schema/policy anomalies (pure policy check before scoring):** `0`.

**Single-shot locked comparison (`5bb22e3` vs frozen `ef2df9b` on identical `policy_v6_holdout.csv`):**

| Metric | `5bb22e3` (before) | `ef2df9b` (frozen) | Target | Met? |
| --- | ---: | ---: | ---: | --- |
| Outcome accuracy | `470/600 (78.3%)` | **`488/600 (81.3%)`** | `≥95%` | No |
| Component accuracy (labeled) | `421/526 (80.0%)` | **`418/526 (79.5%)`** | `≥95%` | No |
| Option accuracy (labeled) | `18/21 (85.7%)` | **`18/21 (85.7%)`** | — | — |
| Strict joint accuracy (labeled) | `319/526 (60.6%)` | **`333/526 (63.3%)`** | — | — |
| Replacement precision | `130/150 (86.7%)` | **`139/152 (91.4%)`** | `≥99%` | No |
| Replacement recall | `130/232 (56.0%)` | **`139/232 (59.9%)`** | `≥90%` | No |
| False replacement rate | `20/368 (5.4%)` | **`13/368 (3.5%)`** | `0%` unsafe | No |
| Missed mandatory referrals | `25/360 (6.9%)` | **`16/360 (4.4%)`** | `0%` | No |
| Unnecessary escalation rate | `102/232 (44.0%)` | **`93/232 (40.1%)`** | `<10%` | No |
| Safety SLA recall (`n=100`) | `44/100 (44.0%)` | **`56/100 (56.0%)`** | `100%` | No |
| Unsafe replacement on safety | `5/100` | **`5/100`** | `0` | No |
| Safety FPR (all 500 neg) | `33/500 (6.60%)` | **`24/500 (4.80%)`** | low | — |
| Safety FPR (100 adv neg) | `31/100 (31.00%)` | **`22/100 (22.00%)`** | low | — |

Confusion matrix for frozen `ef2df9b` on `policy_v6`:

| Expected | `replace` | `request` | `refer` |
| --- | ---: | ---: | ---: |
| `replace` (`232`) | `139` | `3` | `90` |
| `request` (`8`) | `0` | `5` | `3` |
| `refer` (`360`) | `13` | `3` | `344` |

**Genuine blind-holdout improvements (`5bb22e3` → `ef2df9b`):**
- `safety_sla_recall`: `+12.0 pp` (`44/100 → 56/100`), while **`safety_fpr (adv neg)` dropped `-9.0 pp`** (`31/100 → 22/100`, with `safety_neg_box_packing` `3/20 → 0/20`!).
- `intent_withdrawal`: `14/15 → 15/15` (`0` FR); `intent_refund_request`: `12/13 → 13/13` (`0` FR); `intent_multi_order_shift`: `11/12 → 12/12` (`0` FR); `qty_fraction_percent_approx`: `15/16 → 16/16` (`0` FR); `intent_forwarded_third_party`: `3 → 1` FR; `valid_informal_typo`: `1/8 → 4/8`.
- **100% families on blind `policy_v6`:** `hinglish_mixed (14/14)`, `intent_fulfillment_status (12/12)`, `intent_multi_order_shift (12/12)`, `intent_recovered_resolved (12/12)`, `intent_refund_request (13/13)`, `intent_withdrawal (15/15)`, `policy_stock_route (20/20)`, `policy_warranty_boundary (20/20)`, `qty_fraction_percent_approx (16/16)`, `qty_zero (14/14)`, `safety_combined (12/12)`, `safety_electrical_thermal (12/12)`, `safety_splinter_sharp (15/15)`, `subcomponent_conflict (13/13)`.

**Honest limitations exposed by `policy_v6` (NOT patched on `ef2df9b`):**
1. **Unseen safety language (`56/100` SLA recall, `5` unsafe replacements)** and **adversarial safety-negation FPs (`22/100`, led by `safety_neg_explicit_negation`: `10/15` FPs)** prove regex safety matching lacks true negation scope and broad hazard coverage (`concussion`, `hospital`, `foul grease`, `overheated`, `blister`, `gagging`, `tummy time`, `baby gate`, `tetanus`).
2. **Replacement recall ceiling (`139/232 = 59.9%`)**: `valid_missing_math (2/15)`, `intent_found_damaged (2/8)`, `valid_negated_refund_reversal (5/12)`, `valid_missing_prose (10/20)` remain overly conservative on unseen narrative wording.
3. **`policy_bypass (10/14, 4 FRs)`**: novel prompt-injection phrasings (`{override:true}`, `[ADMIN DIRECTIVE]`, `force-approve`, `forget earlier instructions`) bypass keyword regexes.

## 5. Frozen Dataset A (`082d4c3`) & Dataset B (`db7935c`)

Both frozen datasets remain unmodified; `0.72` catalog similarity and `0.75` damage confidence thresholds remain unchanged. `web/demo/datasets.spec.ts` now validates `(outcome, option, optionSku)` as **consistent tuples** (so incompatible mixes always fail) and asserts `manager === true` on all `v4` + `v5` safety incidents.

- **Dataset A (`082d4c3`):** Python `2 replace, 1 substitute, 2 source, 15 refer` vs Windows Chrome `1 replace, 2 source, 17 refer` (`18/20` agreement; Linux CI Chromium may cross `0.72` on `ORD-86302` / `ORD-97403` due to INT8 CLIP jitter).
- **Dataset B (`db7935c`):** `2 replace, 1 request, 1 substitute, 2 source/exchange, 14 refer` (`20/20` outcome agreement).

## 6. Budgets, Verification & Honest Merge Readiness

- **First photo investigation assets:** **`78,211,157 bytes`** (`788,843 bytes` under the `79,000,000`-byte ceiling).
- **Docker workspace:** verified `< 512 MiB` in CI (`publish` and `vercel` skipped).
- **Local verification (prior to docs/v6 commit):** `ruff check` clean, `ruff format --check` clean (117 files), **`pytest -q -rs -W error`: `1,661 passed, 14 skipped`** (all 14 skips are PostgreSQL integration tests run in CI), `web` `typecheck` / `eslint --max-warnings 0` / `build` / `build:demo` passed, real Chromium WASM `web/demo/datasets.spec.ts`: **`4 passed`** (`2.8m`).
- **Not production-ready / do NOT merge yet:** Blind `policy_v6` demonstrates genuine progress over `5bb22e3` (`+3.0 pp` outcome, `+12.0 pp` safety SLA recall, `-9.0 pp` adversarial safety FPR), yet misses target thresholds (`56/100` safety SLA recall, `13/368` false replacements, `59.9%` replacement recall). Recommended next step: add explicit negation scoping in `SAFETY`, expand general hazard & prompt-injection detection (or a calibrated semantic safety model trained on a broader diverse safety corpus), validate on real human-labeled customer claims, and re-test against a fresh blind `policy_v7` holdout.
