# Handling unavailable parts

An invoice can match, a customer can be within warranty, and the correct part can still be out of stock. ResolveIQ keeps the failed stock check visible. A reviewer can compare options only when the other checks pass.

## Run the local demo

Install the dependencies and build the UI using the [local setup](../README.md#run-locally). Before starting the server, choose a private ASCII code for the manager. In PowerShell 7, enter it at the prompt.

~~~powershell
$env:RESOLVEIQ_MANAGER_CODE = Read-Host "Local demo manager code" -MaskInput
uv run uvicorn server.main:app --host 127.0.0.1 --port 8099
~~~

Open **New case → Out of stock → Investigate case**. The fictional order includes a Nola sofa and one missing seat cushion. The catalog lists a compatible service cushion for ₹2,650. The original costs ₹2,400, but the supplier has no confirmed delivery date. The reviewer can choose either route.

![Comparison of compatible part and original sourcing](resolution-plan.png)

## Decisions and inventory

| Situation | Reviewer action | Inventory effect |
| --- | --- | --- |
| The invoice, component, coverage or required photo needs review | Resolve the evidence issue or escalate | None |
| The original part is in stock | Use ordinary approval under §4.1 | Reserve one original part |
| A compatible part is available | Record the reason and send it for manager approval under §4.2 | Reserve one substitute only after approval |
| The customer prefers the original | Start sourcing under §4.3, contact the supplier separately and track the reply. A manager records any delivery. | None until the original is available and approved |
| No original or compatible part is available but a whole unit is in stock | Document why waiting is unsuitable. Request a manager exception under §4.4 | Reserve one whole unit only after approval |
| The warehouse has no suitable stock | Start sourcing | None |

[Catalog mappings](../server/catalog.py) tie a service SKU to one specific original SKU. The [planner](../server/investigation.py) orders compatible options by cost, then SKU. A suggestion based on similar wording or a photograph cannot establish compatibility. The sourcing estimate uses the original catalog price. The whole-unit price is the baseline for estimated savings.

## Manager review

Open **Cases → Filter cases → Manager review**. The reviewer’s note and the exact proposal are visible before the decision.

![Manager review with the proposed SKU, policy, reason and cost](manager-review.png)

- **Approve and reserve** requires a decision note and the local manager code. The approved option and actual cost stay on the case. History records the reason and reservation.
- **Return for revision** requires a manager note and code. It returns the open claim for another decision. A reviewer can also withdraw a pending request with a reason.
- **Recheck stock** runs the investigation again using the original report date. If the original is available, ordinary approval becomes available. A manager cannot approve an outdated substitution after restocking.

The [decision endpoint](../server/resolutions.py) accepts only a case version, action, reason and, for a proposal, a SKU. For manager decisions it also requires the code in a request header. The [store](../server/store.py) checks the case version under a write lock. Reserving the proposed SKU and recording the decision happen together. A substitute uses the original part as the duplicate-claim key. A whole-unit reservation conflicts with every part of that product on the same order.

The manager code is a shared local demo credential. It cannot establish who made a decision. Use fictional data on loopback. The [supplier tracker](operations.md) records replies and stock receipts manually. Supplier contact, shipping, customer messaging and external order verification remain outside this demo.

## Reproduce the checks

In **Test lab → Out of stock**, run the same example under **Simulated stock**. Try **Original parts restocked**, **Whole products only** and **No stock available**. For a comparison of two service kits, select **Missing hardware** and **Original parts unavailable**. The cheaper kit appears first. These simulations leave saved inventory and cases untouched.

~~~sh
uv run pytest -q -W error tests/test_resolutions.py
cd web
npm run build
npx playwright test e2e/planning.spec.ts
~~~

The [API tests](../tests/test_resolutions.py) cover expired and conflicting claims, changed terms, invalid approvals, a last-unit race, duplicate orders and a reply after the reporting deadline. The [browser tests](../web/e2e/planning.spec.ts) cover approval, revision, inventory, estimated savings, mobile layout and lab simulations.
