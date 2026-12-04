# Architecture — code map

> Where everything lives. If you add a file that does not fit here, update this map.

## Golden rule
Each responsibility has exactly ONE place:

| Question | Where |
|---|---|
| What shape does the data have? | `src/procurement_agent/models/` |
| What does each tool do (the real logic)? | `src/procurement_agent/tools/` |
| How does the agent see each tool (name, description, schema)? | `src/procurement_agent/tools/registry.py` (from Phase 2) |
| Where is the LLM called? | `src/procurement_agent/llm/client.py` — the only file importing `anthropic` |
| What do we tell the LLM? | `src/procurement_agent/llm/prompts/*.md` — readable text prompts |
| What does code decide without the LLM? | `src/procurement_agent/rules/` |

## Tree

```
src/procurement_agent/
├── models/                 Pydantic contracts (no logic)
│   ├── enums.py            Unit, Currency, SupplierCategory, IncotermRule, ApprovalStatus, Priority, NextAction
│   ├── request.py          PurchaseRequest, LineItem, Incoterm
│   ├── decision.py         ActionDecision (action + reasons)
│   ├── inbound.py          InboundDocument (file converted to text + metadata)
│   ├── rfq.py              Case, CaseState, Rfq (+ content_hash), ApprovalRecord, AuditEvent
│   ├── extraction.py       ExtractedRequest: what the LLM returns (tolerant, "" = not stated)
│   └── supplier.py         Supplier
├── tools/                  The real tools: plain Python functions, same names as in tools.md
│   ├── intake.py           parse_inbound_message, extract_purchase_request      (Phase 1)
│   ├── suppliers.py        load_suppliers, search_suppliers                     (Phase 2)
│   ├── rfq.py              start_rfq_drafting, search_suppliers_for_case, draft_rfq,
│   │                       submit_rfq_for_approval, send_rfq (hash check), render_rfq_message
│   └── registry.py         Name + description + schema of each tool, per state  (Phase 2)
├── llm/
│   ├── client.py           Claude call (messages.parse → Pydantic). Nothing else calls the API.
│   └── prompts/
│       └── extract_purchase_request.md
├── rules/                  Deterministic business logic
│   ├── next_action.py      decide_next_action (5-step rule)
│   └── units.py            normalize_unit: written aliases (pcs, kg, m³...) → Unit
├── workflow/               Orchestration steps called by the CLI (code decides the order)
│   ├── intake.py           intake_file → Case (INTAKE_DONE) + audit; delete_case
│   ├── approvals.py        HUMAN ONLY: edit_rfq, approve_rfq, reject_rfq (never agent tools)
│   ├── rfq.py              manual_draft: a human acting as the agent until task 6
│   └── status.py           next_step(case): hint shared by the CLI and the sandbox
├── cli.py                  `procure` CLI: parse, intake, list, show, suppliers, draft-rfq, edit, approve, reject, send, outbox, audit, delete (+ one command per new step)
├── store.py                CaseStore: runtime/cases/<id>.json + append-only runtime/audit.jsonl
└── config.py               BuyerConfig: loads config/buyer.json (sites → country, currency, incoterm, limits)
```

## Outside `src/`
- `config/buyer.json` — buyer settings (company sites, currency per country, DAP, response days, 2–4 suppliers)
- `data/suppliers.json` — simulated supplier database (29 fictitious suppliers, 1 inactive)
- `sandbox/` — local Streamlit UI to watch the flow step by step (`SPEC.md`, `app.py`); no business logic, calls the same functions as the CLI
- `demo/requests/` + `demo/README.md` — fictitious requests (one per intake action) and the step-by-step walkthrough
- `scripts/try_intake.py` — one-shot intake on any file (no case created)
- `scripts/run_intake_eval.py` — intake eval against `resources/examples/` (calls the real LLM; results in `output/`)

## Phase 1 flow (no agent yet)
In Phase 1 there is no agent *choosing* tools: code calls the functions in a fixed order.
The LLM is used at a single point (extraction).

```
file ──► tools/intake.parse_inbound_message      (code)
     ──► tools/intake.extract_purchase_request   (LLM via llm/client.py + .md prompt, then validation)
     ──► rules/next_action.decide_next_action    (code)
     ──► PurchaseRequest + ActionDecision
```

## From Phase 2: the agent
- The state machine decides which tools are available.
- `tools/registry.py` exposes those tools to the LLM (name, description, schema generated from Pydantic).
- When the LLM requests a tool, the registry calls the real function in `tools/`.
- Human actions (approve, reject, select) are NOT in the registry.
