# Field

Inputs are a value on a single rule.
- **Label:** a mono micro-label (`q-lab`) above the value.
- **Value:** 16px text on a `border-control` underline, which meets 3:1. Focus thickens the rule to 2px ink and keeps the focus outline for keyboard users.
- **Numbers:** `q-input--num` sets them as 20px tabular readouts.
- **References and IDs:** use `q-input--mono`.
- **Errors:** turn the rule and the hint `error`. The hint says how to fix it.

**Consumer provides** label, value, an optional hint, and an error message.
