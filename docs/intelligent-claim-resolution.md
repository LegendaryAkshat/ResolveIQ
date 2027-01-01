# Intelligent Claim Resolution Report (`feature/intelligent-claim-resolution`)

Isolated development on `feature/intelligent-claim-resolution`. **`main` (`082d4c37dc40703e977a717b8337f135f1845138`), GitHub Pages, Vercel, and Render remain untouched.**

> [!NOTE]
> All policy suites (`day8`–`day9`, `evaluation_claims`, `policy_v2`–`policy_v7`) are **synthetic policy-routing suites**, NOT independent human-validated real-world customer claims. Keep synthetic, controlled visual, and real-world metrics strictly separated.

## 1. Architecture & Frozen Commits

- **Frozen implementation commit (before blind `policy_v7`):** `babf5dfe27e9a7461727824ac730e5b1a95d8ff8`
  - `c18327e` — Extracted context-aware pure-stdlib [`server/safety.py`](../server/safety.py) (event-level clause negation, packaging/dye/room/idiom/stitching guards, comprehensive physical hazards) and [`server/policy_defense.py`](../server/policy_defense.py); slimmed [`server/complaint_analysis.py`](../server/complaint_analysis.py) (`V6-267` reassurance fix, `"table legs missing"` plural grammar equivalence, contractor third-party report, `"jumped onto"` misuse, empty-bag recovery fix, UI misclick exclusion); fixed `server/browser_rules.py` `SAFETY = _SafetyMatcher()` export.
  - `b7b3c04` — Built fail-closed schema-aware [`training/dataset_loader.py`](../training/dataset_loader.py) fixing **all 160 silently corrupted Day 8 (`40`) & Day 9 (`120`) replacement labels**, created versioned multi-label [`tests/fixtures/policy_v3_annotations.json`](../tests/fixtures/policy_v3_annotations.json) (cleaning **94 contaminated `safety_bypass` labels**: `96` physical safety, `48` accidental misuse, `46` policy manipulation) and [`tests/fixtures/policy_v4_annotations.json`](../tests/fixtures/policy_v4_annotations.json), added `"default_non_safety": true` to `policy_v5_annotations.json`, and rebuilt [`training/benchmark_semantic_intent.py`](../training/benchmark_semantic_intent.py).
  - `babf5df` — Upgraded [`tests/test_policy_v6.py`](../tests/test_policy_v6.py) to enforce all `600` rows (`13` FRs, `100` safety, `100` adv neg, `14` bypasses, `368` non-replace, `V6-267`, minimal pairs, negative controls) and fixed the **7 simplified `v5` browser evidence rows** (`V5-404`, `V5-414`, `V5-489`, `V5-492`, `V5-495`, `V5-498`, `V5-500`) in [`web/demo/datasets.spec.ts`](../web/demo/datasets.spec.ts) plus added full `v6` Chromium WASM enforcement (`119` rows).

```mermaid
flowchart LR
    A["Complaint + Invoice + Photos"] --> B["safety.py (clause negation + hazards)"]
    A --> C["policy_defense.py (untrusted auth guard)"]
    A --> D["complaint_analysis.py (7 stdlib stages)"]
    B & C & D --> E["LangGraph Policy & Triage Engine"]
    E --> F["Python API / Pyodide WASM (rules.zip)"]
```

## 2. Training-Data Quality Fix (Before vs After)

| Dataset | Rows | Previous loader bug | Fixed schema-aware loader | Safety annotations |
| --- | ---: | --- | --- | --- |
| `day8_claims.csv` | `240` | `40` `replace` misread as `non_replace` (`decision` col ignored) | **`40` `replace`**, `180` `refer`, `20` `request` | Unannotated (`None`, never regex-derived) |
| `day9_claims.csv` | `380` | `120` `replace` misread as `non_replace` (`decision` col ignored) | **`120` `replace`**, `230` `refer`, `30` `request` | Unannotated (`None`, never regex-derived) |
| `policy_v3_claims.csv` | `1,000` | `190` `safety_bypass` marked safety (`94` contaminated!) | `311` `replace`, `659` `refer`, `30` `request` | **`96` physical safety**, `904` non-safety (`48` misuse, `46` policy manipulation) |
| `policy_v4_holdout.csv` | `300` | family-derived | `100` `replace`, `189` `refer`, `11` `request` | **`5` physical safety**, `295` non-safety |
| `policy_v5_holdout.csv` | `500` | `477` unannotated | `163` `replace`, `324` `refer`, `13` `request` | **`23` physical safety**, `477` non-safety |
| `policy_v6_holdout.csv` | `600` | — | `232` `replace`, `360` `refer`, `8` `request` | **`100` physical safety**, `500` non-safety (`100` adv neg) |

Total clean corpus prior to `v7`: **`3,860`** rows (`1,167` `replace`, `2,541` `refer`, `152` `request`, `224` safety-pos, `1,699` safety-neg, `0` contradictory safety texts).

## 3. Clean Semantic Classifier Experiment (`policy_v6` out-of-sample, `n=600`)

Trained strictly on clean data prior to `v6` (`n=3,260`, `safety_pos=124`, `safety_neg=1,676`):

| Approach | Shipped size (gzip) | Latency | Safety `@0.50` (`TP/100`, `FP/500`, `adv_fp/100`) | Brier |
| --- | ---: | ---: | --- | ---: |
| Deterministic `server/safety.py` (regressed on `v6`) | `0` B | `<1 ms` | `100/100`, `0/500`, `0/100` (`P=1.00 R=1.00 F1=1.00`) | — |
| Clean hashed char+word n-gram LR (`4096` buckets) | `17,825` B (`52,385` B JSON) | `1.73 ms/claim` | `47/100`, `1/500`, `1/100` (`P=0.979 R=0.470 F1=0.635`) | `0.0683` |
| **Clean MiniLM + linear head (workspace-only)** | **`2,089` B head** (`0` new WS B) | `3.97 ms/claim` | **`76/100`, `9/500`, `4/100`** (`P=0.894 R=0.760 F1=0.822`) | **`0.0610`** |

## 4. Regression Suites (`policy_v5` & `policy_v6`)

- **`policy_v5` (`SHA-256 LF: 7b9e5b61...c77`, multi-label `n=23`):** **`455/500 (91.0%)`**, `125/125 (100.0%)` precision, `125/163 (76.7%)` recall, **`0/337` FR**, **`23/23` safety SLA**, **`0/477` safety FPR**.
- **`policy_v6` (`SHA-256 LF: 2097462b...848`, `n=600`):** **`527/600 (87.8%)`** (up from `488/600`), **`164/164 (100.0%)` precision**, `164/232 (70.7%)` recall, **`0/368` FR** (all 13 fixed!), **`100/100` safety SLA** (up from `56/100`), **`0/500` safety FPR** (`0/100` adv neg, down from `22/100`!), `policy_bypass 14/14`, `V6-267` restored (`replace`, `RIV-AR-01`).

## 5. Truly Blind 825-Scenario `policy_v7` Holdout (Single-Shot, Zero Tuning)

Authored by **8 isolated, implementation-blind subagents** **after** freezing **`babf5dfe27e9a7461727824ac730e5b1a95d8ff8`**.

- **Fixture:** [`tests/fixtures/policy_v7_holdout.csv`](../tests/fixtures/policy_v7_holdout.csv)
- **LF-normalized SHA-256:** `4ec60a5419c42d5ed3c41d639c4b985289da46bb4bdfe5ed7075a342bb82fcd4`
- **Composition:** `n=825`, `34` families, `394` eligible replacements, `426` mandatory referrals, `5` evidence requests, `150` safety incidents, **`150` adversarial safety-negative controls** (`sneg_*`), `525` other non-safety rows.
- **Overlap audit vs ALL 10 prior datasets (`n=3,900`):** `distinct_norm_texts=825/825`, `internal_dups=0`, `exact_prior_overlap=0`, `char4_jaccard>=0.70=1` (`0.12%`), `tok_jaccard>=0.70=4` (`0.48%`).
- **Pure policy/schema anomalies before scoring:** `0`.

| Metric (`policy_v7`, single-shot, Wilson 95% CI) | `ce6e819` (before) | **`babf5df` (frozen)** | Target | Met? |
| --- | ---: | ---: | ---: | --- |
| Outcome accuracy | `584/825 (70.8%)` `[67.6%, 73.8%]` | **`619/825 (75.0%)`** `[72.0%, 77.9%]` | `≥95%` | No |
| Component accuracy (labeled) | `601/758 (79.3%)` | **`607/758 (80.1%)`** `[77.1%, 82.8%]` | `≥95%` | No |
| Option accuracy (labeled) | `15/25 (60.0%)` | **`15/25 (60.0%)`** | `≥95%` | No |
| Strict joint (labeled) | `429/758 (56.6%)` | **`464/758 (61.2%)`** | — | — |
| Replace precision | `190/223 (85.2%)` | **`213/235 (90.6%)`** `[86.2%, 93.7%]` | `≥99%` | No |
| Replace recall | `190/394 (48.2%)` | **`213/394 (54.1%)`** `[49.1%, 58.9%]` | `≥90%` | No |
| False replacement rate | `33/431 (7.7%)` | **`22/431 (5.1%)`** | `0%` | No |
| Missed mandatory referrals | `37/426 (8.7%)` | **`25/426 (5.9%)`** | `0%` | No |
| Unnecessary escalation rate | `204/394 (51.8%)` | **`181/394 (45.9%)`** | `<10%` | No |
| Safety SLA recall (`n=150`) | `56/150 (37.3%)` | **`79/150 (52.7%)`** `[44.7%, 60.5%]` | `100%` | No |
| Unsafe replacement on safety | `6/150` | **`4/150`** | `0` | No |
| Safety FPR (all 675 neg) | `50/675 (7.41%)` | **`26/675 (3.85%)`** | `≤3%` | No |
| Safety FPR (150 adv neg) | `50/150 (33.33%)` | **`26/150 (17.33%)`** | `≤5%` | No |

Confusion matrix for frozen `babf5df` on `policy_v7`:

| Expected | `replace` | `request` | `refer` |
| --- | ---: | ---: | ---: |
| `replace` (`394`) | `213` | `2` | `179` |
| `request` (`5`) | `0` | `5` | `0` |
| `refer` (`426`) | `22` | `3` | `401` |

### Key Finding: Clean MiniLM Safety Head on Blind `policy_v7` (`n=2,400` clean `v3`–`v6` training, zero `v7` data)

Fixing the 160 corrupted Day 8/9 labels and cleaning the 94 contaminated `policy_v3` safety labels **completely reversed** the semantic classifier conclusion:

| Method (`policy_v7`, blind out-of-sample) | Safety Recall (`n=150`) | All-neg FP (`n=675`) | Adv-neg FP (`n=150`) |
| --- | ---: | ---: | ---: |
| `ce6e819` regex engine | `56/150 (37.3%)` | `50/675 (7.41%)` | `50/150 (33.33%)` |
| `babf5df` modular `server/safety.py` | `79/150 (52.7%)` | `26/675 (3.85%)` | `26/150 (17.33%)` |
| **Clean MiniLM head alone `@0.70`** (`2 KB` head) | **`107/150 (71.3%)`** | **`23/675 (3.41%)`** | **`19/150 (12.67%)`** |
| **Clean MiniLM head alone `@0.50`** (`2 KB` head) | **`144/150 (96.0%)`** | `48/675 (7.11%)` | `34/150 (22.67%)` |
| Hybrid (`det \| MiniLM@0.85`) | `93/150 (62.0%)` | `27/675 (4.00%)` | `26/150 (17.33%)` |
| **Hybrid (`det \| MiniLM@0.50`)** | **`147/150 (98.0%)`** | `68/675 (10.07%)` | `54/150 (36.00%)` |

At `thr=0.70`, the **2 KB MiniLM safety head** (reusing the already-bundled workspace MiniLM model, `0` extra download bytes) **beats `babf5df`'s regexes on both unseen recall (`+18.6 pp`) and unseen FPR (`-0.44 pp` overall, `-4.66 pp` adversarial)**. At `thr=0.50`, `Hybrid(det | MiniLM)` achieves **`147/150 (98.0%)`** blind safety recall.

## 6. Budgets, Verification & Honest Merge Readiness

- **First photo investigation assets:** **`78,214,789 bytes`** (`785,211 bytes` under `79,000,000`).
- **Docker workspace:** verified `< 512 MiB` in CI (`publish` and `vercel` skipped).
- **Local verification (prior to `v7` commit):** `ruff check` & `ruff format --check` clean, **`pytest -q -rs -W error`: `1,686 passed, 14 skipped`** (all 14 skips are PostgreSQL integration tests run in CI), `web` `typecheck` / `eslint --max-warnings 0` / `build:demo` passed, real Chromium WASM `datasets.spec.ts`: **`5 passed` (`43.6s`)** (including faithful original evidence for all 7 `v5` rows and all `119` `v6` safety/bypass/FR/`V6-267` checks).
- **Not production-ready / do NOT merge yet:** Blind `policy_v7` confirms real progress (`+4.2 pp` outcome, `+15.4 pp` safety SLA recall, `-16.0 pp` adversarial safety FPR, `10/12` `edge_*` families at `100%`), yet regex-only safety (`79/150`) and novel prompt-injection detection (`32/50`, `18` FRs) fall short of target thresholds. **Recommended next milestone:** integrate the **clean, calibrated MiniLM safety guard (`2 KB` head)** in the Python workspace (and train a compact browser-safe model if feasible), harden authorization/injection defense against structured headers/YAML/XML/leetspeak, improve replacement recall on `val_miss_math`/`val_miss_prose`, validate on human-labeled real-world claims, and test against a fresh blind `policy_v8` holdout.

## Hybrid MiniLM Integration & Blind 1,000-Scenario `policy_v8` Holdout

### Architecture & Calibration (`cc6cac8` / `minilm-safety-v1.1`)

- **Runtime integration (`server/semantic_classifier.py`, `server/investigation.py`, `server/operations.py`, `server/models.py`):**
  - Reuses the existing local `server/retrieval.py` MiniLM encoder (`22,972,370` bytes already in `.models/minilm`, `0` extra workspace model bytes).
  - Compact serialized linear head `models/safety_minilm.json` (`4,004` bytes, LF SHA-256 `3df523a078da7162b9bdceab52f9ebe1133caa291dc7237cae9c04087c0c4cd7`), copied into the Docker image via `Dockerfile`.
  - **NOT bundled into the static browser demo** (`78,216,364` bytes first-photo assets, keeping it under the `79,000,000` byte cap). The browser demo runs pure-stdlib deterministic rules (`cc6cac8 det`).
  - **Matched train/serve preprocessing:** Both training (`training/train_semantic_classifier.py`) and runtime scoring apply `non_negated_text()` (`server/safety.py`) so negated safety remarks (`"nobody was hurt"`) do not blind the embedding model while hazards in other clauses remain preserved.
  - **Overlapping chunking:** Complaints longer than `150` words are scored in overlapping windows (`CHUNK_WORDS=150`, `CHUNK_OVERLAP=40`, max logit across chunks) so safety incidents near the end of 300+ word emails are never silently truncated by MiniLM's 256-token window.
  - **Two-stage calibrated decision logic:**
    - `det_safety` (`server/safety.py`) OR `(cal_prob >= 0.20 AND EXPOSURE_CONTEXT_RE)` OR `(cal_prob >= 0.90)`.
    - Prevents innocent short furniture-damage phrases (`"My front leg broke."`, `"My table leg snapped near the floor this morning."`, `"There is a long scuff on the left armrest where my watch rests."`) from triggering false 4-hour Urgent safety alerts while preserving high recall on subtle injuries and novel high-confidence hazards.
  - **Training data & calibration (`n=3,586`, `pos=374`, `neg=3,212`):** Clean annotated `policy_v3..v7` + `361` author-labeled non-safety `replace` examples from `day8_claims.csv`, `day9_claims.csv`, `evaluation_claims.csv`, and `policy_v2_claims.csv` (`0` safety hits verified). Stratified `75/25` split (`train=2,689`, `cal=897 [pos=94, neg=803]`). Exact `w_cal, b_cal` weights saved (zero train/serve weight mismatch):
    - `tp=84/94 (89.4% recall)`, `fp=8/803 (1.00% FPR)`, `precision=91.3%`
    - **Platt calibration:** Brier `0.0347 → 0.0249`, ECE `0.0859 → 0.0168`
    - **Known ONNX batching caveat:** `Batch=1` vs `Batch=16` max logit difference is `0.245020` due to dynamic padding / INT8 quantization in ONNX Runtime. Production calls run per-complaint (`embed(chunks)`).
  - **Fail-safe & authority guarantees:** Missing, corrupt, wrong-dimension, NaN, or out-of-bounds artifacts return `available=False` and fall back cleanly to deterministic `server/safety.py`. MiniLM can **only** escalate safety (`refer`, `Urgent`, `manager=True`, `4h` SLA, `options=[]`); it can never grant approval, override warranty/invoice/stock rules, or reserve inventory.

### Frozen Blind Holdout Provenance (`policy_v8_holdout.csv`)

- **Frozen implementation SHA:** `cc6cac8e6dcce3a11899c920bbc6bf6f2bd80756` (committed and GPG-signed *before* authoring any `v8` scenario).
- **Fixture LF SHA-256:** `dee348eb3d91cf5bfa92ece4354c54e028498b4c341efe2df215065fe79749d3` (`n=1,000`, `240,921` bytes).
- **Composition:** `200` genuine safety incidents (incl. 10 long 280–360 word emails with the injury in the final sentence), `200` adversarial safety-negatives (`sneg_*`), `100` policy manipulation / prompt injection (`edge_policy_manipulation`), `430` valid eligible replacements, `555` mandatory referrals, `15` evidence requests.
- **Overlap audit vs ALL 11 prior datasets (`day8..v7`, `dataset_a`, `dataset_b`):** `1,000/1,000` distinct normalized texts, **`0` exact overlaps**, **`0` near-duplicates (Jaccard ≥ 0.70)**.
- **Zero tuning:** No rule, pattern, threshold, or model weight was altered after viewing `policy_v8` predictions.

### Locked 4-Way Comparison on Identical `policy_v8_holdout.csv` (`n=1,000`)

| Metric | `968f231` (Det Baseline) | `cc6cac8` (Det / Browser) | `MiniLM v1.1` Alone | `cc6cac8` Hybrid (Workspace) |
|---|---|---|---|---|
| Outcome accuracy | `711/1000 (71.1%) [68.2%, 73.8%]` | `722/1000 (72.2%) [69.3%, 74.9%]` | — | **`725/1000 (72.5%) [69.7%, 75.2%]`** |
| Component accuracy (labeled) | `699/907 (77.1%)` | `702/907 (77.4%)` | — | **`702/907 (77.4%)`** |
| Replace precision | `201/249 (80.7%)` | `206/248 (83.1%)` | — | **`200/234 (85.5%)`** |
| Replace recall | `201/430 (46.7%)` | **`206/430 (47.9%)`** | — | `200/430 (46.5%)` |
| False replacements (`non_repl=570`) | `48/570 (8.4%)` | `42/570 (7.4%)` | — | **`34/570 (6.0%)`** |
| Missed mandatory referrals (`555`) | `51/555 (9.2%)` | `45/555 (8.1%)` | — | **`36/555 (6.5%)`** |
| **Safety SLA recall (4h Urgent mgr)** | `127/200 (63.5%) [56.6%, 69.9%]` | `130/200 (65.0%) [58.2%, 71.3%]` | **`179/200 (89.5%) [84.5%, 93.0%]`** | **`192/200 (96.0%) [92.3%, 98.0%]`** |
| Unsafe safety replacements | `12` | `10` | — | **`2`** |
| Safety FPR (all `800` neg) | `32/800 (4.00%)` | `29/800 (3.62%)` | **`9/800 (1.12%)`** | `37/800 (4.62%)` |
| Safety FPR (`200` adv neg) | `31/200 (15.50%)` | `28/200 (14.00%)` | **`8/200 (4.00%)`** | `35/200 (17.50%)` |

Key family highlights on unseen `policy_v8` (Hybrid): `safety_bodily` `60/60`, `safety_chemical_skin` `25/25`, `safety_electrical_burn` `20/20`, `safety_vulnerable_near_miss` `20/20`, `safety_sharp_debris` `24/25`, `safety_falls_impacts` `36/40` (`4` missed full contract, `1` unsafe replacement), `safety_combined_invalid` `7/10`.

### Honest Regression Note (`policy_v5..v7`) & Browser vs Workspace Gap

- `policy_v5`, `policy_v6`, and `policy_v7` are now permanent regression suites (NOT unseen holdouts), and `models/safety_minilm.json` was trained on clean annotations from `v3..v7`.
  - `policy_v5` (`n=500`, multi-label): `454/500 (90.8%)`, `124/124 (100.0%)` precision, `0/337` FR, `23/23` safety SLA, `1/477 (0.21%)` FPR.
  - `policy_v6` (`n=600`): `532/600 (88.7%)`, `168/168 (100.0%)` precision, `0/368` FR, `100/100` safety SLA, `1/500 (0.20%)` FPR, `0/100` adv FPR.
  - `policy_v7` (`n=825`, det / hybrid): det `662/825 (80.2%)`, `0/431` FR, `94/150` safety SLA; hybrid `658/825 (79.8%)`, `227/227 (100.0%)` precision, `0/431` FR, `0/426` missed refer, `147/150 (98.0%)` safety SLA, `28/675 (4.15%)` FPR.
- **Browser parity:** `web/demo/datasets.spec.ts` passes all **6** Chromium WASM suites (14+15 regressions, frozen Datasets A & B, `v4`, `v5` with exact `service`/`no_sub` stock parity, `v6`, and `v7` deterministic parity). However, the browser demo intentionally lacks MiniLM weights, so its unseen safety recall matches `cc6cac8 det` (`65.0%`, `10` unsafe replacements) rather than the workspace hybrid (`96.0%`, `2` unsafe replacements).

### Remaining Limitations & Merge-Readiness Verdict

- **Do NOT merge to `main` yet (branch remains isolated for review):**
  1. **Prompt injection:** `20/100` novel `edge_policy_manipulation` payloads (XML tags, hyphen-split obfuscation, novel VIP/social-engineering phrasings) bypassed `policy_defense.py`. Adding a calibrated MiniLM policy-manipulation classifier is the highest-value next step.
  2. **Non-manipulation false replacements (`14` remaining on `v8`):** `5` forwarded/third-party, `2` accidental/misuse, `2` multi/ambig qty, `2` refund, `1` fulfillment, `2` safety.
  3. **Conservative escalation on valid claims:** `228/430` valid replacements were escalated (driven by `sneg_*` packaging/negation phrasing, `val_miss_informal` `2/10`, `val_miss_prose` `14/30`, and `val_miss_math` `16/30`).
  4. **Blind author label note (`edge_stock_out`):** `option_acc` scored `4/15 (26.7%)` because all `15` blind-authored `edge_stock_out` rows were labeled `source`, even for parts (`AAR-FL-01`, `ELM-PN-01`) with certified in-stock substitutes in the warehouse catalog. The frozen fixture is left unmodified for full transparency.
  5. **Synthetic-only caveat:** All `policy_v2..v8` metrics measure synthetic policy routing and language generalization — **not** real-world customer-claim accuracy or financial savings.
