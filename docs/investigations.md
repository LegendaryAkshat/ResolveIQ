# Following a decision back to its evidence

A customer reports a cracked front leg on a dining chair. The invoice is for the right chair and the date is inside the warranty window. The attached photo shows a sofa. The reviewer needs to see exactly which check stopped the replacement.

## Try the example

1. [Start the demo](../README.md#run-locally) with the optional local models installed. Open **Test lab → Wrong product → Run test**. The lab leaves saved cases and stock untouched.
2. Open **Component identified** and select **AAR-FL-01 · Step 3**. The assembly guide describes the supports below the seat. The photo discrepancy is listed separately.
3. Select **§3.1** to see the rule for conflicting evidence. A valid receipt and available stock cannot clear this conflict. For the saved workflow use **New case → Photo mix-up** and request a new photo.
4. Try a second case with an incorrect invoice. Fixing the photo alone cannot resolve the order discrepancy.

![The wrong-product investigation with the chair guide expanded](evidence-trace.png)

## What the timeline means

The timeline follows the checks in review order. Several checks run in parallel. Each step shows the evidence available at investigation time. Opening a source brings up its reference and exact text.

| Rating | Interpretation |
| --- | --- |
| High | A direct check, such as a dated reporting window or a known stock count. A confirmed zero count can have high confidence. |
| Moderate | Supporting evidence still needs confirmation, such as a consistent visual signal or a scanned invoice. |
| Low | Conflicting or ambiguous evidence needs review. |
| Unrated | The necessary input is missing or the check cannot run. |

These are rule-based ratings. The team has not calibrated probabilities against real claims. A passing visual check still needs human review. A wrong-product photo cannot establish the condition of the claimed item.

New findings store their selected passages. Older local cases show the saved checks with current reference text. Reading an older case leaves the original record unchanged. Approval rechecks older pending recommendations before reserving stock. Imported merchant products stay in specialist review because the demo warranty and inventory do not apply to them.

## Search the references

Open **Knowledge base**, limit guides to **Aarhus Dining Chair**, and enter “Do I need a photo for a cracked front leg?” Open the clause or guide from the result. The separate filter narrows the reference list below the search panel.

![Policy and assembly search for a chair claim](knowledge-search.png)

[Retrieval](../server/retrieval.py) ranks the retailer's eight policy clauses and eleven assembly steps. It combines exact reference matches, rare word overlap, catalog aliases and optional MiniLM similarity. If the local model is unavailable, the keyword index still works. Product filters exclude other manuals. Queries with unknown references can return no match. Search results are suggestions for reviewers.

The [investigation graph](../server/investigation.py) independently checks the claim, invoice, photo, dates and stock. For the decision brief it restricts retrieval to the relevant clauses and the identified guide step. The local writer uses those references to explain the recommendation. Optional reply generation receives the selected passages and permitted message. The model cannot approve a replacement or alter inventory.

## Evaluation

Run these checks from the repository root after local setup.

```sh
uv run pytest -q -W error tests/test_investigation_evidence.py tests/test_drafts.py
cd web
npm run build
npx playwright test e2e/evidence.spec.ts
```

- [44 synthetic cases](../tests/fixtures/evidence_cases.csv) combine new complaint and invoice pairs with controlled photo signals. They check recommendation, policy, applicable guide and conflict detection. The dates include the 14/15-day and 365/366-day boundaries.
- [24 reference questions](../tests/fixtures/knowledge_questions.csv) check the top result or expected lack of a match, both with the installed retrieval engine and with keyword search alone.
- [Six additional cases](../tests/test_investigation_evidence.py) send new claims with existing photo fixtures through the real local image pipeline. This test requires the optional model download.

The first pass exposed four misses involving fitting references, “sofa foot”, “hardware pack” and “several marks”. All 44 cases and all 24 reference questions passed after the fixes. This is a development regression set. It measures the listed scenarios and cannot establish production accuracy or performance on unseen photos.
