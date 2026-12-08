# procurement-agent

Pre-MVP of a procurement agent: it receives purchase requests, prepares RFQs, compares
quotes and drafts purchase orders, always with human approval before anything is sent.

## Usage

```bash
uv sync
uv run pytest
uv run ruff check .
```

Project rules and decisions: `AGENTS.md` and `context/`.

## Buyer app

```bash
uv run procure serve        # then open http://localhost:8000/app
```
Board of cases, live agent work, and the human decisions (approve RFQ, choose supplier, approve PO).
With `PROCURE_EMAIL_MODE=simulated` suppliers reply by themselves (demo).
