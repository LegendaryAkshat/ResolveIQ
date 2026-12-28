# Day 9 evaluation

**Independent review and human timing are pending.** The [new fixture](../tests/fixtures/day9_claims.csv) contains 380 distinct fictional complaints across ten components and seven products. Expected issue, part, route and first option were specified before running the evaluator.

## What failed first

Eight development claims said a part “did not come with the rest of the order.” The matcher understood the contraction but missed the expanded form. It sent these to a specialist despite valid proof, timing and stock. The revised rule accepts that wording. A separate test checks that “the drawer did not come with a user manual” cannot trigger a replacement drawer.

| Run | Expected route and first option | Required referrals caught | Wrong replacement recommendations |
| --- | ---: | ---: | ---: |
| First development run | 296/304 | 184/184 | 0 |
| Development after the fix | 304/304 | 184/184 | 0 |
| Reserved components after the fix | 76/76 | 46/46 | 0 |
| Combined regression | 380/380 | 230/230 | 0/260 |

The reserved rows cover the Riva armrest and Sol table leg. They reuse the 38 sentence patterns from development on different components. They were run separately after the wording fix. This is a component holdout with shared wording, so it gives no estimate of general customer accuracy.

The final run produced 120 recommendations, 230 referrals and 30 evidence requests. Each proposed replacement still needs approval. The median was 8.51 ms and the 95th percentile was 11.66 ms on one local run. Timing covers text parsing, the decision graph, fallback verification and review flag checks, excluding image inference, live database access, networking and human review.

## Coverage

| Family | Rows | Examples |
| --- | ---: | --- |
| Broken components | 50 | Cracks, splits, accidents, missing photo |
| Surface damage | 50 | Dents, scratches, disagreements |
| Missing items | 40 | Hardware and other components |
| Wrong photograph | 30 | Catalog mismatch with stock available or unavailable |
| Invoice | 40 | Wrong order, wrong SKU, contradictory fields, future purchase |
| Warranty | 40 | Days 14, 15, 365 and 366 |
| Shortage | 40 | Compatible alternatives, sourcing, exchange |
| Repeated evidence | 30 | Order, invoice number and photo identifiers |
| Safety | 30 | Cuts and injury reports |
| Ambiguity | 30 | Assembly questions, weak scores, model outage |

The evaluator checks the complete order of replacement options. For repeated evidence it also constructs an earlier case and checks for the expected advisory flag. Photo reuse in this benchmark uses controlled identifiers. The API tests separately submit actual image files, including the same two views in reversed order.

## Image checks

The routing rows supply controlled photo signals. In a separate rerun of [existing synthetic images](vision.md), 32/32 holdout and 16/16 audit labels matched. All six wrong products were flagged and none of the 42 matching products raised a mismatch. Only 4/48 images passed the stronger check for usable damage evidence. Eight new pairs or triples assembled from the audit files all went to review. These combinations exercise actual local image inference. They do not introduce new photographs.

## Reproduce

```sh
uv run python -m training.evaluate_claims --day9 --split development
uv run python -m training.evaluate_claims --day9 --split reserved
uv run python -m training.evaluate_claims --day9
uv run python -m server.download
uv run python -m training.evaluate_vision --split holdout
uv run python -m training.evaluate_vision --split audit
uv run pytest -q -W error tests/test_day9.py
```

Give an independent reviewer a copy of the [blank CSV](day9-review.csv), the [catalog](../server/catalog.py) and the [labeling instructions](day8-evaluation.md#independent-review). The repeat column describes an earlier order, invoice or photo match. Treat a match as a prompt to investigate. The split column is for reporting. To create a separate empty copy, run `uv run python -m training.evaluate_claims --day9 --review-sheet my-review.csv`.

Keep the completed sheet separate from the expected labels. Report how many claims were reviewed and where reviewers disagreed. For timing, compare unfamiliar cases of similar difficulty with and without assistance, use the same start and stop points, and compare decision quality too. No time-saving or actual return reduction is claimed.
