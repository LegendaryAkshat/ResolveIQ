# Claim routing evaluation · 28 December 2026

**Independent review is pending.** These are regression results on fictional claims. The initial run exposed a missed injury report. The same cases were rerun after fixing the rule, so the final score cannot estimate performance on new customer claims.

## What changed

Ten complaints in D8-231 through D8-240 included “cut my hand”. The original safety rule missed all ten and recommended replacing a part. They now go to urgent human review. A pending recommendation saved by an older release must pass the current checks before stock can be reserved.

| Measure | Initial run | After the fix |
| --- | ---: | ---: |
| Correct issue | 240/240 | 240/240 |
| Correct component | 240/240 | 240/240 |
| Expected route and first option | 230/240 | 240/240 |
| Required referrals detected | 170/180 | 180/180 |
| Replacement suggested when a referral or evidence request was required | 10/200 | 0/200 |

A recommendation still needs human approval. After the fix the 240 routes included 40 part recommendations, 20 requests for evidence and 180 referrals. The final run also checked the ordering and SKU of each fallback, including the two compatible Lynx hardware kits, supplier sourcing and whole-unit exchange.

## How to reproduce the run

From the repository root, install the locked dependencies and run the evaluator.

```sh
uv sync --frozen --python 3.12
uv run python -m training.evaluate_claims
uv run pytest -q tests/test_decision_benchmark.py tests/test_walkthrough.py
```

The [fixture](../tests/fixtures/day8_claims.csv) contains 24 scenario families applied to ten components across seven products. The wording within each family follows a template. The labels were set before running the benchmark and are separate from the decision code. The set deliberately overrepresents exceptional cases.

- The evaluator constructs text invoices, parses them and runs the investigation graph with a fixed report date of 28 December 2026. Cases cover both sides of the 14-day and 365-day windows, future dates, conflicting identifiers and missing proof.
- The supplied photo signals test decision logic. They include a score of 0.749 just below the 0.75 threshold, a different product, a disagreement about damage, a missing picture and an unavailable model. This step does no image inference or OCR.
- Supply varies from a stocked original to compatible service parts, only a whole unit or an empty warehouse. Safety concerns, multiple broken items, accidental damage and unclear requests also require review.
- On one local run the median was 7.74 ms per claim and the 95th percentile was 9.46 ms. Timing includes fixture conversion, text parsing, graph execution and option checks. It excludes process startup, model downloads, HTTP, saving the case and human approval. Timings vary by machine.

## Independent review

Give a reviewer a copy of the [blank review sheet](day8-review.csv) and the [fictional catalog and warranty](../server/catalog.py). Keep the expected labels and model results out of their materials. To create another blank copy, run `uv run python -m training.evaluate_claims --review-sheet review-copy.csv`. The exporter refuses to overwrite an existing file.

1. Treat each row ID as the claimed order. The invoice field indicates a match, an order or SKU conflict, duplicate conflicting order numbers or absent proof. A negative age means the purchase is in the future.
2. For stock, `in` means one original is available. `service` means the identified original is out and other bins retain their catalog balances. `unit` means only a whole product is available. `empty` means no stock. A weak photo is below the acceptance threshold.
3. Enter the issue (`Damage`, `Missing part` or `Unclear`), component SKU, and decision (`replace`, `request` or `refer`). For shortages, record the first compatible SKU or `source` if sourcing comes first. Otherwise leave the first option blank.
4. Record reviewer initials and uncertainties. Save the completed sheet separately before comparing labels by ID. Resolve disagreements with a second reviewer, keep the original labels and report the number of reviewed cases. Avoid personal customer information.

## Separate photo and timing checks

Run `uv run python -m server.download` once, then run `uv run python -m training.evaluate_vision --split holdout` and repeat with `--split audit`. These are existing synthetic [photo sets](vision.md).

| Images | Exact damage or intact label | Mismatches found | False mismatch alerts | Strong damage evidence |
| --- | ---: | ---: | ---: | ---: |
| Holdout | 32/32 | 4/4 | 0/28 | 3/32 |
| Audit | 16/16 | 2/2 | 0/14 | 1/16 |

A plausible defect label alone cannot establish whether the photographed component belongs to the order. Only four of these 48 images passed the stronger damage evidence check. The remaining cases need further review or evidence.

In the [interactive demo](https://legendaryakshat.github.io/ResolveIQ/), select **Guided examples → Start timed review** before revealing a recommendation. Timing starts at the click and ends when the reviewer picks a route. Prior reading time is excluded. The tab keeps up to 50 trials in session storage. **Clear timings** removes them. The displayed engine time is the first server investigation for that example and may include local image inference. Subsequent views replay that result.

There is no measured human baseline yet. Browser test clicks are excluded. A useful comparison would give independent reviewers unfamiliar claims, measure the same work from start to finish with and without assistance, and compare decision quality as well as elapsed time. The dashboard estimates item cost differences and potential whole returns avoided. Freight, labor and actual return outcomes remain unmeasured.
