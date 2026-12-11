# Roadmap

**Goal now: V1 (MVP), a version a real buyer can use in a pilot.**
How it works for the buyer: they forward purchase requests (e.g. from the warehouse) to their own
address, the agent does the rest, and they decide everything in the dashboard. No ERP and no
Gmail/Outlook integration in V1.

One active phase at a time. Each phase is a feature in `specs/` with its spec, plan and tasks.

## Cycle per phase
1. Spec (`spec.md`) → user review
2. Plan (`plan.md`)
3. Tests first (especially approval gates and calculations)
4. Implement
5. Verify (tests + manual check)
6. Close: update `STATUS.md` and the docs, choose the next phase together

## Built (phases 0–20, 2026-12-03 → 2026-12-09)
How each part works: `context/architecture.md` (one section per phase) and `specs/phase-*/`.
| Area | What the buyer gets |
|---|---|
| Intake | Requests by email (attachments PDF/XLSX/text) or pasted in the app → structured request + next action (RFQ, CLARIFY, HOLD, CONTRACT_RELEASE, DO_NOT_SOURCE) |
| RFQ | Agent picks suppliers and drafts the RFQ; buyer approves (hash-bound), requests changes, corrects the request or rejects |
| Email | Mailgun sending and signed webhook, per-supplier reply address with token, every email stored |
| Quotes | Replies read by the LLM, checked by code (flags), reception closes when all replied or at the deadline |
| Comparison | Deterministic ranking (70% price / 30% lead time), reports XLSX/DOCX/PDF, "vs history" column |
| Purchase order | Buyer chooses (reason if not #1), PO figures by code, watermarked draft, approval, send with documents |
| Follow-ups | Corrections, duplicates, cancellations matched to the existing case |
| Requester questions | CLARIFY → questions approved by the buyer → answer by email resumes the case |
| Invite more suppliers | Same RFQ to more suppliers, reception reopens |
| Buyer UI | Board, case page with 10 steps, live agent work, Suppliers and History pages |
| Chat | Central agent: read tools + proposals and decision cards confirmed by the buyer |
| Data | PostgreSQL + pgvector, supplier directory with Excel/CSV import, purchase memory (Bedrock embeddings) |
| Safety and cost | Prompt-injection defenses, per-case lock, audit trail, AI cost per call |

## V1 (MVP) backlog, in order
1. ✅ 2026-12-09 **Supplier replies outside the flow**: the buyer forwards a supplier reply to the agent address,
   or uploads the quote PDF / types the price on the case page. Real suppliers often answer to the
   buyer's own mailbox, by WhatsApp or by phone.
2. ✅ 2026-12-09 **Forwarded requests**: when the buyer forwards a request ("Fwd:"), the original requester and
   message are read from the forwarded body, not taken from the buyer.
3. ✅ 2026-12-09 **Fixes from the 2026-12-09 test**:
   - Supplier declines ("we cannot quote for now") → DECLINED, not an INCOMPLETE quote.
   - **Close reception now** button (compare what arrived without waiting for the rest).
   - Clear notice when "+ New request" is recognized as a duplicate/correction of an existing case.
   - "Valid 30 days" → a date counted from the reply date.
4. ✅ 2026-12-09 **Companies, users and login**: everything belongs to a company (an individual is a company of
   one); users join through memberships with 2 roles (admin, buyer); login by magic link (email,
   no passwords), 30-day session cookie, log out; admin invites teammates; companies created by
   invitation only (CLI); each company has its own inbound address and its own settings in the
   database; approvals signed by the logged-in user.
5. ✅ 2026-12-09 **Buyer notifications by email**: "something needs you" (RFQ / questions / PO to approve,
   comparison ready, too few quotes, follow-up after sending, agent failure) with a link to the
   case. Spec: `specs/v1-05-buyer-notifications/` (email only in V1).
6. **Official UI** (QUOMP design system, React + TypeScript + Vite in `frontend/`), built from the
   prototypes tagged in `docs/ui-functional-spec.md` Annex A:
   - UI-01 ✅ 2026-12-10 design system in code (tokens, fonts, logos, icons, typed components,
     catalog at `/ui/#/design-system`).
   - UI-02 ✅ 2026-12-10 sign-in, frame, Cases home (all states), all cases, activity, New request.
   - UI-03 ✅ 2026-12-10 case screen: every state, decisions with the exact outgoing email, dialogs, case record.
   - UI-04 ✅ 2026-12-10 suppliers, purchase history, team.
   - UI-05 ✅ 2026-12-10 assistant panel.
   - ✅ 2026-12-10 `/ui` replaced `/app` (redirect keeps old links; sign-in and notification links point to `/ui`; old UI removed).
7. **Production email**: send to real supplier addresses (no test allowlist), sender shown with the
   buyer's name and company, bounces handled.
8. **Deployment**: one small server with Docker Compose (app + PostgreSQL/pgvector + Caddy HTTPS),
   S3 backups, ~7–12 USD/month. Claude stays on the direct Anthropic API; Bedrock only for
   embeddings. Plan: `specs/plan-database-memory-deploy.md` (phase 22).

Pilot measures: time saved per request, RFQs approved without changes, quotes read correctly,
whether the buyer trusts the comparison.

## V2 (after the pilot, when a real buyer asks for it)
**Integrations**
- ERP: an `ErpConnector` (read requisitions, suppliers, prices; create the PO). Test first with
  Odoo in Docker, then SAP (S/4HANA OData shapes from the SAP API Business Hub sandbox), SAP
  Business One. Excel/CSV import/export is the V1 answer.
- Connect Gmail / Outlook mailboxes directly (instead of forwarding).
- Notifications on Slack and Microsoft Teams (incoming webhooks); WhatsApp.
- Sign in with Google / Microsoft.

**Workflow**
- Supplier reminders before the deadline.
- RFQ amendments after a correction on a sent RFQ.
- Contract release (validate the contract, draft the release PO). Today only flagged.
- Resume HOLD cases when approved.
- Edit RFQ/PO text in the UI; dismiss reviewed notices.
- Attach an RFQ document (PDF) to RFQ emails.
- Approval stamp on documents (approved by, date, verification code); formal e-signature later.
- Areas/teams inside a company; more roles.

**Intelligence**
- Search the email history; supplier suggestions from the request text.
- Weak supplier coverage warning (no supplier really covers the category).
- Mandatory specs per category (deterministic checklist of gaps).
- Recommendation memo (LLM text, every number checked against the table).
- Chat: relax confirmation for harmless actions, streaming, more tools.
- Model gateway: budgets/alerts, model routing, fallback.
- FX conversion, price breaks/MOQ, per-item award, per-field text evidence.

**Platform (when there are more customers)**
- Job queue with workers, RDS + Fargate, secrets manager, per-client verified email subdomains,
  inbound SPF/DKIM/DMARC checks, OCR for scanned PDFs/images, attachment virus scanning,
  self-service sign-up and billing.
