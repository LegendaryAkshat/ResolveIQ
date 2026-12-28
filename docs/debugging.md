# Following a claim through ResolveIQ

Use a fresh demo database for experiments. In PowerShell, set `$env:RESOLVEIQ_DB = "data/experiment.sqlite3"` before starting the API on an unused port. The database is initialized once. Changing the catalogue’s opening stock does not rewrite an existing workspace.

## Breakpoints for the first run

Choose New case in the inbox. Submit a Lynx desk claim with the message “The hardware kit is missing.” Leave both attachments blank. The [API guide](engineering.md) lists the equivalent requests.

1. In `server/main.py`, stop in `create`. The claim contains the customer’s words and an explicit catalogue SKU. Files are read separately.
2. In `server/investigation.py`, inspect `matches` in `identify`. The text maps to LYN-HW-01. An unknown part can produce a manual suggestion from MiniLM, but it leaves the actionable SKU empty.
3. In `plan`, inspect `refer` and `request`. A missing invoice goes into the request list. A conflicting invoice goes into the specialist list, which takes precedence.
4. Add a matching invoice from the case. In `server/store.py`, `add_evidence` reuses the original filing date. Set the invoice date to 14 days before filing and then repeat with a new order at 15 days to see the boundary.
5. Put a breakpoint in `review` on the inventory update. This is where a human decision reserves a part. The transaction rolls back if stock has changed. A stale version returns HTTP 409.

## Useful focused tests

| Question | Command |
| --- | --- |
| Could a negation trigger a replacement? | `uv run pytest -k uncertain -v` |
| Can two agents reserve the last unit? | `uv run pytest -k last_part -v` |
| Does a receipt stay attached to its original case? | `uv run pytest -k followup -v` |
| Can a semantic hint bypass approval? | `uv run pytest -k semantic_match -v` |
| Is the local photo model actually running? | `uv run pytest -k clip_flags -v` |

## Limits worth testing with a retailer

The phrase matcher is English-only and conservative. Ambiguous names, negations and multi-part complaints need broader evaluation. The CLIP threshold and guide similarity cutoff are engineering defaults. The small synthetic fixtures cannot establish production accuracy. Capture false positives separately from requests for more evidence.

Inventory is local and costs are sample landed costs in INR. The Insights view subtracts part cost from full replacement cost for approved cases only. Uncheck “Include sample cases” before interpreting figures from a new test run.
