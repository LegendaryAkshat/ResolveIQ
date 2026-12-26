# Tracking a supplier delay

Kiran Shah wants a missing cushion in the original fabric. The supplier expects a shipment in four days. A supplier follow-up is already due. The team can see both dates and decide what to do before the shipment arrives.

## Try it locally

Follow the [local setup](../README.md#run-locally) through the web build. In a separate PowerShell 7 terminal at the repository root, create a new file for the 25 fictional cases. The seed command refuses to overwrite an existing database. To resume the demo later, skip the first line.

```powershell
uv run python -m training.seed_operations data/operations-demo.sqlite3
$env:RESOLVEIQ_DB = 'data/operations-demo.sqlite3'
$env:RESOLVEIQ_MANAGER_CODE = Read-Host 'Private ASCII manager code' -MaskInput
uv run uvicorn server.main:app --host 127.0.0.1 --port 8126
```

1. Open the [demo](http://127.0.0.1:8126), choose **Insights → Manager attention**, then open Kiran's missing cushion. Keep **Include sample cases** checked. The deadlines run in real time.
2. Open **Supplier request draft** to copy the inquiry. Each product line has one fictional supplier. An agent contacts the supplier separately and records the response with **Update supplier**. A delay can have an unknown arrival date. Cancelling or recording that the part is unavailable reopens the assessment.
3. Simulate a delivery with **Receive stock**. Enter a new reference such as `GRN-0048`, one unit, the manager code and a receiving note. Inspect **History** and **Inventory**. The other request for the same cushion can stay open.
4. Review the recommendation before approving. Only approval reserves a unit. Go back to **Insights** to check the change in open cases and estimated savings.

![Delayed cushion request with separate decision and supplier deadlines](supplier-tracking.png)

## When two cases need the same part

The [supplier tracker](../server/sourcing.py) accepts 1–1,000 units per delivery. Each delivery reference counts once per SKU, ignoring case. A second request for the same order and original part is blocked while sourcing is open. If another reviewer has changed the case, refresh before retrying.

A delivery adds inventory and rechecks waiting claims for that SKU in one database transaction. A failed recheck rolls back the receipt and the stock change. For partial deliveries the most urgent cases go first, then the earliest deadline, oldest claim and lowest case number. Each eligible claim returned to review accounts for one received unit. Approval checks live inventory again because the stock is still shared.

## Service targets

These are example operating rules for a fictional retailer. They run continuously from the original report, including weekends. They are independent of the warranty eligibility window.

| Case or task | Target |
| --- | --- |
| Report mentioning a safety concern | 4 hours to decide |
| Damage | 24 hours to decide |
| Other reports | 48 hours to decide |
| Manager approval or delayed supplier | Follow up in 12 hours |
| Waiting for evidence or a supplier response | Follow up in 24 hours |

A supplier follow-up is due by the end of the expected arrival day in India at the latest. Recording contact can move the next follow-up. The original decision deadline stays fixed. Editing a draft changes neither clock.

**Priority first** sorts open cases using the earlier deadline. Safety keywords and overdue tasks are urgent. Pending approvals, supplier delays and deadlines within six hours are high priority. The rest are normal. **Manager attention** includes safety flags, overdue work and pending approvals. It is an internal queue. No notification, purchase order or customer message is sent.

## Reading Insights

![Workload, decision time, estimated savings and a list of cases](operations.png)

- **Overdue** counts open cases whose next action is due, including follow-ups. The decision time and on-time rate use the first approval or closure against the original decision deadline. A decision exactly at the deadline counts as on time.
- **Estimated savings** adds the difference between the whole product price and the approved replacement cost. A whole-product exchange contributes zero. Shipping and labor are excluded.
- **Warranty activity** groups opened and resolved cases by IST date over 7, 14 or 30 days. Select a date to see cases with either event that day. A case opened and resolved on the same day appears once in the list.
- **Reported damage** shows the five most frequently identified damaged parts. **By product** covers all claim types. The breakdown and summary cards cover the full workspace. Excluding sample cases changes the entire dashboard.

The [service rules](../server/operations.py) run on the server when the workspace loads. The visible workspace refreshes every 30 seconds while no dialog is open. The manager code is a shared local control. Keep this demo on loopback with fictional data.

## Regression checks

```sh
uv run pytest -q -W error tests/test_supply.py tests/test_operations.py
cd web
npm run build
npx playwright test e2e/supplier.spec.ts
```

The tests exercise stale updates, concurrent receipts, retry after rollback, partial shipments, invalid dates and quantities, an IST date change, mobile navigation and an empty dashboard.
