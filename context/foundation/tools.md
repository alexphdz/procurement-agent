# Agent tools

> Draft agreed in the initial conversation. Each tool's input/output schema is detailed in the phase that implements it.
> Deterministic = no LLM. Human actions (approve, reject, select) are NOT agent tools.

| Tool | Phase | Type | What it does |
|---|---|---|---|
| `parse_inbound_message(path)` | 1 ✅ | Deterministic | txt/eml/pdf/xlsx/json → `InboundDocument` (`tools/intake.py`) |
| `extract_purchase_request(doc, llm)` | 1 ✅ | LLM + validation | → `PurchaseRequest` (`tools/intake.py`) |
| `search_suppliers(filters)` | 2 | Deterministic | Filters suppliers (category, location, lead time) |
| `draft_rfq(request_id, supplier_ids)` | 2 | LLM drafts / code structures | RFQ draft |
| `submit_rfq_for_approval(rfq_id)` | 2 | Deterministic | Moves the RFQ to awaiting approval |
| `send_rfq(rfq_id)` | 2 | Deterministic | Fails if there is no valid approval |
| `ingest_quote(payload)` | 3 | LLM + validation | → `Quote` linked to RFQ + supplier |
| `get_quote_status(rfq_id)` | 3 | Deterministic | Received count, min/max, deadline |
| `compare_quotes(rfq_id)` | 4 | Deterministic | Table + scores + non-comparable quotes |
| `generate_comparison_report(rfq_id, format)` | 4 | Deterministic | XLSX/CSV |
| `draft_purchase_order(rfq_id, supplier_id)` | 5 | LLM drafts / code structures | Requires a recorded human selection |
| `send_purchase_order(po_id)` | 5 | Deterministic | Fails if there is no valid approval |

## Visibility rule
The agent only receives the tools valid for the request's current state.

## Deterministic rules (not tools)
- `decide_next_action(request)` — `rules/next_action.py` ✅
- `normalize_unit(raw)` — `rules/units.py` ✅
