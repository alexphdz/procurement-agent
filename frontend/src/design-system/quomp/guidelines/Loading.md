# Loading

Minimal loaders for everything that waits but is **not** the status of a case. They use the same dot language at its quietest: a single dot, three dots, a dot travelling a hairline, dotted leaders.

| Loader | Class | Use for |
| --- | --- | --- |
| Single dot | `qx-blink` | Inline, short waits beside a word: "Sending your message", "Saving" |
| Three dots | `qx-dots` (3 `<i>`) | Inside controls and the chat input: a busy button (`is-busy` + `aria-busy="true"`), uploads |
| Travelling dot | `qx-line` | A panel or region fetching data, under its title. Give it `role="progressbar"` and an `aria-label` |
| Dotted leaders | `qx-skel` (one `<i>` per line) | Content not there yet: a list, a message, a document preview |

**Rules**
- A loader always has words beside it, except `qx-skel`, which stands in for the text itself.
- Never use AgentField or `qx-strip` for loading. They mean case status only.
- Never use the orb for loading. It means QUOMP thinking.
- No spinners, no shimmer gradients, no progress percentages that are guessed.
- All loaders are ink or `currentColor` (never accent) and go still under `prefers-reduced-motion`.
