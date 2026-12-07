# Domain decisions (current)

> What is decided for the pre-MVP. Changing anything here requires the user's confirmation.

## Inputs
- Channels to emulate: plain-text email, direct message to the agent, email with PDF attachment, standalone PDF.
  Benchmark formats: txt, eml, pdf, xlsx, ERP json.
- Hybrid extraction: code gets the text (email parsing, `pdfplumber`, `openpyxl`) → the LLM turns it into a Pydantic model → code validates with business rules.
- The same applies to supplier quotes.

## Simulated data
- Suppliers in JSON (a real DB in later versions).
- RFQ/PO sending and the quote-response webhook: simulated.

## Internal request (PurchaseRequest)
- Carries no currency or incoterm: they are set when building the RFQ, from the buyer's config.
- Fields: request_id, requested_on, department, requester, delivery_site, cost_center, requisition_approval, priority, business_reason, contract_reference, spec_gaps, spec_suggestions.
- `quantity` and `required_by` are optional: if missing they are listed as missing, never invented.
- `department`: if not stated, it may be derived from the signature/role or the sender (low risk, does not affect the action).
- `priority`: URGENT only if the document marks it; otherwise NORMAL.
- Unit: if none is written and the quantity counts discrete items ("12 chairs"), `EA`; measured goods without a unit stay missing.
- Two levels of specification feedback:
  - `spec_gaps` (BLOCKING → CLARIFY): objective gaps only — something referenced but not attached, the requester says "TBD/not specified", or an empty spec field in a form.
  - `spec_suggestions` (NON-BLOCKING): the LLM's opinion on what a supplier will ask; shown to the buyer at RFQ review.
- Two different approvals: `requisition_approval` (requester side, read from the document, gates sourcing) vs the buyer's RFQ approval (`Case.approval`, gates sending).
- Next action decided by code: CANCELLED → DO_NOT_SOURCE; missing fields/spec_gaps → CLARIFY; not approved → HOLD_FOR_APPROVAL; contract reference → CONTRACT_RELEASE; otherwise → RFQ.

## Currency
- One base currency per RFQ (buyer's config).
- Quote in another currency → `not comparable: currency`. No FX conversion for now.

## Items
- A request may have several items; all are awarded to a single supplier.
- Item: description, quantity, unit (enum: EA, KG, L, M, M3, ROLL, KIT, BOX, LICENSE, TRIP, SAMPLE, PALLET_MONTH; unrecognized → missing), specifications (text), optional internal code.
- Supplier that does not quote every item → quote marked `incomplete`.

## Incoterms
- Two fields: rule (enum, the 11 Incoterms 2020 rules: EXW, FCA, FAS, FOB, CFR, CIF, CPT, CIP, DAP, DPU, DDP) + named place (text, required).
- The RFQ sets the desired incoterm; the quote declares the offered one.
- Different rule or place than requested → `not comparable: incoterm`. No price adjustment between incoterms.

## Quote (minimum)
- Price per item + extra cost lines (freight, tooling, other) that add up to the total.
- Lead time in total days.
- Validity (date); expired → flagged.
- Payment terms as free text (not scored).

## Comparison
- Non-comparable quotes appear in the table with their reason, outside the ranking.
- Parameters: `min_quotes` (default 2) to start comparing, `max_quotes` closes reception, `response_deadline` closes with whatever arrived if the minimum is met.
- The comparison is updated with each new quote; it is FINAL only when reception closes.
- Criteria with configurable weights (price, lead time, spec compliance); deterministic calculation.
- Output formats configurable in `config/buyer.json` (`comparison_formats`: XLSX, DOCX, PDF; default XLSX).
- Comparable = valid quote without currency/incoterm/unit mismatch, incomplete or expired; LATE stays comparable with a warning.
- Score: price 70 % (lowest total / total) + lead time 30 % (shortest / lead); total = unit price × RFQ quantity + extra costs. Ties → lower total, then supplier ID.
- No LLM in the comparison; the summary sentence is a code template.

## Purchase order
- Supplier selection is human only; any choice other than rank 1 needs a written reason.
- PO content (number, lines, prices, totals, terms, delivery, cost center) comes from code and the
  selected quote; a non-comparable quote keeps its quoted terms with warnings for the approver.
- The LLM writes only the PO cover message. Approval bound to the PO content hash, as for RFQs.
- PO documents in `purchase_order_formats` (XLSX, DOCX, PDF; default PDF).

## Out of scope (for now)
Price breaks/MOQ, production vs transit lead time, per-item award to several suppliers, FX conversion, per-field text evidence.

## Audit
- The agent's proposal and the human-approved/corrected version are stored separately
  (basis of the eval feedback loop; see `context/foundation/eval-set.md`).
