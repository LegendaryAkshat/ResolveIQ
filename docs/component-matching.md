# Day 4 component matching and photo review

## What the next 22 complaints caught

A snapped cushion zipper and a cracked table leg cap both triggered suggestions to replace the larger component. The matcher also missed “An M6 washer was left out of my box.” It now refers the two smaller parts to a specialist and recognizes the missing washer.

| Component check | Before, at a34494d | After |
| --- | ---: | ---: |
| Correct part selected | 10/11 | 11/11 |
| Correctly left for review | 9/11 | 11/11 |
| Total | 19/22 | 22/22 |

The [recorded results](component-review.csv) use the same [22 descriptions](../tests/fixtures/component_review.csv) before and after the fixes. The first run used new wording. The second is a regression check. These developer-written examples cannot establish real customer accuracy. A component match alone never reserves a part.

## What happens after a photo mismatch

In the [photo mix-up example](photo-follow-up.png), the first upload shows a sofa. The invoice, chair leg, warranty and stock checks pass. A reviewer can ask for another photo because the image is the only unresolved check. A new view that shows the broken chair returns the case to review. The reviewer can reopen both photos and see why the decision changed.

The [workflow tests](../tests/test_photo_followup.py) cover repeated mismatches, duplicate images, concurrent uploads, stock changes, expired coverage and a response received after the deadline. A request cannot change the invoice or reserve stock. The photo history stores normalized images and each image’s assessment. Exact duplicates are detected after normalization. A crop or re-encoded file can still pass the duplicate check and must be reviewed.

## Earlier checks

The current matcher links missing-item wording to the named component and refers denials, recovered items and missing manuals. It recognizes the guide descriptions for a single front support and the sliding compartment under the desktop. All 46 previously checked descriptions now match their expected decisions. These examples are regression cases.

The updated photo benchmark includes two additional wrong products. All 18 wrong or unrelated photos went to review. The three matching examples now support a replacement recommendation. [The photo report](vision.md) explains the classification and evidence thresholds.

The [approval tests](../tests/test_api.py) also check that a conflicting invoice or ambiguous claim cannot reserve stock, including when a reviewer opens an older recommendation. Run `python -m pytest -q tests/test_api.py tests/test_components.py` to verify both paths.

## Original results at f4641ce

Compared with commit 8711539. These are synthetic checks on seven demo products. A text match requires the exact part number **and** a passed component check. A MiniLM suggestion is only a reviewer hint. Photo cases check the full local investigation with a matching invoice, one available unit and a complaint about a cracked component. No stock is reserved.

| Check | Before | After |
| --- | ---: | ---: |
| Correct part for a clear complaint | 9/15 | 15/15 |
| Correctly deferred ambiguous or unsupported complaints | 5/15 | 15/15 |
| Unrelated objects flagged and referred | 3/3 | 3/3 |
| Wrong furniture flagged and referred | 13/13 | 13/13 |
| Matching break images supporting replacement | 1/3 | 1/3 |

The first 30 descriptions were used to refine the rules. Six missed matches included singular hardware terms such as a washer or shelf peg. Two of those six already had the right MiniLM hint. Ten complaints incorrectly passed the component check. These were component errors, not ten actual replacements.

**Example.** "The front leg is fine but the rear leg is cracked." The old matcher selected AAR-FL-01. The rear leg belongs to the back frame. The new check leaves the part unset and refers the claim. It also distinguishes a drawer handle from the drawer and a hinge screw from the hinge.

### Additional wording at f4641ce

On 16 additional descriptions written after the initial fixes, 7 of 9 clear parts matched and all 7 negatives went to review. Two descriptions went to review without a hint: "wooden supports at the front" and "sliding storage compartment under the desktop". No wrong SKU passed on these 16. The final rerun after the browser regression fix gave the same results. This small developer-authored set is not an independent customer sample.

The 19 images reuse existing labeled fixtures. All 16 negative images were flagged both before and after. The three matching controls looked similar to the product and were labeled as breaks. Only drawer.webp met the damage evidence requirements. snapped.webp and shelf.webp remained unclear and were referred. Product similarity alone cannot confirm the exact damaged part. No vision thresholds or model weights changed.

## Reproduce

With the repository environment and local MiniLM and vision models installed, run from the repository root:

~~~sh
python -m training.evaluate_components
python -m pytest -q tests/test_components.py tests/test_photo_followup.py
~~~

[Recorded rows](component-results.csv) include the baseline and final decisions. Blank baseline entries mark the later wording set. To replay the baseline, copy the evaluator and both new description CSVs into a separate checkout of 8711539 with the same local models. Compare text and photo rows only. The original run recorded just the comparison for photos. The final evaluator also reports signal and result.
