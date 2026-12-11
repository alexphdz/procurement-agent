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
│   ├── comparison.py       Comparison, ComparisonRow, ReportFormat, Notification
│   ├── purchase_order.py   SupplierSelection, PurchaseOrder, PoLine, content_hash (shared with Rfq)
│   ├── quote_extraction.py ExtractedQuote: what the LLM returns from a supplier reply
│   ├── quote.py            WebhookPayload, Quote, QuotedItem (unit_price), CostLine, QuoteFlag/QuoteIssue
│   ├── rfq.py              Case (+ quotes, current_quotes), CaseState, Rfq (+ content_hash), ApprovalRecord, AuditEvent
│   ├── extraction.py       ExtractedRequest: what the LLM returns (tolerant, "" = not stated)
│   └── supplier.py         Supplier
├── tools/                  The real tools: plain Python functions, same names as in tools.md
│   ├── intake.py           parse_inbound_message, extract_purchase_request      (Phase 1)
│   ├── quotes.py           match_quote (RFQ id + invited sender), extract_quote (LLM + normalize)
│   ├── purchase_order.py   build_purchase_order (code), send_purchase_order (hash check), render_po_message
│   ├── suppliers.py        load_suppliers, search_suppliers                     (Phase 2)
│   ├── rfq.py              start_rfq_drafting, search_suppliers_for_case, draft_rfq,
│   │                       submit_rfq_for_approval, send_rfq (hash check), render_rfq_message
│   └── registry.py         TOOLS (name, description, Pydantic input, handler), TOOLS_BY_STATE,
│                           api_tools(state) → what the LLM sees, execute() → runs a call
├── agent/
│   └── rfq_agent.py        run_rfq_agent: hand-written tool-use loop (state-gated, trajectory saved)
├── llm/
│   ├── client.py           Claude calls: extract (messages.parse) and run_turn (tool use). Only API caller.
│   │                       Model and max tokens from env: PROCURE_LLM_MODEL, PROCURE_LLM_MAX_TOKENS.
│   ├── usage.py            AI cost: usage_scope (purpose/case/run), UsageLog (runtime/usage.jsonl), summarize
│   └── prompts/
│       ├── extract_purchase_request.md
│       ├── rfq_agent.md
│       ├── extract_quote.md
│       ├── po_cover_message.md
│       └── simulate_supplier_reply.md   (simulation only)
├── rules/                  Deterministic business logic
│   ├── next_action.py      decide_next_action (5-step rule)
│   ├── comparison.py       compare_quotes: comparable, totals, on time, 70/30 score, ranking, summary
│   ├── quote_flags.py      flag_quote: incomplete, currency/incoterm/unit mismatch, expired, late
│   ├── reception.py        quote_status: open / closed / insufficient (min quotes, deadline)
│   ├── guards.py           injection markers, number grounding, RFQ message guard, clean_for_prompt
│   ├── parsing.py          parse_number, parse_int, parse_date, blank_to_none (LLM text → values)
│   └── units.py            normalize_unit: written aliases (pcs, kg, m³...) → Unit
├── workflow/               Orchestration steps called by the CLI (code decides the order)
│   ├── intake.py           intake_file (+ replace, on_step progress) → Case + audit; delete_case
│   ├── approvals.py        HUMAN ONLY: edit_rfq, approve_rfq, reject_rfq (never agent tools)
│   ├── quotes.py           receive_quote_webhook (match → extract → flag → store → close), close_reception_if_due
│   ├── selection.py        HUMAN ONLY: select_supplier (reason required unless rank 1)
│   ├── purchase_order.py   draft_purchase_order (code + LLM cover text), HUMAN: edit/approve/reject PO
│   ├── pipeline.py         run_pipeline (intake → agent → approval gate), approve_and_send
│   └── status.py           next_step(case): hint shared by the CLI and the sandbox
├── cli.py                  `procure` CLI: costs, serve, inbox, reprocess, run, simulate-replies, quotes, compare, select, po, approve-po, reject-po, parse, intake, list, show, suppliers, draft-rfq, edit, approve, reject, outbox, audit, delete (+ one command per new step)
├── store.py                CaseStore: runtime/cases/<id>.json + append-only runtime/audit.jsonl;
│                           lock(case_id): per-case exclusive lock for concurrent events
├── reports/                Same tables rendered in every configured format
│   ├── common.py           Table, ReportTables, format_cell, write_report (renderer registry)
│   ├── comparison_report.py  comparison tables → write_comparison_reports
│   ├── purchase_order_report.py  PO tables → write_purchase_order_documents
│   └── xlsx.py · docx.py · pdf.py   one renderer per format
├── mail/                   Real email (Phase 6)
│   ├── addresses.py        buyer/reply addresses (pa-alexis+<token>@quoly.app), test inboxes
│   ├── senders.py          deliver(): outbox record + Mailgun (mailgun mode), allowlist, attachments
│   ├── attachments.py      inbound attachments: multipart or Mailgun URLs → limits → saved → text
│   └── inbound.py          signed webhook: signature, replay, not-ours, dedup, inbox;
│                           token → quote · buyer address → request | ignored_sender | reply; reprocess
├── server.py               FastAPI: POST /webhooks/mailgun/inbound, GET /health (`procure serve`)
├── simulation/             THE OUTSIDE WORLD, not the agent (sandbox, CLI, evals)
│   └── suppliers.py        choose_facts (code, seeded, quirks) → write_reply (LLM text) → simulate_replies
└── config.py               BuyerConfig: loads config/buyer.json (sites → country, currency, incoterm, limits)
```

## Outside `src/`
- `config/llm_prices.json` — USD per million tokens per model (input, output, cache); no prices in code
- `config/buyer.json` — buyer settings (company sites, currency per country, DAP, response days, 2–4 suppliers)
- `data/suppliers.json` — simulated supplier database (31 fictitious suppliers, 1 inactive)
- `sandbox/` — local Streamlit UI to WATCH the agent (observation only, `SPEC.md`, `app.py`); no business logic
- `demo/requests/` + `demo/README.md` — fictitious requests (one per intake action) and the step-by-step walkthrough
- `scripts/try_intake.py` — one-shot intake on any file (no case created)
- `scripts/run_injection_eval.py` — adversarial prompt-injection eval (resisted / detected / breached)
- `scripts/run_quote_eval.py` — quote reading eval on simulated replies (ground truth = simulator facts)
- `scripts/run_rfq_eval.py` — RFQ agent eval on the benchmark's RFQ cases (real LLM; `output/`)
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

## Phase 2 flow: the RFQ agent
```
run_pipeline(file)
  intake (Phase 1) ──► action RFQ? ──► run_rfq_agent
     loop: llm.run_turn(prompt, messages, registry.api_tools(case.state))
           → tool_use → registry.execute → tools/rfq.py → result back to the LLM
     search_suppliers → draft_rfq → submit_rfq_for_approval   (state → RFQ_PENDING_APPROVAL)
  ⏸ human: approve_and_send (approve_rfq → send_rfq, hash checked) | reject_rfq
```
- The state machine decides which tools exist on each turn (`TOOLS_BY_STATE`); in any state
  other than `RFQ_DRAFTING` the agent gets no tools.
- Human actions and sending are NOT in the registry: the agent cannot call them.
- Every tool call (input, output, error) is saved in `Case.agent_trajectory`.

## Phase 3 flow: quotes
```
send_rfq ──► (simulated suppliers: facts by code, email by LLM) ──► receive_quote_webhook(payload)
   match_quote (RFQ id + invited sender; else rejected → audit "unmatched")
   extract_quote (LLM reads the reply; code normalizes; raw message kept)
   flag_quote (incomplete, currency/incoterm/unit mismatch, expired, late)
   quote_status → RECEIVING_QUOTES | QUOTES_CLOSED | QUOTES_INSUFFICIENT
```

## Phase 4 flow: comparison
```
each quote received ──► compare_quotes → DRAFT (on the case)
reception closed ──► compare_quotes → FINAL ──► write_comparison_reports (XLSX/DOCX/PDF per config)
                 ──► notification on the case + audit "comparison_ready" ──► COMPARISON_READY
```
No LLM in this phase: comparability, totals, scores, ranking and the summary are code.

## Phase 5 flow: purchase order
```
COMPARISON_READY ──⏸ human: select_supplier (reason unless rank 1)──► SUPPLIER_SELECTED
  draft_purchase_order: build_purchase_order (code) + cover text (one LLM call) ──► PO_PENDING_APPROVAL
  ⏸ human: approve_and_send_po (approve_po → send_purchase_order, hash checked) | reject_po
  ──► PO_SENT: outbox email + PO documents (purchase_order_formats)
```

## Phase 6 flow: real email (test phase)
```
send_rfq → deliver(): From pa-alexis@quoly.app, Reply-To pa-alexis+<token>@quoly.app (one per supplier)
   → Mailgun → test inbox (Gmail) → supplier replies
   → Mailgun forwarding rule pa-*@quoly.app (Store message) → POST /webhooks/mailgun/inbound
   → signature ✓, ours ✓, new Message-Id ✓ → inbox → token → case + supplier → quote workflow
```
`email.mode` (config, overridden by PROCURE_EMAIL_MODE): simulated (default, offline) | mailgun.

## Phase 7 flow: purchase requests by email
```
email to pa-alexis@quoly.app (no token) → webhook → inbox
  reply to one of our emails (In-Reply-To ∈ sent Message-Ids) → "reply"
  sender not in email.allowed_requesters → "ignored_sender" (no LLM; `procure reprocess` after allowing)
  otherwise → document_from_payload → run_document_pipeline (intake → agent) → "request"
```

## Phase 9: prompt-injection defenses
- Untrusted text (emails, attachments, requester text in the agent brief) is wrapped in
  `<untrusted_document>` tags, cleaned (no control chars or role tags) and bounded.
- Code checks hold even if the model is fooled: quote prices/costs and request quantities must be
  written in the source text (UNGROUNDED_VALUE / missing); the RFQ message cannot contain links,
  emails or phones; text addressed to the AI is flagged SUSPICIOUS_CONTENT / security_flags.

## Phase 10: AI cost tracking
Every response of `ClaudeLLM` (extract and run_turn) appends a record to `runtime/usage.jsonl`:
model, purpose, case, run, tokens, latency, cost (from `config/llm_prices.json`). Call sites set
`usage_scope(purpose=…, case_id=…)`; the request extraction runs before the case exists and is
linked to it afterwards. `procure costs [--case|--run]`; eval scripts print their run cost.

## Concurrency
There is no long-lived agent per case: each event (CLI command, sandbox button, inbound email)
loads the case, advances it one step and saves it; between events nothing runs. Events on
different cases run in parallel; events on the same case are serialized by `CaseStore.lock`
(webhook quote processing, deadline close, case creation).

## Phase 11: follow-ups (corrections, duplicates, cancellations)
`workflow/follow_ups.route_document`: a document (email or file) that names exactly one existing
case ID is a follow-up; otherwise a new request. The LLM classifies it (`prompts/follow_up.md`);
code applies it under the case lock: before the RFQ is sent corrections update the request
(previous version in `request_history`), recompute the decision and re-draft the RFQ; after that
nothing changes and the buyer is notified. Corrected numbers must be written in the message.

## Phase 12: deadline scheduler
`workflow/deadlines.check_deadlines` closes quote reception of every case in RFQ_SENT /
RECEIVING_QUOTES whose response deadline has passed (existing closing rule, under the case lock).
`procure serve` runs it every `deadline_check_minutes`; `procure check-deadlines` runs it once.

## Phase 13: buyer UI
`procure serve` also serves the buyer app (since UI-05 the React UI in `frontend/`, at `/ui`; `/`
and `/app` redirect there) and its JSON API at `/api` (`web/api.py`). `web/views.py` derives what the buyer sees (column,
status in words, next step, progress steps, activity text). Human gates call the same workflow
functions as the CLI; slow work runs in background jobs. Live work: `workflow/jobs.py`
(job files in runtime/jobs/ + `.busy` markers written by `CaseStore.lock`). The page polls every 2 s.

Draft PO: `render_purchase_order_draft` renders the current PO on demand (never stored) with a
"DRAFT - NOT VALID" title and PDF watermark; `/api/cases/<id>/po-draft?format=` while PO_PENDING_APPROVAL.

## Phase 14: invite more suppliers
`workflow/invitations.invite_suppliers`: from RFQ_SENT / RECEIVING_QUOTES / QUOTES_INSUFFICIENT /
COMPARISON_READY the buyer's "Approve and send" creates a new RFQ version (more suppliers, new
deadline) approved on its hash, sends only to the new suppliers (`send_rfq(only=…)`), keeps the
quotes and reopens reception (comparison back to DRAFT). Rolls back if nothing could be sent.
Candidates: the RFQ's searched category. Suppliers typed by hand: `tools/suppliers.add_supplier`
→ `runtime/suppliers_added.json` (IDs SUP-A###), merged by `load_suppliers`. CLI `procure invite`.

## Phase 15: request changes and correct the request
`workflow/changes.py`: `request_rfq_changes` (RFQ_PENDING_APPROVAL → agent reruns with the previous
draft + the buyer's comment as `revision` brief → new draft), `request_po_changes` (only the cover
message, `prompts/po_cover_revision.md`), `choose_another_supplier` (back to COMPARISON_READY).
Records: `Case.change_requests`. `workflow/corrections.py`: the buyer corrects the request until
the RFQ is sent — typed edits validated by code (`check_correction`) or a corrected document read as
a follow-up of the case; answered spec gaps are removed (`resolve_gaps`); marking the requisition
APPROVED needs an evidence note. Both reuse `apply_request_update` (back to the analysis, redraft).

## Phase 16: questions to the requester
`workflow/questions.py`: a CLARIFY case gets questions drafted automatically (pipeline and after a
correction that still leaves gaps): code lists missing fields and open spec gaps
(`questions_needed`); the LLM (`prompts/requester_questions.md`) writes greeting/closing and
phrases each item (same count, retried once, else the original list). Requester email: request
email sender, else `runtime/requesters.json`, else typed by the buyer. `send_questions` = the
buyer's approval (hash) + email with a reply token (`Case.questions`). Inbound: a reply to that
token from the requester is applied with `correct_request_from_document`; other senders ignored.

## Phase 17: buyer chat (central agent)
`chat/agent.py` runs a tool-use loop (`prompts/chat_agent.md`) with `chat/tools.py`: read tools
(`list_cases`, `get_case` — structured, no raw emails, incl. `allowed_actions` and
`invite_candidates` — `get_ai_costs`) and `propose_*` tools that only create a proposal card
(`chat/actions.py`: validated when proposed and again on Confirm; never approves or sends).
Confirm runs the same workflow functions as the UI in a background job and posts "✓/✗" in the
chat. History and proposals: `runtime/chat.json` (`chat/store.py`). Focus = the case page open.
API: `/api/chat`, `/api/chat/proposals/<id>/confirm|cancel`; UI: right-hand panel.
Decision cards (17b): `chat/decisions.py` — `show_decision_card` builds the card for the human
gate the case waits for (approve RFQ / choose supplier / approve PO / send questions) with
code-built facts and a content hash; Confirm re-checks the hash (EXPIRED if the draft changed)
and runs the same functions as the case page. `show_files` lists the case documents. Rejecting
a draft stays on the case page.

## Phase 18: database
`open_store()` (store.py) returns `db.store.PgCaseStore` when DATABASE_URL is set (PostgreSQL 16 +
pgvector, `docker-compose.yml`), else the JSON-file `CaseStore`; both have the same methods (cases,
audit, `log_email`/`update_email`/`read_emails`, requester directory, `chat()`, `usage_log()`),
checked by `tests/test_storage_contract.py` on both. Schema in `db/schema.py` (every table has
organization_id), migrations with Alembic (`db/migrations`), `procure db migrate|import-runtime|
status`. Case locks are Postgres advisory locks. Every email in/out is logged
(`email_messages`) next to the existing inbox/outbox files. Guide: `docs/database.md`.

## Phase 19: supplier directory
`load_suppliers()` reads the directory through the store: Postgres `suppliers` table (seeded from
`data/suppliers.json` when empty) or, with files, `data/suppliers.json` + `runtime/suppliers_added.json`.
`tools/supplier_import.py` reads Excel/CSV (EN/ES headers and category names), previews every row
(add/update/unchanged/reject + reason) and `apply_import` saves. API `/api/suppliers*`, UI page
`#/suppliers`. Sample file: `demo/suppliers_sample.csv`.

## Phase 20: purchase memory
`memory/embeddings.py` (Bedrock Cohere Embed Multilingual v3; `FakeEmbedder` in tests),
`memory/history.py`: price records from FINAL comparisons and sent POs
(`record_case_prices_safely`), Excel/CSV import with preview, labelled demo history,
`find_similar` (pgvector cosine, cutoff max(0.55, best−0.10), stats by code over the same unit and
currency only), `attach_history` (baseline per RFQ item on `Comparison.history`, each
`ComparisonRow.history` vs median/last). Chat tool `find_similar_purchases`; History page;
`procure memory stats|demo|backfill|import|search`; eval `scripts/run_memory_eval.py`.
Concurrency: `CaseStore.lock` is reentrant per thread; the RFQ agent and request-changes merge
their notes into the latest case; the API refuses human decisions while a job works on the case.

## V1-01: supplier replies outside the flow
Quotes that did not reach a reply address go through the same path as emailed ones
(`workflow/quotes._receive_locked`: extraction → flags → comparison), marked with
`Quote.source` (EMAIL / FORWARDED / ENTERED) and `Quote.added_by`.
- Forwarded: `mail/inbound._forwarded_quote` runs first for messages to the buyer address. Only
  senders in `email.buyer_addresses` are trusted; the RFQ ID gives the case and
  `mail/forwarded.forwarded_sender` (Gmail EN/ES, Outlook, Apple Mail blocks) gives the original
  sender, matched to an invited supplier (test inboxes compared exactly, real addresses without
  +tags). No match → `rejected` with the reason; no RFQ ID → the request path as before.
- Entered: `POST /api/cases/{id}/quotes` (supplier, text and/or file) → `add_buyer_quote`.
- Accepted until a supplier is chosen. On a closed reception (COMPARISON_READY /
  QUOTES_INSUFFICIENT) it stays closed: `quote_status(closed=True)` + `_finalize_comparison`
  redo the FINAL comparison and reports. Supplier emails still cannot reopen a closed reception.

## V1-02: forwarded purchase requests
`mail/inbound.document_from_payload` uses `mail/forwarded.forwarded_sender`: for a forwarded
email the document's `From` (and `case.inbound.metadata["from"]`) is the original sender and
`forwarded_by` the forwarder, so questions to the requester go to the original sender. Who may
forward is unchanged (allowed requesters); the extraction prompt (rule 14) takes the requester
from the forwarded message. The case page shows "Forwarded by …".

## V1-03: fixes from the 2026-12-09 test
- Declines: `ExtractedQuote.declined` (prompt rule 10) → `Quote.status = DECLINED` (no flags,
  counts as replied, comparison reason `DECLINED`). A reply with prices is never a decline.
- Validity: `ExtractedQuote.valid_days`; `tools/quotes._to_quote` sets `valid_until` = received
  date + days when no date is written.
- `workflow/quotes.close_reception_now` (button "Close reception now",
  `POST /api/cases/{id}/close-reception`): same outcome as a deadline close, audit
  `reception_closed_by_buyer`.
- Job results: `JobTracker.finish/status` (`runtime/jobs/results/`), `GET /api/jobs/{id}`; the UI
  follows a new request's job and says whether a case was created or it was a follow-up.

## V1-04: companies, members and sign-in
- `tenancy.py`: the current company (and member) is a context variable set per web request
  (session cookie, `web/auth_api.SessionMiddleware`), per inbound email (its mailbox,
  `server.company_for_mailbox`) and per background job (`tenancy.bound`). `open_store()` and
  `load_buyer_config()` read it, so the rest of the code is unchanged.
- Files per company: `store_for(base, org)` → the first company keeps `runtime/`, others
  `runtime/orgs/<id>/`. Rows in PostgreSQL carry `organization_id` (since Phase 18).
- Settings per company: `organizations.settings` (buyer.json shape) or the file; the company's
  name, mailbox and member emails (trusted forwarders, V1-01) are overlaid by `config._company_settings`.
- `accounts.py` (models, `FileAccounts`) and `db/accounts.py` (`PgAccounts`, migration 0004:
  `organizations.mailbox/active`, `login_links`, `sessions`): tokens stored only as SHA-256.
- `auth.py`: link requests (same answer for unknown emails, 5 per hour), single-use 15-minute
  links, 30-day sessions, switch company, invitations, roles (at least one active admin).
- Web: `/api/auth/*` (request-link, me, logout, switch), `/auth/verify` (sets the HttpOnly
  cookie), `/api/team*` (admins). UI: sign-in page, user menu, Team page.
- Decisions are signed with the member's name. Deadlines run for every company.
- `create_app(auth=None)`: on for the real app, off when a test injects its store;
  `procure org` CLI creates companies, settings, members and sign-in links.

## V1-05: buyer notifications by email
`notify.py`: `CaseStore.append_audit` (files and PostgreSQL) calls `notify.on_audit` after writing
the event (single hook, never raises). Events that need the buyer (`DEFAULT_EVENTS`; company
settings `notifications.events/enabled/extra_to`) become one email to every active member of the
company with a link `APP_BASE_URL/ui/#/cases/<id>`; messages built by code. Records in
`<company root>/notifications/log.json` (dedup by the event's hash, status, attempts, error);
failures are retried by the serve loop (max 3 tries). Simulated mode writes to
`notifications/outbox/`, Mailgun mode sends from `pa-notify@<domain>`.
`procure notify test|list`.


## UI-01: design system in code (official UI)
`frontend/` (React 19 + TypeScript + Vite; `npm install`, `npm run dev|build|test|typecheck`).
`src/design-system/quomp/` holds verbatim copies of the QUOMP design system (tokens.css/json,
bundle.css with the `q-` Instrument and `qx-` App classes, fonts, logos, Lucide icons; origin and
checksums in `SOURCE.md`; never edited here). `app.css` adds only what a live app needs (viewport
shell, fixed overlay layers, focus rings). `components/` are typed React components that map
product states to the design system's grammar (StepStatus → segment classes, Situation, AgentField
patterns…), so screens never write `q-`/`qx-` classes. `format.ts` = the data formats of
`docs/ui-functional-spec.md` §17. `src/catalog/` renders every component in each state
(`#/design-system`). Icons: `npm run icons` regenerates `icons.generated.ts` from the SVG files.
FastAPI serves `frontend/dist` at `/ui` when it is built (`web/api.mount_official_ui`; without a
build `/ui` answers how to make one).

## UI-02: access, frame, Cases home, New request (official UI)
`frontend/src/app/`: `api.ts` (typed client; a 401 fires `procure:session-ended`), `session.tsx`
(session + the board polled every 2 s, offline time, "just changed" cases), `route.ts` (hash
routes `#/`, `#/cases?stage=`, `#/login`, `#/design-system`), `cases.ts` (pure view logic:
situation per case, pipeline ticks, decision figures, home sections), `Frame.tsx` (rail, top bar,
switching company) and `screens/` (SignIn, Home, AllCases, Activity, NewRequest). Backend support:
board cards carry `title_main`, `more_items`, `updated_at`, `deadline` and `figures` (the numbers
of the decision, `views.figures`); activity events carry `who` and `decision`; a sign-in link asked
with `ui: true` carries `&ui=1` and `/auth/verify` lands in `/ui`. Case, suppliers, history, team
and assistant came in UI-03…05.

## UI-03: case screen (official UI)
`frontend/src/app/case/`: `types.ts` (the case detail as the screen reads it), `api.ts` (the human
gates), `model.ts` (pure: which "now" block per state, replies per invited supplier, check notes,
PO split, record tab), `views/` (Status: working, questions sent, check, closed; Decisions:
questions, approve RFQ; Commercial: waiting for quotes, choose, approve PO), `dialogs.tsx` (add a
quote, invite, close reception, correct, reject), `CaseRecord.tsx` (nine sections) and
`CaseScreen.tsx` (polls the case every 2 s; drops a stale decision when someone else decided).
Backend: the case detail carries `outgoing` (the RFQ/PO email exactly as rendered by code, with
each supplier's subject), `supplier_info` (name and the address really used) and `min_quotes`.

## UI-04: suppliers, purchase history, team (official UI)
`frontend/src/app/directory/`: `api.ts` (suppliers, memory and team endpoints), `Suppliers.tsx`
(directory, edit dialog, two-step import preview; `categoryLabel` turns `industrial_mro` into
"Industrial MRO"), `History.tsx` (stats, search, import, demo history) and `Team.tsx` (members,
roles, activation, invitation). Routes `#/suppliers`, `#/history`, `#/team`. Only the assistant
still opens in `/app`.

## UI-05: assistant (official UI)
`frontend/src/app/chat/`: `Assistant.tsx` (the panel: focus on the open case or all cases,
messages with bold-only formatting, thinking, refusal, proposals and decision cards that confirm
through `/api/chat/proposals/{id}/confirm|cancel`) and `context.tsx` (open/closed, remembered per
browser; `body.chat-open` narrows the screen). Every screen of the buyer UI exists in `/ui`, which replaced the old `/app` (removed:
`web/static/`). `/` and `/app` redirect to `/ui/` and keep the `#/…` route, so old links still open;
sign-in links and notification emails point to `/ui`.

## UI-06: calm, responsive; conversations
Responsive rules live in `frontend/src/design-system/app.css` as container queries on `.qx-body`
(the room the screen really has). Chat conversations (`chat/store.conversation`): messages share a
`focus` (a case or none); a system line "New conversation" starts over; the chat agent gets at most
12 messages of the same conversation from the last 6 hours. `POST /api/requests` takes an optional
`approved_by`, appended to the document as an explicit approval line (`web/api._with_approval`).
