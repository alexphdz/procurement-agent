# Situation

The one-word summary of a case: exactly one per case, shape first and a word always.

| Situation | Class | Mark |
| --- | --- | --- |
| Your turn | `qx-sit qx-sit--you` | Terracotta square |
| Check | `qx-sit qx-sit--check` | Hollow amber square |
| Working | `qx-sit qx-sit--work` + `qx-strip` | Four sweeping dots and “Agent: …” |
| In progress | `qx-sit qx-sit--wait` | Short dash |
| Closed, success | `qx-sit` | Solid ink square |
| Closed, rejected or cancelled | `qx-sit qx-sit--off` | Hairline square |
| Problem | `qx-sit qx-sit--bad` | Crimson diamond |

Priority is the table order. It extends StateMark to app size (13px medium); do not use both on one row.
