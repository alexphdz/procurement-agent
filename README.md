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
