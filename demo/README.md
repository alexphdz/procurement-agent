# Demo walkthrough

Fictitious purchase requests to try the flow step by step with the `procure` CLI.
One request per possible intake action. Content is in Spanish or English on purpose.

| File | Expected action |
|---|---|
| `01_gloves_rfq.txt` | `RFQ` |
| `02_pump_clarify.txt` | `CLARIFY` (flow/head "TBD") |
| `03_chairs_pending.txt` | `HOLD_FOR_APPROVAL` |
| `04_labels_contract.txt` | `CONTRACT_RELEASE` |
| `05_rebar_cancelled.txt` | `DO_NOT_SOURCE` |

## Steps

```bash
uv run procure parse demo/requests/01_gloves_rfq.txt    # 1. text the LLM will see (no LLM call)
uv run procure intake demo/requests/01_gloves_rfq.txt   # 2. extract + decide, creates the case
uv run procure list                                     # 3. all cases and their state
uv run procure show PR-26-9001                          # 4. one case + next step
uv run procure show PR-26-9001 --json                   # 5. raw stored case (runtime/cases/)
uv run procure suppliers PR-26-9001                     # 6. list supplier categories
uv run procure suppliers PR-26-9001 --category safety_ppe   # 7. suppliers the agent would see
uv run procure audit PR-26-9001                         # 8. audit trail
uv run procure delete PR-26-9001                        # 9. delete to try again
```

New commands are added as each Phase 2 task is built (`draft-rfq`, `edit`, `approve`, `reject`, `send`).
Runtime data lives in `runtime/` (git-ignored); set `PROCURE_RUNTIME_DIR` to use another folder.

Prefer a visual view? `uv run streamlit run sandbox/app.py` shows the same cases stage by stage.
