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
│   ├── enums.py            Unit, Currency, IncotermRule, ApprovalStatus, Priority, NextAction
│   ├── request.py          PurchaseRequest, LineItem, Incoterm
│   ├── decision.py         ActionDecision (action + reasons)
│   ├── inbound.py          InboundDocument (file converted to text + metadata)
│   ├── extraction.py       ExtractedRequest: what the LLM returns (tolerant, "" = not stated)
│   └── supplier.py         Supplier
├── tools/                  The real tools: plain Python functions, same names as in tools.md
│   ├── intake.py           parse_inbound_message, extract_purchase_request      (Phase 1)
│   ├── suppliers.py        search_suppliers                                     (Phase 2)
│   ├── rfq.py              draft_rfq, submit_rfq_for_approval, send_rfq         (Phase 2)
│   └── registry.py         Name + description + schema of each tool, per state  (Phase 2)
├── llm/
│   ├── client.py           Claude call (messages.parse → Pydantic). Nothing else calls the API.
│   └── prompts/
│       └── extract_purchase_request.md
├── rules/                  Deterministic business logic
│   ├── next_action.py      decide_next_action (5-step rule)
│   └── units.py            normalize_unit: written aliases (pcs, kg, m³...) → Unit
└── suppliers.py            Loads data/suppliers.json (moves to tools/suppliers.py in Phase 2)
```

## Outside `src/`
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
