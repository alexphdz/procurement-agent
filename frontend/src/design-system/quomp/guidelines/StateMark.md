# StateMark

A state is an 8px shape and a word. There is no pill and no background.

| Mark | Class | Meaning |
| --- | --- | --- |
| solid ink square | `q-state--done` | Done, sent, received, valid |
| accent square, bold accent text | `q-state--you` | The buyer must decide |
| hatched square | `q-state--work` | QUOMP is working (add `q-pulse` for live) |
| short dash, muted | `q-state--wait` | Awaiting someone else |
| ring | `q-state--missing` | Data missing, not an error |
| warning-outlined square | `q-state--warn` | Needs attention, may change totals |
| error diamond | `q-state--error` | Failed or blocked |
| info ring | `q-state--info` | Neutral note from QUOMP |
| hairline square, muted | `q-state--neutral` | Draft, archived, inactive |

The shapes stay distinct in greyscale; colour only adds to them. Labels are 2–5 words in sentence case.
