# Constitution

Invariant principles of the project. They almost never change.

1. Testing: no feature is "done" without verifiable acceptance criteria.
2. Simplicity: the simplest solution that meets the criteria wins. This is a pre-MVP to test the flow; it is hardened phase by phase.
3. Approval first: nothing goes out to a supplier (RFQ, PO) without an explicit, recorded human approval. Ambiguous or missing approval counts as DENIED. The check is done by code, not by the LLM.
4. The human decides: approving, rejecting and selecting a supplier are human-only actions (CLI/API). They are never exposed as agent tools. Without a selection, the flow waits.
5. The LLM interprets and drafts; code calculates, validates and authorizes. The LLM performs no numeric calculation (totals, conversions, scores, ranking).
6. Everything crossing the LLM ↔ code boundary goes through a Pydantic model. If it does not validate, it does not move forward (retry or visible error); it is never silently corrected.
7. Never invent data: if critical information is missing, the state becomes incomplete and the question is asked; the agent does not fill fields on its own.
8. Flow as a state machine: each request has an explicit state and the agent only sees the tools valid for that state.
9. Traceability: every approval, rejection, selection and send is recorded (who, what, when).
10. Original data (`raw`) is kept separate from normalized data.
11. Language: everything in the repository is in English (see `AGENTS.md` → Language).
