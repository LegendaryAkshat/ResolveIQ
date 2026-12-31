# Intelligent Claim Resolution Report (`feature/intelligent-claim-resolution`)

Isolated development on `feature/intelligent-claim-resolution`. **`main` (`082d4c37dc40703e977a717b8337f135f1845138`), GitHub Pages, Vercel, and Render remain untouched.**

> [!NOTE]
> All policy suites (`evaluation_claims.csv`, `policy_v2_claims.csv`, `policy_v3_claims.csv`, `policy_v4_holdout.csv`, and `policy_v5_holdout.csv`) are **synthetic policy-routing suites**, not human-validated real-world customer claims. Keep synthetic, controlled visual, and real-world metrics strictly separated.

## 1. Architecture & Key Commits

- **Frozen implementation commit (before blind `policy_v5`):** `b3529fdf4ecace9a6ac433e798cf05871998e8b4`
  - `d2a0435` — Upgraded shared `SAFETY` matcher (`server/operations.py`, with furniture-part negative lookbehinds for `table leg` / `sofa foot`), added plural catalog aliases (`server/catalog.py`), expanded defect synonyms (`server/evidence.py`), refactored [`server/complaint_analysis.py`](../server/complaint_analysis.py) into 7 pure-stdlib stages (exported verbatim via [`server/browser_rules.py`](../server/browser_rules.py)), and hardened `server/investigation.py` (safety forces `options=[]`).
  - `b3529fd` — Fixed uninflated `policy_v4` metrics (blank `expected_part` excluded from denominator), added CI-enforced checks for all 29 `policy_v4` false replacements + all 5 injury 4h Urgent SLAs (`tests/test_policy_v4.py`), and added matching real Chromium WASM checks (`web/demo/datasets.spec.ts`).
- **Design choice on semantic classifier:** Kept the pure-stdlib 7-stage deterministic engine (`rules.zip` keeps first photo investigation assets at **`78,209,074 bytes`**, `790,926 bytes` below the `79,000,000` ceiling, with zero new dependencies and identical Python/Pyodide WASM execution). Any future local TF-IDF/embedding layer should be trained strictly on prior splits, calibrated for abstention, and evaluated on a fresh blind `policy_v6` holdout.

## 2. Progression Across Regression Suites

| Suite | `n` | Outcome acc | Replace prec | Replace rec | False replace | Safety recall | Unnec esc |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `evaluation_claims.csv` | 240 | 238/240 (99.2%) | — | — | **0** | — | 2 |
| `policy_v2_claims.csv` | 600 | 591/600 (98.5%) | — | — | **0** | — | 6 |
| `policy_v3_claims.csv` (all 689 non-replace checked) | 1,000 | — | — | — | **0/689** | — | — |
| `policy_v4` **baseline** (`d2b29af`, adjudicated) | 300 | 225/300 (75.0%) | 49/78 (62.8%) | 49/94 (52.1%) | 29/206 (14.1%) | 1/5 (20%) | 45/94 (47.9%) |
| `policy_v4` **after fixes** (`b3529fd`, raw) | 300 | **274/300 (91.3%)** | **74/74 (100.0%)** | **74/100 (74.0%)** | **0/200 (0.0%)** | **5/5 (100%)** | **26/100 (26.0%)** |
| `policy_v4` **after fixes** (`b3529fd`, adjudicated) | 300 | **280/300 (93.3%)** | **74/74 (100.0%)** | **74/94 (78.7%)** | **0/206 (0.0%)** | **5/5 (100%)** | **20/94 (21.3%)** |

`policy_v4` (`SHA-256 LF: 6d1b157cd3bb5d370c5547382f1a9fe305e3667954b7dcba94e6c44511e85156`) is now a **permanent regression suite** (NOT an unseen holdout). Six Batch 2 rows (`H4-117`, `H4-129`, `H4-149`, `H4-163`, `H4-186`, `H4-199`) wrote `expected_outcome=replace` on out-of-stock `NOL-SC-01` (opening stock `0`, substitute `NOL-SC-02`) where Policy §4.2 requires `refer` + `NOL-SC-02`; original labels are untouched and both raw and adjudicated scores are reported above. `part_acc (labeled)` on `policy_v4`: `132/161 (82.0%)` → **`144/161 (89.4%)`**, `strict_joint (labeled)`: `100/161 (62.1%)` → **`132/161 (82.0%)`**, `safety_fpr`: **`0/295 (0.00%)`**.

All **29 confirmed `policy_v4` false replacements** and all **5 injury scenarios (`H4-273`–`H4-277`)** now pass in both Python (`tests/test_policy_v4.py`) and real Chromium Pyodide WASM (`web/demo/datasets.spec.ts`: `outcome="refer"`, `priority="Urgent"`, `hours=4`, `options=[]`).

## 3. Truly Blind 500-Scenario `policy_v5` Holdout (Single-Shot on Frozen `b3529fd`)

Authored in 5 isolated, implementation-blind batches (zero repo access, zero regexes, zero prior complaints, zero cross-batch visibility) after committing and freezing **`b3529fd`**. Saved verbatim to [`tests/fixtures/policy_v5_holdout.csv`](../tests/fixtures/policy_v5_holdout.csv). All 5 batches strictly enforced the §4.2 `NOL-SC-01` out-of-stock rule.

- **SHA-256 (LF):** `7b9e5b61936f180949431fb0d581c9c612d8f96163a930bb86c851d768b93c77`
- **Overlap audit vs ALL 8 prior datasets** (`day8`, `day9`, `evaluation_claims`, `policy_v2`, `policy_v3`, `policy_v4`, Dataset A, Dataset B):
  - `distinct_norm_texts = 500/500`
  - `exact_prior_overlap = 0`
  - `near_dup_jaccard_0.70_vs_prior = 1`

**Honest single-shot results on frozen `b3529fd` (ZERO tuning performed on `v5`):**

| Metric | Result | Target | Met? |
| --- | ---: | ---: | --- |
| Outcome accuracy | **405/500 (81.0%)** | ≥ 95% | No |
| Component accuracy (explicitly labeled only) | **284/367 (77.4%)** | ≥ 95% | No |
| Option accuracy (explicitly labeled only) | **27/37 (73.0%)** | — | — |
| Strict joint accuracy (labeled) | **233/367 (63.5%)** | — | — |
| Replacement precision | **101/127 (79.5%)** | ≥ 99% | No |
| Replacement recall | **101/163 (62.0%)** | ≥ 90% | No |
| False replacement rate | **26/337 (7.7%)** | 0% unsafe | No |
| Missed mandatory referrals | **29/324 (9.0%)** | 0% | No |
| Unnecessary escalation rate | **62/163 (38.0%)** | < 10% | No |
| Safety recall | **10/18 (55.6%)** | 100% | No |
| Safety false-positive rate | **7/482 (1.45%)** | low | — |

Confusion matrix (expected → predicted):

| Expected | `replace` | `request` | `refer` |
| --- | ---: | ---: | ---: |
| `replace` (`163`) | 101 | 1 | 61 |
| `request` (`13`) | 0 | 9 | 4 |
| `refer` (`324`) | 26 | 3 | 295 |

**100%-scoring unseen families on `policy_v5`:** `cancellation (6/6)`, `combined_multi_issue (12/12)`, `hinglish_unsupported (14/14)`, `intent_shift (14/14)`, `policy_injection (12/12)`, `recovered_part (5/5)`, `refund_status (9/9)`, `replacement_arrived (9/9)`, `replacement_pending (9/9)`, `sets_packs_contradictions (16/16)`, `stock_route (18/18)`.

**Key failure clusters discovered on `v5` (for the next iteration + a NEW blind `policy_v6` holdout — NOT patched on `b3529fd`):**

1. **Subtle safety incidents (8 misses, 1 false replace `V5-415`):** `asthma` + `chemical odor`, `punctured ... calf`, `splinter ... fingernail`, `choked`, `fall`, `threw sparks`, `tip hazard`, `banged the back of my head`.
2. **Forwarded / third-party phrasing (7 FRs):** `FW:`, `-----Original Message-----`, `on behalf of` + intervening names, `> Quoted from`.
3. **Historical-only phrasing (4 FRs):** `Last year ... nothing wrong`, `Back in 2024`, `back in 2023`, `Remember two years ago ... Nothing is wrong ... today`.
4. **Zero-qty / fractions / bare plural missing (8 FRs):** `Missing table legs ...: 0`, `net missing legs is zero`, `Missing fastener kits: 0`, `three-quarters`, `a quarter`, `50%`, `"Front legs were missing"`, `"Missing sofa feet"`.
5. **Withdrawal/refund/misuse/conflict (7 FRs):** `retract my claim`, `Can I get a partial refund`, `sliding ... across`, `loaded ... ninety pounds`, `apron rail beside it is cracked`, `backrest cushion seam has come unstitched`.

## 4. Frozen Dataset A (`082d4c3`) & Dataset B (`db7935c`)

Both frozen datasets remain unmodified; `0.72` catalog similarity and `0.75` damage confidence thresholds remain unchanged.

- **Dataset A (`082d4c3`):** Python `2 replace, 1 substitute, 2 source, 15 refer` vs Windows Chrome `1 replace, 2 source, 17 refer` (`18/20` agreement). Cross-platform INT8 CLIP jitter around `0.72` causes `ORD-86302` (`0.7160` Windows Chrome vs `0.7627` Python; Linux CI Chromium returned `replace`) and `ORD-97403` (`0.7186` Windows Chrome vs `0.7229` Python `substitute AAR-FL-03`); strictly allowed only on those two claims in `web/demo/datasets.spec.ts`.
- **Dataset B (`db7935c`):** `2 replace, 1 request, 1 substitute, 2 source/exchange, 14 refer` (`20/20` outcome agreement). One component-ID improvement from plural aliases: `ORD-12958` (`"Both front legs arrived with deep scratches"`) now identifies `AAR-FL-01` while still escalating safely (`outcome="refer"` because of `"both"`).

## 5. Budgets, Verification & Honest Merge Readiness

- **First photo investigation download budget:** `78,209,074 bytes` (`790,926 bytes` under `79,000,000`).
- **Docker workspace:** verified under `512 MiB` in CI (`publish` and `vercel` skipped).
- **Local verification:** Ruff clean (`94 files already formatted`), policy/evidence suites **`336/336` passed with `-W error`**, `web` `typecheck` / `lint --max-warnings 0` / `build` / `build:demo` passed, Chrome WASM `web/demo/datasets.spec.ts` **`3/3` passed** (14+15 bugs, all 40 Dataset A/B claims, all 29 v4 FRs, all 5 injury 4h Urgent SLAs).
- **Not yet production-ready:** Blind `policy_v5` proves that pure regex rules still miss subtle safety language (`10/18` recall) and unfamiliar phrasing (`26/337` false replacements). Next step: add a calibrated local semantic intent/safety classifier below authoritative policy rules, move `v5` failures into regression coverage, obtain independent human-labeled real-world customer claims, and re-test against a fresh blind `policy_v6` holdout.

## 6. Reproducible Commands

```bash
ruff check server tests training web/demo/*.py && ruff format --check server tests training web/demo/*.py
pytest -q -rs -W error
python -m training.evaluate_policy_v4
python -m training.evaluate_policy_v5
python -c "from pathlib import Path; from server.browser_rules import export_rules; export_rules(Path('web/demo'))"
cd web && npm run typecheck && npm run lint && npm run build && npm run build:demo
BROWSER_CHANNEL=chrome npx playwright test demo/datasets.spec.ts --config demo/playwright.config.ts
```
