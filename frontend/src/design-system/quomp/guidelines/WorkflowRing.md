# WorkflowRing

The workflow of one request, on its detail page. A segmented ring (196px, 12px stroke, 5° gaps) shows the seven stages, with the current step and "OF 07" in the centre. A `q-steps` list beside it gives each stage's duration or count, in mono.

Three M readouts make the agent's effort transparent: QUOMP working time, total elapsed time, and decisions waiting on you (in `approval`).

**Ring geometry**
- Segment `k` spans `−90° + 360°·k/7` to `−90° + 360°·(k+1)/7`, inset 2.5° at each end. Strokes are butt-capped.
- done: ink stroke. you: accent stroke. working: 45° ink hatching. todo: a 2px `border-strong` stroke.

**Consumer provides** `stages[7] {state, detail}`, `current` and three counters.
