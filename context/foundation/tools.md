# Agent tools

> Draft agreed in the initial conversation. Each tool's input/output schema is detailed in the phase that implements it.
> Deterministic = no LLM. Human actions (approve, reject, select) are NOT agent tools.

| Tool | Phase | Type | What it does |
|---|---|---|---|
| `parse_inbound_message(path)` | 1 ✅ | Deterministic | txt/eml/pdf/xlsx/json → `InboundDocument` (`tools/intake.py`) |
| `extract_purchase_request(doc, llm)` | 1 ✅ | LLM + validation | → `PurchaseRequest` (`tools/intake.py`) |
| `search_suppliers(category)` | 2 ✅ | Deterministic | Category from the LLM; country and date from the case (`tools/rfq.py` → `tools/suppliers.py`) |
| `draft_rfq(supplier_ids, message_body)` | 2 ✅ | LLM drafts / code structures | Suppliers must come from the search; all other RFQ fields from request + config |
| `submit_rfq_for_approval()` | 2 ✅ | Deterministic | RFQ_DRAFTING → RFQ_PENDING_APPROVAL |
| `send_rfq()` | 2 ✅ | Deterministic, NOT an agent tool | Called by code after approval; fails without approval or if content changed (hash) |
| `receive_quote_webhook(payload)` | 3 ✅ | LLM + validation, run by code | → `Quote` linked to RFQ + supplier |
| `quote_status(case)` | 3 ✅ | Deterministic | Received/valid, minimum, deadline (`rules/reception.py`) |
| `compare_quotes(case)` | 4 ✅ | Deterministic, run by code | Table + scores + non-comparable quotes (`rules/comparison.py`) |
| `write_comparison_reports(...)` | 4 ✅ | Deterministic, run by code | XLSX/DOCX/PDF per config |
| `draft_purchase_order(case)` | 5 ✅ | Code builds / LLM writes cover text, NOT an agent tool | Requires a recorded human selection (`workflow/purchase_order.py`) |
| `send_purchase_order(case)` | 5 ✅ | Deterministic, NOT an agent tool | Fails without approval or if content changed (hash) |

## Visibility rule
The agent only receives the tools valid for the request's current state
(`tools/registry.py` → `TOOLS_BY_STATE`; today only `RFQ_DRAFTING` has tools).

## Deterministic rules (not tools)
- `decide_next_action(request)` — `rules/next_action.py` ✅
- `normalize_unit(raw)` — `rules/units.py` ✅

## Human-only actions (never tools) — `workflow/approvals.py`
- `select_supplier`, `edit_po_message`, `approve_po`, `reject_po` ✅
- `edit_rfq`, `approve_rfq`, `reject_rfq` ✅ (named human required; approval bound to the content hash)
