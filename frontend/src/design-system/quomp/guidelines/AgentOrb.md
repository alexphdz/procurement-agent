# AgentOrb

The agent thinking: a sphere of ink dots that turns slowly. Depth is shown by dot size and opacity; while QUOMP reasons, a wave runs through the shell and a lit band scans it. It belongs to the same dot language as AgentField, but it is a different thing: **the orb is QUOMP's mind at work, AgentField is the state of a case.**

**Use it for**
- The reply being composed in the conversation (20px, `qx-orb--xs`) in place of the avatar, beside a sentence that says what QUOMP is doing ("comparing 3 quotations").
- The assistant's live status in a panel header (32px, `qx-orb--s`).
- The agent's empty or welcome state (64–160px).

**Never** use it for the status of a request or case (that is AgentField), for page or data loading (that is Loading), or on a dark plate. Never use it without a sentence beside it.

**States:** `thinking` turns at about one revolution every 11 s with the wave and the scan. `idle` turns 4–5× slower and barely breathes. There is no accent colour: the orb is ink only.

**Markup:** `<span class="qx-orb qx-orb--xs" data-q-orb="thinking"></span>`. Sizes are `--xs` 20, `--s` 32, default 64, `--l` 160, or any `--s`. `components/bundle.js` mounts every `[data-q-orb]` on load. For content added later, call `QUOMP.mountAll(root)`, or `const o = QUOMP.orb(el, {state})` and then `o.setState('idle')` / `o.destroy()`.

**Behaviour**
- It is canvas-based. Dot count scales with size (48 → 420).
- It pauses off-screen and draws a single still frame under `prefers-reduced-motion`.
- It carries `role="img"` with "QUOMP is thinking" or "QUOMP is idle". The sentence beside it is the accessible message.
