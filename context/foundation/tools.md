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
| `ingest_quote(payload)` | 3 | LLM + validation | → `Quote` linked to RFQ + supplier |
| `get_quote_status(rfq_id)` | 3 | Deterministic | Received count, min/max, deadline |
| `compare_quotes(rfq_id)` | 4 | Deterministic | Table + scores + non-comparable quotes |
| `generate_comparison_report(rfq_id, format)` | 4 | Deterministic | XLSX/CSV |
| `draft_purchase_order(rfq_id, supplier_id)` | 5 | LLM drafts / code structures | Requires a recorded human selection |
| `send_purchase_order(po_id)` | 5 | Deterministic | Fails if there is no valid approval |

## Visibility rule
The agent only receives the tools valid for the request's current state
(`tools/registry.py` → `TOOLS_BY_STATE`; today only `RFQ_DRAFTING` has tools).

## Deterministic rules (not tools)
- `decide_next_action(request)` — `rules/next_action.py` ✅
- `normalize_unit(raw)` — `rules/units.py` ✅

## Human-only actions (never tools) — `workflow/approvals.py`
- `edit_rfq`, `approve_rfq`, `reject_rfq` ✅ (named human required; approval bound to the content hash)
