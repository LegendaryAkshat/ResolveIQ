# Following up on a customer case

Kiran ordered a sofa with a missing cushion. The supplier has moved its warehouse estimate. Kiran needs an update before the part arrives. The reviewer can check the evidence, prepare a message and set a reminder without changing the warranty decision.

## Run the sample workspace

Follow the [local setup](../README.md#run-locally) through the web build. In PowerShell 7, start a separate demo from the repository root. The first command creates a new database with 25 fictional claims and five contact records. It refuses to overwrite an existing file. Skip that line when resuming.

```powershell
uv run python -m training.seed_communication data/day7-demo.sqlite3
$env:RESOLVEIQ_DB = 'data/day7-demo.sqlite3'
$env:RESOLVEIQ_MANAGER_CODE = Read-Host 'Private ASCII manager code' -MaskInput
uv run uvicorn server.main:app --host 127.0.0.1 --port 8127
```

Open [the local demo](http://127.0.0.1:8127). Leave sample cases enabled in Insights. The deadlines run in real time.

## Check the supplier date

Choose **Insights → Follow-ups → Kiran Shah**. Open **Ask about case** and try “When is the supplier delivery?” followed by “What is in stock?” The first answer identifies the supplier request. The second checks inventory and shows which alternative requires manager approval. Select a citation to inspect the underlying clause.

![Checking the supplier estimate and replacement options](case-assistant.png)

The assistant answers one question at a time from the open case. It uses local rules for common questions and the existing reference search for other queries. The last 12 questions remain in the browser while that case version is open. Switching cases or updating the case clears the chat. Questions never reserve stock, change a decision or send a message.

## Prepare an update

1. Open **Compose**. Choose email or chat, a tone and an update or follow-up. Set these before editing because changing an option regenerates the draft.
2. Check the date. The supplier estimates arrival at the warehouse. Customer delivery is still unconfirmed. After the estimated day ends in India, a fresh draft asks for verification.
3. Use **Save draft** to replace the editable reply. A draft does not count as contact. Send any reviewed message through your own support channel.
4. Use **Conversation → Log outgoing** to record a message already sent. You can also use **Log as sent** from the composer. Confirm the actual wording and optionally schedule a reminder.

![Preparing the customer update without sending it](customer-update.png)

Reminders run from the server clock and accept whole hours from 1 to 168. **Follow-ups due** in the inbox shows those that have reached their deadline. Changing a reminder cannot postpone the original claim target, a manager decision or the supplier check. A new response clears the customer reminder. The history retains the prior contact.

## Review a reply

Open **Insights → New replies → Ravi Seth**. Ravi asks about supplying a wider photo. Select **Compose** to see the evidence request, then **Review reply** to record a note. Attach the photo separately when it arrives. The new reply alone cannot satisfy the evidence requirement.

![Mobile review of an incoming customer message](customer-reply.png)

A reply blocks a new reservation, sourcing request, proposal or closure until reviewed. A reviewer has four hours to check the first pending reply, subject to earlier service deadlines. A second message does not restart that clock. Safety keywords flag the conversation for manager review, which needs the local manager code. The shared demo code cannot identify individual staff. Use fictional data on loopback.

## Verify the workflow

```sh
uv run pytest -q -W error tests/test_communication.py
cd web
npm run build
npx playwright test e2e/communication.spec.ts
```

The [question set](../tests/fixtures/assistant_questions.csv) checks responses and citations for 25 questions on a delayed order. The [API tests](../tests/test_communication.py) also cover stale and simultaneous writes, partial evidence, safety flags, expired dates, approval holds, malformed requests and restart persistence. The [browser tests](../web/e2e/communication.spec.ts) cover drafting, logging, reminder cancellation, manager review and case isolation. The examples are synthetic. Unfamiliar wording can still require manual review.
