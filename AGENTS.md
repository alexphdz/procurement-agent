# AGENTS.md

> Canonical entry point for any coding agent (Claude Code, Codex, etc.).
> Keep it short and exact. Only write what an agent cannot infer on its own.

## Project
procurement-agent — AI agent (pre-MVP) that assists a procurement buyer: it receives
purchase requests, prepares RFQs, compares quotes and drafts purchase orders, always
with human approval before anything is sent.

## Language
- **Everything in the repository is written in English**: code, comments, docstrings, prompts,
  docs (`AGENTS.md`, `context/`, `specs/`, `STATUS.md`, `README.md`), commit messages, test names.
- Only exceptions: conversation with the user (Spanish), and data/datasets whose content is
  legitimately in another language (e.g. Spanish RFQs, supplier names, unit aliases like "pieza").

## Project status
Before any task, read STATUS.md to know which feature is active and what is left.
When a task is completed (tests green), update the matching checklist in STATUS.md
as part of closing it, not as a separate step.

## Commands
- Install: `uv sync`
- Build:   n/a (Python); buyer UI: `npm --prefix frontend install && npm --prefix frontend run build` (served at `/ui`; `procure serve` needs it)
- Test:    `uv run pytest`   # must pass before any commit
- UI test: `npm --prefix frontend test` and `npm --prefix frontend run typecheck` (when `frontend/` changed)
- Lint:    `uv run ruff check .`
- CLI:     `uv run procure --help` (step-by-step walkthrough in `demo/README.md`)
- Sandbox: `uv run streamlit run sandbox/app.py` (visual step-by-step UI, see `sandbox/SPEC.md`)

## Structure
- `context/`  durable context (the foundation) — read before any task
  - `constitution.md` invariant rules (approval first, the LLM does not calculate, etc.)
  - `decisions.md`    current domain decisions (currency, items, incoterms, limits)
  - `roadmap.md`      what is built, V1 (MVP) backlog, V2
  - `architecture.md` code map: where tools, LLM calls, prompts and rules live
  - `foundation/`     agent tools and eval set
- `specs/`    one spec per feature (ephemeral context)
- `src/procurement_agent/` code (`models/` = Pydantic contracts)
- `frontend/` official buyer UI (React + TS); `src/design-system/` = QUOMP design system in code
- `data/`     simulated data (suppliers)
- `scripts/`  eval scripts
- `sandbox/`  local test UI (Streamlit); no business logic
- `demo/`     fictitious requests for manual testing
- `resources/examples/` request benchmark (feed the agent ONLY `inputs/`; `evaluation/` is the answer key)
- `tests/`    deterministic verification (the sensors)
- `STATUS.md` where we stand right now

## Conventions
See `context/conventions.md`.

## Boundaries
- Always: run tests before committing; follow the active spec; update STATUS.md when closing a task; respect `context/constitution.md`; write in English
- Ask first: schema changes, new dependencies, architecture changes, changes to `context/decisions.md`
- Never: commit secrets; hand-edit generated files; modify CI config; expose approval/selection actions as agent tools
