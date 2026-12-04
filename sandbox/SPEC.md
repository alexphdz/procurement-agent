# Sandbox UI — Spec

## Goal
A temporary, minimal local web UI to watch the agent work step by step: pick or write a request,
"send" it as an email, and see every stage the flow has reached so far, visually and as raw data.
It is a test sandbox for the developer/buyer, not the product UI. It grows with every phase.

## Principles
- **No business logic in the UI.** It only calls the same functions the CLI calls
  (`workflow/`, `tools/`, `store.py`). If something is not possible from the CLI, it is not possible here.
- **Same data as the CLI**: reads/writes `runtime/` through `CaseStore`, uses `config/buyer.json`
  and `data/suppliers.json`. A case created in the UI is visible with `procure list`, and vice versa.
- **Human actions stay human**: approve/reject/edit/send buttons (later phases) call the human-action
  functions; the UI never exposes them to the agent.
- **Visible cost**: any button that calls the LLM says so and shows the model in use.
- Local only (`localhost`), single user, no auth. English UI text.
- Simple and minimalist: default styling, no custom frontend build.

## Tech
- Streamlit (Python only, no JS build), dev dependency group.
- Run: `uv run streamlit run sandbox/app.py`
- Code: `sandbox/app.py` (+ small helper modules in `sandbox/` if it grows). Not part of `src/`.

## Screens

### 1. New request ("Simulate email")
- Source selector:
  - Demo requests (`demo/requests/`)
  - Benchmark inputs (`resources/examples/inputs/`, only if the folder exists locally)
  - Write an email: From, Subject, Body (saved as a `.txt` email to a temp file)
  - Upload a file (txt, eml, pdf, xlsx, json)
- Preview of the "incoming email/document" (rendered like an inbox message).
- Button **"Send to agent (calls <model>)"** → runs intake and opens the case.

### 2. Case view (pipeline timeline)
One card per stage, top to bottom; completed stages filled in, future stages greyed out with
"available in Phase X":

| Stage | Visual | Raw |
|---|---|---|
| 1. Received | Email/document preview | Original file content |
| 2. Parsed | Text sent to the LLM, metadata | `InboundDocument` JSON |
| 3. Extracted | Request summary + items table; missing fields, spec gaps (blocking), suggestions (advisory) | `PurchaseRequest` JSON |
| 4. Decision | Action badge + reasons | `ActionDecision` JSON |
| 5. Suppliers (Phase 2) ✅ | Search results; until task 6 a manual form acts as the agent | searched IDs |
| 6. RFQ draft (Phase 2) ✅ | RFQ as the supplier receives it, versions (agent first), hash; trajectory in task 6 | `Rfq` versions JSON |
| 7. Approval (Phase 2) ✅ | Edit / Approve / Reject (name from sidebar), approval record, hash | `ApprovalRecord` JSON |
| 8. Sent (Phase 2) ✅ | Send button (approved only), outbox messages per supplier | outbox files |
| 9+. Quotes, comparison, PO | Added in Phases 3–5 | |

- Header: case ID, current state, next step (same text as the CLI).
- Every card has a **"Raw"** toggle showing the underlying JSON.
- Audit trail panel (from `runtime/audit.jsonl`).
- Delete case button (audit history kept), to retry the same request.

### 3. Sidebar
- List of cases with state and action; click to open.
- "New request" button.

## Acceptance criteria (EARS)
- WHEN the user picks a demo request and clicks "Send to agent" THE SANDBOX SHALL run intake and show stages 1–4 for the new case.
- WHEN the user writes an email in the form THE SANDBOX SHALL process it exactly like a file request.
- WHEN a case already exists for the same request ID THE SANDBOX SHALL show the error and offer to open or delete the existing case.
- WHEN a stage is not built yet THE SANDBOX SHALL show it greyed out with the phase it belongs to.
- WHEN the user opens "Raw" on a stage THE SANDBOX SHALL show the stored JSON for that stage.
- WHEN a case is created in the sandbox THE CLI SHALL list it (shared `runtime/`).
- The sandbox contains no rule, validation or decision logic of its own (review check).

## Maintenance rule
Every phase that adds a stage also adds (or un-greys) its card in the sandbox, as part of closing the phase.

## Out of scope
Authentication, deployment, multi-user, styling beyond defaults, editing past stages.
