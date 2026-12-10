# AgentField

The agent’s presence: a matrix of 32 dots in ink, drawn on whatever ground it sits on, always beside a sentence saying what is happening.

| State | Classes | Pattern |
| --- | --- | --- |
| Working | `qx-field qx-field--work` | Scattered dots, a slow left-to-right sweep |
| Waiting on others | `qx-field qx-field--wait` | Two solid columns, the rest breathing |
| Waiting on you | `qx-field qx-field--wait` + one `i.y` | Four solid columns and one terracotta square |
| Resolved | `qx-field` all `i.s` | Every dot solid, still |
| Stopped | `qx-field` + one `i.x` | One crimson diamond, still |

- Markup: 32 `<i>` in a `qx-field`; `i.s` solid, `i.m` mid, `i.y` you, `i.x` failed. Sizes: default 6px, `qx-field--l` 10px, or set `--g` and `--gap`.
- `qx-strip` is four dots for rows and situation labels.
- Never on a dark plate: the dots take `--ink` and sit on the page ground. Never without text. The sweep is the only motion and stops under reduced motion.
