# RequestRow

One purchase request in a list. A 56px seven-segment ring shows the stage, with the step number in its centre. Beside it sit the title, the mono ID with a state mark, and three readouts.

**Ring segments**
- Ink: done.
- Accent: your decision.
- Hatched: QUOMP is working.
- Hairline: upcoming.

**Readouts by stage**
- Before quotes: quotes in / lines found / deadline.
- During quoting: quotes / best total / days to deadline.
- After the PO: sent / ordered total / delivery date.

The readouts always keep the same three slots, so the columns align down the list.

**Consumer provides** `{id, title, stages[7], step, state {kind, label}, readouts[3] {value, label}}` and a row click handler. The whole row is the hit target, with a visible focus ring.
