# Readout

The Instrument primitives. Every screen leads with **one** number.

**Readouts** (`q-read`): a value (`q-read__v`) with either a mono micro-label (`q-read__l`) or a sentence label (`q-read__s`).
- Sizes: default 20px, `--m` 28px, `--l` 40px, `--xl` 56px.
- Use `.of` for "of 4" and `<small>` for units.
- `q-read--you` colours the value `approval`, only for counts of decisions waiting on the buyer.

**Radial gauge** (`q-gauge`, `--p` = 0–100): 48 ticks in a ring, filled ink up to the percentage. The default is 96px; `q-gauge--s` is 40px. Use it for completeness (responses, extraction), never for money.

**Tick bar** (`q-ticks`, `--n` filled of `--t`, default 20 ticks):
- Use it for scores and for lead time on a shared scale.
- `--dim` is for non-leading rows; `--tall` is for day scales.

Pure CSS. No container, no card behind a readout.
