# Sandbox UI — Spec

## Goal
A temporary, minimal local web UI to **watch the autonomous agent work**: pick a request, press
Run, and see what the agent did at every stage, visually and as raw data. It is an observation
tool for testing the flow, not the product UI. It grows as the agent learns new stages.

## Principles
- **Observation only.** The user never acts as the agent (no choosing suppliers, no drafting).
  The only inputs are: which request to run, and later the human approval gate, which is a real
  human step of the product (constitution rule 3–4), not a simulation.
- **Only what is built.** Stages the agent cannot perform yet are not shown.
- **Re-runs replace.** Running the same request again replaces its case; no cleanup needed.
- **No business logic in the UI.** It only calls `procurement_agent` (same functions as the CLI).
- Shares `runtime/` with the CLI. Local only, single user, English UI text, default styling.

## Tech
Streamlit (dev dependency). Run: `uv run streamlit run sandbox/app.py`. Code: `sandbox/app.py`.

## Layout
- **Sidebar:** request source (demo requests, benchmark inputs if present, write an email,
  upload a file), preview, **▶ Run agent** button.
- **Run:** live progress of each step while the agent works (`on_step` callback), then the case.
- **Case view:** one card per stage the agent performed, each with a **Raw** toggle; a line
  saying where the flow ends and why; the audit trail (raw).

## Stages (current)
| Stage | Visual | Raw |
|---|---|---|
| 1. Received | File, format, email headers | — |
| 2. Read | Text given to the LLM | `InboundDocument` |
| 3. Extracted | Request summary, items table, missing fields, spec gaps, suggestions | `PurchaseRequest` |
| 4. Decision | Action + reasons (rule in code) | `ActionDecision` |
| 5. RFQ agent | Each tool call: what the agent asked, what code answered, errors; agent's note | trajectory |
| 6. RFQ draft | The message as a supplier receives it, invited suppliers, hash | `Rfq` versions |
| 7. Human approval | ⏸ waiting: name + Approve and send / Reject; then the record | `ApprovalRecord` |
| 8. Sent | One message per supplier (simulated outbox) | — |
| 9. Quotes received | After approval the simulated suppliers reply automatically (live); per supplier: email, what the LLM read (prices, unit price), terms, flags | quote JSON + simulator facts (ground truth) |

| 10. Comparison | Notice banner; ranking (total, lead time, on time, scores, warnings); not comparable with reasons; summary; one download button per report | `Comparison` |

| 11. Your choice of supplier | ⏸ waiting: supplier dropdown from the comparison, name, reason (unless #1); then the record | `SupplierSelection` |
| 12. Purchase order | Lines table, warnings if the quote was not comparable, the email as the supplier receives it | PO versions |
| 13. Your approval of the PO | ⏸ waiting: name + Approve and send PO / Reject PO; then the record | `ApprovalRecord` |
| 14. PO sent | Outbox email + one download button per PO document | — |

The whole pre-MVP flow is visible end to end.

## Acceptance criteria (EARS)
- WHEN the user presses Run THE SANDBOX SHALL run the agent and show its progress and every stage it performed.
- WHEN the same request is run again THE SANDBOX SHALL replace the previous case.
- WHEN the user opens "Raw" on a stage THE SANDBOX SHALL show the stored JSON of that stage.
- THE SANDBOX SHALL NOT show stages the agent cannot perform yet, nor let the user act as the agent.

## Email modes
- simulated (default): after approval the simulated suppliers reply automatically.
- mailgun (`PROCURE_EMAIL_MODE=mailgun`): RFQ/PO go out as real emails (allowlist applies); no
  simulator; stage 9 waits for real replies with a 🔄 Refresh button; the sidebar shows the
  mode and the buyer's inbox.

## Maintenance rule
Every phase that teaches the agent a new stage adds its card here, as part of closing the phase.
