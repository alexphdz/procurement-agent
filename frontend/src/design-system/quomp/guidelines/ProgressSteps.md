# ProgressSteps

The ten steps of a case as square segments of equal height. The buyer’s three steps differ by form, not size.

`qx-steps` holds ten `<i>`. Steps 3, 7 and 9 are the buyer’s and carry `b`.

| Class | Meaning |
| --- | --- |
| `on` | Done: solid ink (`b on` adds a notch) |
| `cur` | Current, waiting on someone outside: ink outline |
| `work` | Current, the agent is on it: hatched |
| `b now` | Current and it is the buyer’s turn: terracotta |
| `stop` | The flow ended here: crimson |
| none | Pending: grey (`b` alone is hollow) |

No radius and no taller segments. Pair it with “Step N of 10 · name” and the status text; `qx-stepsl` gives the ten labels when there is room.
