# Demo walkthrough

Testing from the buyer UI instead? Copy requests from `test-cases.md`.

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
uv run procure run demo/requests/01_gloves_rfq.txt --replace   # whole automatic flow, stops at approval
uv run procure approve PR-26-9001 --by Alexis           # your approval → the system sends it
uv run procure outbox PR-26-9001                        # what each supplier received
uv run procure simulate-replies PR-26-9001 --seed 1     # simulated suppliers answer (change seed for other replies)
uv run procure quotes PR-26-9001                        # quotes as read by the LLM, flags, reception state
uv run procure compare PR-26-9001                       # ranking, not comparable, report files
uv run procure select PR-26-9001 SUP-026 --by Alexis    # your choice (--reason if not #1) → PO drafted
uv run procure po PR-26-9001                            # the purchase order
uv run procure approve-po PR-26-9001 --by Alexis        # your approval → PO sent + documents

# or stage by stage:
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

Prefer a visual view? `uv run streamlit run sandbox/app.py`: pick a request, press ▶ Run agent and watch each stage.

Real email (Mailgun) test: see `docs/email-setup.md` → *Running the real test*.
