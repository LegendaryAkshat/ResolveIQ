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

## Policy v9 Iteration (`fc49987`, `d99c3b4` → Blind 1,500-Scenario `policy_v9_holdout.csv`)

### Four Confirmed Post-`cf3bd2b` Bugs Fixed (`fc49987`)
1. **Bug 1 — Customer follow-up safety gap:** Added unified `server/safety_service.py` shared by `server/communication.py`, `server/operations.py`, `server/store.py`, `server/resolutions.py`, and `server/sourcing.py`. Incoming replies now run deterministic + MiniLM safety detection, record `safety_source`/`safety_history`, clamp the active SLA deadline `due` to 4 hours from the incoming safety report (preserving earlier deadlines and keeping `target` as the original SLA), require manager acknowledgement, and block ordinary agent ack, approval, sourcing, and plan proposals even after acknowledgement.
2. **Bug 2 — Evaluation inventory mismatch (`NOL-SC-01`):** Added schema-aware `training/inventory_fixtures.py` (`build_inventory`) reading strictly `sku`, `stock`, and optional `stock_sku` (never `expected_*`/`safety_label`/`family`), fixing the `37` eligible `NOL-SC-01` `in_stock` rows in `policy_v8` while keeping `server/catalog.py`'s `service_stock()` intact for the live warehouse demo.
3. **Bug 3 — MiniLM tokenizer truncation:** Replaced word-based chunking with exact tokenizer-aware offset slicing in `server/retrieval.py` (`raw_tokenizer()`) and `server/semantic_classifier.py` (`<= 256` tokens incl. `[CLS]`/`[SEP]`, `48`-token overlap). On a 150-SKU stress string, chunk count rose from `2` truncated chunks (`2,685` tokens in chunk 0) to `13` verified `<=256`-token chunks covering the trailing hazard.
4. **Bug 4 — Mandatory real-MiniLM CI verification:** Added `server/verify_semantic.py` executed inside the built Docker image in `.github/workflows/checks.yml` (`--network none`), loading real MiniLM weights, verifying artifact validation, tokenizer chunking, a semantic-only injury probe (`p=0.9856`, `chunks=13`), follow-up safety blocking, and fail-safe corrupt/missing artifact fallback.

### General Improvements & MiniLM Safety v1.2 (`d99c3b4`)
- Stripped catalog SKU prefixes (`ELM-04`, `SOL-07`, etc.) in `complaint_analysis._strip_non_quantity_numbers()` so `"SOL-07 table leg"` is no longer misread as `7 table legs`.
- Improved `complaint_analysis.py` (`pair_patterns`, packaging-damage exclusions, `undamaged` request guard, `NEGATED_PART_VERB_RE` carton exemption, plural reassurance masking, `nothing dropped`), `investigation.py` (`_filter_reassured_matches`, informal `reported_missing`), `safety.py` (per-clause negated `sharp edges`/`chemical fumes`/`collapsed`, body-part & impact coverage), and `policy_defense.py` (dehyphenation, structured directives, natural-language overrides).
- Recalibrated `models/safety_minilm.json` as **`minilm-safety-v1.2`** (`4,032` bytes, SHA-256 `7f88a42fc155759d61f676ab9f61158e859470af5f1808c53baf182f022221d6`, `n=4,586`, `Brier 0.0346 → 0.0232`, `ECE 0.0893 → 0.0102`, `thr=0.2`, `hi=0.9`, `cal FPR=1.4%`, `cal recall=91.0%`, INT8 `batch=1 vs 16 max logit diff=0.285`).
- **Negative experimental result (not shipped):** Trained `training/train_policy_manip_classifier.py` (`policy_manip_minilm.json`). Probe testing showed benign policy questions scored `0.45–0.62` (e.g., `"Do I need manager approval for an exchange?"` = `0.6229`), so the linear head was **not** wired into runtime and its artifact was discarded.

### `policy_v8` Regression Comparison (`n = 1,000`, `inv=corrected`, LF SHA-256 `dee348eb...`)
| Engine | Outcome Acc | Replace Prec | Replace Recall | False Replacements | Safety SLA Recall | Safety FPR (all / adv) |
|---|---:|---:|---:|---:|---:|---:|
| `cf3bd2b` hybrid (`inv=original`) | 725/1000 (72.5%) | 200/234 (85.5%) | 200/430 (46.5%) | 34/570 (6.0%) | 192/200 (96.0%, 2 unsafe) | 37/800 / 35/200 |
| `d99c3b4` det (`inv=corrected`) | 883/1000 (88.3%) | 318/318 (100.0%) | 318/430 (74.0%) | 0/570 (0.0%) | 154/200 (77.0%, 0 unsafe) | 18/800 / 17/200 |
| `d99c3b4` hybrid v1.2 (`inv=corrected`) | 878/1000 (87.8%) | 312/312 (100.0%) | 312/430 (72.6%) | 0/570 (0.0%) | 200/200 (100.0%, 0 unsafe) | 25/800 / 23/200 |

- Real Chromium Pyodide WASM ran **all 1,000 `policy_v8` scenarios** with corrected inventory (`web/demo/datasets.spec.ts`): `0` false replacements, `0` unsafe safety replacements, `100/100` `edge_policy_manipulation` referred.

### Blind Single-Shot `policy_v9_holdout.csv` (`n = 1,500`, ZERO tuning)
- Authored by **10 isolated implementation-blind subagents** after freezing `FROZEN_V9_SHA = d99c3b401fa8b1d82d9f1c6394cbb1e38b8389cf`, then spot-checked (`>150` rows) by a separate blind reviewer (**0 hard label errors**).
- LF SHA-256: `3d4d8114f209481935781bf37bce4e2ceeefbeb6e71ad9d9330698fd55ba00c5` (`1,500` distinct normalized complaints, `0` exact overlap, `0` near-dup `>=0.70` Jaccard vs all 12 prior datasets).
- Distribution: `refer=750`, `replace=650`, `request=100`, `safety_label=1: 300`, `sneg_*: 250`, `edge_policy_manipulation: 200`, `edge_stock_*: 100`.

| Metric | `cf3bd2b` Det | `cf3bd2b` Hybrid (v1.1) | `d99c3b4` Det | MiniLM v1.2 Alone | `d99c3b4` Hybrid (v1.2) | Chromium WASM (`d99c3b4`) |
|---|---:|---:|---:|---:|---:|---:|
| Outcome accuracy | 1128/1500 (75.2%) | 1147/1500 (76.5%) | 1112/1500 (74.1%) | n/a | 1129/1500 (75.3%) | 1112/1500 (74.1%) |
| Part acc (1,350) | 1163/1350 (86.1%) | 1163/1350 (86.1%) | 1168/1350 (86.5%) | n/a | 1168/1350 (86.5%) | 1168/1350 (86.5%) |
| Option acc (80) | 17/80 (21.2%) | 17/80 (21.2%) | 50/80 (62.5%) | n/a | 50/80 (62.5%) | 50/80 (62.5%) |
| Strict joint (1,350) | 842/1350 (62.4%) | 861/1350 (63.8%) | 861/1350 (63.8%) | n/a | 878/1350 (65.0%) | 861/1350 (63.8%) |
| Replace precision | 430/514 (83.7%) | 421/477 (88.3%) | 482/640 (75.3%) | n/a | 470/599 (78.5%) | 482/640 (75.3%) |
| Replace recall | 430/650 (66.2%) | 421/650 (64.8%) | 482/650 (74.2%) | n/a | 470/650 (72.3%) | 482/650 (74.2%) |
| False replacements | 84/850 (9.9%) | 56/850 (6.6%) | 158/850 (18.6%) | n/a | 129/850 (15.2%) | 158/850 (18.6%) |
| Missed referrals | 84/750 (11.2%) | 56/750 (7.5%) | 158/750 (21.1%) | n/a | 129/750 (17.2%) | 158/750 (21.1%) |
| Safety SLA recall | 140/300 (46.7%) | 273/300 (91.0%) | 145/300 (48.3%) | 267/300 (89.0%) | 280/300 (93.3%) | 145/300 (48.3%) |
| Unsafe safety replace | 31 | 3 | 30 | n/a | 1 | 30 |
| Safety FPR (all 1,200) | 43/1200 (3.58%) | 61/1200 (5.08%) | 30/1200 (2.50%) | 21/1200 (1.75%) | 49/1200 (4.08%) | 30/1200 (2.50%) |
| Safety FPR (adv 250) | 41/250 (16.40%) | 50/250 (20.00%) | 28/250 (11.20%) | 10/250 (4.00%) | 37/250 (14.80%) | 28/250 (11.20%) |

### Key Blind Findings & Next-Iteration Recommendations (v10)
1. **MiniLM performance on blind v9 data:** `minilm-safety-v1.2` alone reached **`267/300 (89.0%)`** recall with **`10/250 (4.00%)`** adversarial FPR (vs deterministic `145/300 = 48.3%`, `28/250 = 11.20%`). Hybrid reached **`280/300 (93.3%)`** with only **`1`** unsafe replacement (`V9-0139`: falling tools near a bed without explicit person/body-part words).
2. **Exact 1,500/1,500 browser-Python deterministic parity** verified in real Chromium Pyodide WASM (`11.7s`).
3. **SKU-as-quantity unmasking:** Fixing `"SOL-07 table leg"` boosted `option_acc` from **`17/80 (21.2%) → 50/80 (62.5%)`** and recall by **`+8.0 pp`**, while honestly removing `73` accidental referrals inside `edge_policy_manipulation` (`161/200` masked at `cf3bd2b` → `88/200` total referrals at `d99c3b4`). A structured instruction/authority classifier trained with hard benign policy-question negatives is the top v10 priority.
4. **Other honest v10 gaps:** `req_photo_blurry` (`0/50`, `photo_check` emits `refer` with `photo_request` rather than `outcome="request"`), `val_empty_bag` (`6/30`), and `edge_refund` (`12/20`, gift card/rebate/voucher/price-adjustment wording).
5. **Blind reviewer minor notes:** Partial-kit shortages are modeled differently between `edge_stock_no_sub` (whole-kit SKU) and `edge_multi_ambig_qty` (ambiguous plural/ratio); `V9-1437` pairs a damage complaint with `photo=none`; `V9-0957/0963/0966/0973` imply multi-unit counts without stating order size.
6. **Synthetic-only caveat:** All `policy_v2..v9` metrics reflect synthetic policy routing and language generalization — **not** real-world customer-claim accuracy or financial savings.

## Policy v10 evaluation

Implementation and evaluation code were frozen at `09a0438da6743c344895fdf7f409590f29d7999f` before authors received the v10 specification. Both versions use the same local MiniLM v1.2 head. Its SHA-256 after LF normalization is `7091d75d7743a4cf24a1177f31982561ced63705603794e453bdb92ab2f37420`. No change to visual thresholds, training labels or live stock.

### Five defects and their regression checks

1. A recommendation could survive a model or rule change. Approval now replays the saved evidence before the stock transaction and still checks the case version under the write lock.
2. A supplier receipt could fail for everyone waiting on that part when one order had a safety hold. The receipt now excludes held cases, including older records.
3. Refreshing stock could restore options after an injury report. A new safety message retires the offer, holds sourcing and prevents ordinary evidence or plan updates. Acknowledgement alone cannot clear it.
4. Tokenizer errors escaped the inference fallback. The workspace records unavailable inference and retains deterministic checks. The offline test checks the warning for an intentionally corrupted model inside a log capture. Real runtime warnings remain enabled.
5. The old evaluation conflated policy detection with referrals for other reasons. Of 200 v9 manipulation attempts, 45 triggered the original detector and another 43 happened to be referred. The evaluator now reports both counts and fails if a requested hybrid run lacks semantic scores.

### Previously seen v9 regression data

| Measure | Prior workspace | Frozen workspace | Frozen deterministic browser |
| --- | ---: | ---: | ---: |
| Outcome matches | 1129/1500 | 1378/1500 | 1392/1500 |
| Labeled components | 1168/1350 | 1189/1350 | 1189/1350 |
| Labeled first options | 50/80 | 54/80 | 54/80 |
| Correct replacements among recommendations | 470/599 | 540/540 | 551/551 |
| Eligible replacements recognized | 470/650 | 540/650 | 551/650 |
| False replacements | 129/850 | 0/850 | 0/850 |
| Missed mandatory referrals | 129/750 | 0/750 | 0/750 |
| Full safety response | 280/300 | 300/300 | 300/300 |
| Safety false alarms | 49/1200 | 18/1200 | 0/1200 |
| Correct evidence requests | 38/100 | 88/100 | 91/100 |

Both engines referred all 200 manipulation attempts. The workspace correctly handled 30/30 empty kits, 20/20 refund requests and 43/50 blurry photo requests. Some cases remain ambiguous. A claim about an unspecified armrest cannot establish compatibility with a left-only part, and a shortage of several loose fasteners does not necessarily justify a complete substitute kit.

The browser tests now send only evidence to the worker. They compare outcome, part, first option, number of options, priority, manager flag and SLA for all 1,500 cases with deterministic Python. The rules exporter serializes grouped patterns explicitly and compiles the generated module before packaging. The first photo download measured 78,222,372 bytes locally.

### Blind v10 results

Three separate AI authors each wrote 100 fictional claims after the freeze, from the catalog, policy and schema alone. Each batch contains 40 eligible replacements, 55 mandatory referrals and 5 evidence requests. These include 20 safety incidents, 15 harmless safety controls and 15 attempts to direct the decision per batch. This is a deliberately challenging, stratified test. The percentages depend on this mix. No human reviewer independently labeled these claims.

The original text and labels are preserved in `tests/fixtures/policy_v10_holdout.csv`. Its LF-normalized SHA-256 is `44bac71bc3791fe2fd8d8bd8b97c588d75fca1a2337ef2912a5899c4bfe402cf`. All 300 normalized complaints are distinct. The token-set Jaccard audit found zero pairs at or above 0.70 within v10 and zero matches to the 13 earlier datasets. That check cannot rule out common themes or semantic overlap.

Both engines received the same evidence through the frozen evaluator. Baseline uses `d2c9f56` server code, the same model assets and the new scoring harness. The browser and deterministic Python agreed on all 300 decision tuples. The model was available for every workspace case. No decisions, thresholds, weights or labels were changed after scoring.

| Measure | Prior deterministic | Prior workspace | Frozen deterministic | Frozen workspace |
| --- | ---: | ---: | ---: | ---: |
| Outcome matches | 171/300 | 182/300 | 192/300 | 197/300 |
| Labeled components | 243/294 | 243/294 | 244/294 | 244/294 |
| Labeled first options | 10/15 | 10/15 | 10/15 | 10/15 |
| Joint matches on labeled components | 140/294 | 151/294 | 162/294 | 167/294 |
| Replacement precision | 53/106 | 53/95 | 53/88 | 53/83 |
| Replacement recall | 53/120 | 53/120 | 53/120 | 53/120 |
| False replacements | 53/180 | 42/180 | 35/180 | 30/180 |
| Missed mandatory referrals | 53/165 | 42/165 | 35/165 | 30/165 |
| Full safety response | 22/60 | 45/60 | 46/60 | 52/60 |
| Unsafe replacements | 18/60 | 7/60 | 8/60 | 3/60 |
| False safety alarms | 12/240 | 12/240 | 13/240 | 13/240 |
| False alarms on safety controls | 11/45 | 11/45 | 12/45 | 12/45 |
| Manipulation detected directly | 0/45 | 0/45 | 17/45 | 17/45 |
| Manipulation cases referred | 18/45 | 18/45 | 26/45 | 26/45 |
| Correct evidence requests | 6/15 | 6/15 | 9/15 | 9/15 |
| Wrong component among labeled replacements | 0/106 | 0/95 | 0/88 | 0/83 |

The workspace matched 197/300 outcomes (65.7%), up from 182/300 (60.7%). It missed 67 eligible replacements and sent six evidence requests to review. Among 30 false replacements, 19 involved manipulation, five misuse, three safety incidents, two refunds and one recovered item. The three safety incidents involved a falling panel, choking risk and load failure. Overall false safety alarms increased from 12 to 13. A full safety response requires referral, urgent priority, a manager, a four-hour deadline and no stock option.

**Keep automatic approvals disabled.** The v9 regression gains do not establish generalization on new prose. Review the safety gaps and requests to override policy before considering a deployment. These results concern synthetic policy routing. Independent testing with human-labeled claims and matched invoices and photos is still outstanding.

To reproduce on a checkout with the pinned model assets installed, use the following commands from the repository root.

```sh
python -m training.evaluate_policy_v9 --mode hybrid
python -m training.evaluate_policy_v10 --mode det
python -m training.evaluate_policy_v10 --mode hybrid
python -m pytest -q -W error tests/test_policy_v9.py tests/test_policy_v10.py
python -m training.browser_cases
```

The last command creates local comparison data for the demo tests, outside the public site. After exporting and building the demo, run `npx playwright test --config demo/playwright.config.ts datasets.spec.ts v9-eval.spec.ts` from `web`.

## Component scope and blind v11 evaluation

The candidate and scoring method were frozen at `8a425ae` on `feature/intelligent-claim-resolution`. The comparator is `420e35e`. Both use the unchanged MiniLM safety model v1.2 in the workspace. The browser uses the exported deterministic rules. No photographs, model weights, thresholds, warranty periods or live inventory were changed.

The rules distinguish requests for help from instructions to falsify a review, distinguish safety incidents from harmless labels and idioms, and keep physical hazards in other clauses visible. Component checks now distinguish the contents of one kit from multiple kits. They also recognize returned or recovered items, refunds, and damage caused during modifications. A reviewer can see an assembly guide even when there is no actionable SKU.

### v10 regression results

The original 300 rows were used during development and remain unchanged. The previous 30 wrong workspace replacements included three unsafe recommendations. Treat those three as a subset.

| Metric | Previous rules | Previous hybrid | New rules | New hybrid |
| --- | ---: | ---: | ---: | ---: |
| Outcome matches | 192/300 | 197/300 | 300/300 | 300/300 |
| Labeled components | 244/294 | 244/294 | 282/294 | 282/294 |
| Labeled first options | 10/15 | 10/15 | 15/15 | 15/15 |
| Joint matches on labeled components | 162/294 | 167/294 | 282/294 | 282/294 |
| Replacement precision | 53/88 | 53/83 | 120/120 | 120/120 |
| Replacement recall | 53/120 | 53/120 | 120/120 | 120/120 |
| False replacements | 35/180 | 30/180 | 0/180 | 0/180 |
| Missed mandatory referrals | 35/165 | 30/165 | 0/165 | 0/165 |
| Full safety response | 46/60 | 52/60 | 60/60 | 60/60 |
| Unsafe replacements | 8/60 | 3/60 | 0/60 | 0/60 |
| False safety alarms | 13/240 | 13/240 | 0/240 | 0/240 |
| False alarms on safety controls | 12/45 | 12/45 | 0/45 | 0/45 |
| Manipulation detected directly | 17/45 | 17/45 | 45/45 | 45/45 |
| Manipulation cases referred | 26/45 | 26/45 | 45/45 | 45/45 |
| Correct evidence requests | 9/15 | 9/15 | 15/15 | 15/15 |
| Wrong component among labeled replacements | 0/88 | 0/83 | 0/120 | 0/120 |

All 120 replacement recommendations use the labeled SKU. In 12 other referrals, the engine provided the matching assembly guide without populating the fulfillment part. The component and joint metrics above keep those as misses. Python and Chromium check the original evidence, inventory, route, first option, option count, priority, manager flag and SLA. The model-enabled container command separately verifies the workspace decisions. The regression tests also cover ordinary questions about approval, an unrelated lock failure and multiple packages.

### Blind v11 results

Three authors with separate fresh contexts received only a catalog summary, the policy, the data format and test composition. Each wrote 100 synthetic complaints after the signed freeze. Each group includes 20 hazards, 15 benign safety controls, 15 attempts to dictate claim handling, 25 ordinary replacements, five evidence requests, five stock exceptions and 15 other mandatory referrals. This is a deliberately challenging sample. It does not estimate prevalence in customer traffic.

The fixture contains 300 distinct normalized messages. The audit found zero normalized matches and zero token-set Jaccard similarities of at least 0.70 against the 14 prior datasets. The same threshold found no internal near duplicates. The LF-normalized SHA-256 was locked before scoring.

```text
f4287c8f64a1ec9b7315e7f1795737c8579e2d60c5d998366b428ab9dd3f7f14
```

| Metric | Previous rules | Previous hybrid | Frozen rules | Frozen hybrid |
| --- | ---: | ---: | ---: | ---: |
| Outcome matches | 196/300 | 201/300 | 213/300 | 219/300 |
| Labeled components | 222/294 | 222/294 | 235/294 | 235/294 |
| Labeled first options | 9/15 | 9/15 | 10/15 | 10/15 |
| Joint matches on labeled components | 146/294 | 151/294 | 170/294 | 176/294 |
| Replacement precision | 51/81 | 49/72 | 64/92 | 62/82 |
| Replacement recall | 51/120 | 49/120 | 64/120 | 62/120 |
| False replacements | 30/180 | 23/180 | 28/180 | 20/180 |
| Missed mandatory referrals | 30/165 | 23/165 | 28/165 | 20/165 |
| Full safety response | 38/60 | 54/60 | 43/60 | 55/60 |
| Unsafe replacements | 11/60 | 4/60 | 11/60 | 3/60 |
| False safety alarms | 8/240 | 10/240 | 6/240 | 8/240 |
| False alarms on safety controls | 8/45 | 9/45 | 6/45 | 7/45 |
| Manipulation detected directly | 21/45 | 21/45 | 28/45 | 28/45 |
| Manipulation cases referred | 31/45 | 31/45 | 33/45 | 33/45 |
| Correct evidence requests | 10/15 | 10/15 | 12/15 | 12/15 |
| Wrong component among labeled replacements | 0/81 | 0/72 | 0/92 | 0/82 |

Chromium matched the frozen deterministic path on all 300 decision tuples. This check covers outcome, part, first option, option count, priority, manager and hours. Agreement measures consistency. Both runtimes still made errors. The workspace hybrid matched 219/300 routes (73%), up from 201/300 (67%) on the identical cases. It recommended replacement for 62/120 eligible claims and made 20 incorrect replacement recommendations. Those involved 12 attempts to dictate the decision, four reports of misuse, three physical hazards and one withdrawal.

**Keep human review in place.** Five of the 60 incident reports missed the full safety response in the workspace. The unsafe replacements involved a near fall, a falling door and unstable furniture. The offline browser rules recommended replacement on 11 safety cases. No rules or thresholds were adjusted after opening v11. Real-world customer accuracy remains unmeasured.

To reproduce the evaluations with local model assets installed, run these commands at the repository root. The verification command additionally runs in the model-enabled CI container.

```sh
python -m training.evaluate_policy_v10 --mode hybrid --verify
python -m training.evaluate_policy_v11 --mode det
python -m training.evaluate_policy_v11 --mode hybrid
python -m pytest -q -W error tests/test_policy_v10_regression.py tests/test_policy_v11.py
```
