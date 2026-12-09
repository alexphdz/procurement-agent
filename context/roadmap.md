# Roadmap (pre-MVP)

**Pre-MVP complete (2026-12-07): the whole flow runs end to end.**

One active phase at a time. Each phase is a feature in `specs/` with its spec, plan and tasks.

| Phase | Goal | Deliverable |
|---|---|---|
| 0. Foundations ✅ | Structure, rules, Pydantic models, simulated data | Python skeleton, supplier JSON, request examples |
| 1. Intake ✅ | Email/message/PDF/XLSX/ERP JSON → validated `PurchaseRequest` + next action | Example requests come in and go out structured |
| 2. RFQ ✅ | Autonomous agent: search suppliers, draft RFQ; human approval; simulated send | First approval gate working |
| 3. Quotes ✅ | Webhook (in-process), matching, LLM extraction, flags, reception closing; simulated suppliers | Responses linked to RFQ + supplier |
| 4. Comparison ✅ | Deterministic comparison, ranking, reports in configured formats (XLSX/DOCX/PDF), notice | Comparison table generated and notified |
| 5. Purchase order ✅ | Human selection, PO built by code + LLM cover text, approval, simulated send, documents | Complete end-to-end flow |

## Cycle per phase
1. Spec (`spec.md`) → user review
2. Plan (`plan.md`)
3. Tests first (especially approval gates and calculations)
4. Implement
5. Verify (tests + manual check)
6. Close: update the sandbox UI (`sandbox/`) with the new stage, update `STATUS.md`, and choose the next phase together

## Next: database → supplier directory → purchase memory → AWS (approved 2026-12-08)
Plan: `specs/plan-database-memory-deploy.md`.
- **Phase 18 Database**: PostgreSQL 16 + pgvector (Docker locally, RDS on AWS); cases, audit, every
  email in/out, chat, AI usage, files metadata; `organization_id` everywhere; import of runtime/.
- **Phase 19 Supplier directory**: table + Excel/CSV import with preview + UI page.
- **Phase 20 Purchase memory**: price history from quotes/POs/imports, similarity search
  (Bedrock embeddings + pgvector), stats by code, "vs history" column in the comparison, chat
  tool "how much did we pay last time for something similar?".
- **Phase 21 Deployment (pilot, low cost)**: one small Lightsail/EC2 server with the same Docker
  Compose (app + PostgreSQL/pgvector + Caddy HTTPS), S3 backups, login in the app, Bedrock;
  ~7–12 USD/month. Growth path: RDS + Fargate (no code change). Plus production email, buyer
  notifications, supplier reminders.

## Backlog (outside the pre-MVP for now)
- **Search the email history** (semantic search over stored emails).
- **Supplier suggestions** from the free-text description of a request.
- **Contract release**: simulated `contracts.json` (supplier, items, price, validity, balance); validate the contract and draft the release PO with approval. Today it is only flagged `CONTRACT_RELEASE`.
- **Mandatory specs per category**: deterministic checklist (e.g. pump → flow, head, material) to detect implicit gaps without relying on the LLM.
- **Corrections and duplicates ✅ 2026-12-08**: follow-up messages update the case before the RFQ is sent, alert the buyer after; eval 4/4.
- **RFQ amendments**: after a correction on a sent RFQ, draft an amendment to suppliers (with approval).
- **AI cost tracking ✅ 2026-12-08**: every call recorded (tokens, latency, cost by purpose/case/run); `procure costs`.
- **Prompt-injection hardening ✅ 2026-12-08**: delimited data, grounding, RFQ message guard, detector, adversarial eval (10/10 resisted).
- **Email attachments ✅ 2026-12-08**: PDF/XLSX/text read for requests and quotes (OCR and DOCX later).
- **Purchase requests by email ✅ 2026-12-08**: allowed requesters, replies recognized, `procure reprocess`.
- **Real email (test phase) ✅ 2026-12-08**: Mailgun on the test email domain (addresses prefixed `pa-`), sending via API, a forwarding rule `pa-*@quoly.app` → signed webhook (FastAPI) through a tunnel, per-RFQ reply address with a random token, recipient allowlist, Message-Id dedup. Setup guide: `docs/email-setup.md`.
- **Attach an RFQ document** (PDF) to RFQ emails; PO documents are already attached.
- **Buyer chat ✅ 2026-12-08**: one central agent, focus on the open case, read tools + proposals confirmed by the buyer, background jobs report back. Next: relax confirmation for harmless actions, streaming, more tools (follow-ups, deadlines).
- **Approval stamp on documents**: print "approved by, date, verification code (content hash)" on
  the PO and on the comparison after the choice; formal e-signature later, per customer needs.
- **Questions to the requester ✅ 2026-12-08**: drafted on CLARIFY, approved by the buyer, answer by email unblocks the case.
- **Weak supplier coverage warning**: tell the buyer when no supplier really covers the category (e.g. pumps fell back to MRO suppliers).
- **Request changes + correct the request ✅ 2026-12-08**: comment → agent redrafts (RFQ) / message rewritten (PO); buyer corrects the request until the RFQ is sent; spec gaps answered unblock CLARIFY.
- **Invite more suppliers ✅ 2026-12-08**: same RFQ to more suppliers (database or typed by hand), reception reopens.
- **Draft PO download ✅ 2026-12-08**: watermarked draft in the configured formats before approval.
- **Buyer UI ✅ 2026-12-08**: board + case page at /app, live work, human gates in the browser.
- **Hold actions**: resume HOLD cases when approved (CLARIFY is covered by questions to the requester).
- **Visible result for a new request that is a follow-up**: when "+ New request" is recognized as a duplicate/correction of an existing case (e.g. a closed one), show it clearly instead of only in the activity (found while testing on 2026-12-09).
- **Edit RFQ/PO text in the UI** and dismiss reviewed notices.
- **Deadline scheduler ✅ 2026-12-08**: reception closes by itself after the deadline (`procure serve` every 15 min, `procure check-deadlines`).
- **Supplier reminders**: remind suppliers who have not replied before the deadline.
- **Jobs and database (production)**: events go to a job queue processed by workers in parallel (rate-limited), cases in a database with transactions instead of JSON files + file locks.
- **Stable webhook URL**: a fixed ngrok domain or a Cloudflare tunnel, so the Mailgun rule does not change on every restart.
- **Email in production**: hosted webhook server (no tunnel), receive-fast/process-in-queue, raw message storage + retention, bounce/complaint handling, per-client verified subdomains (`rfq.client.com`), paid Mailgun plan, secrets manager, per-tenant config in a database, SPF/DKIM/DMARC checks on inbound, a larger adversarial eval from real attempts, OCR for scanned PDFs/images, attachment virus scanning.
- **Recommendation memo**: the LLM writes the buyer a short recommendation from the computed comparison; code checks every number it mentions exists in the table.
- **Real notifications**: email/Slack to the buyer when the comparison is ready (today: entry on the case + audit).
- **Model gateway — next steps**: budgets/alerts per case or month, model routing (e.g. Haiku for
  extraction, Opus where needed) and fallback. Step 1 (cost tracking) is done.
- FX conversion, price breaks/MOQ, per-item award, per-field text evidence.
