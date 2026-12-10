# Button

Buttons are pills. The default is **outline** (1px ink). Fills are reserved for meaning.

**Variants**
- `q-btn`: outline, for most actions (Select supplier, Review).
- `q-btn--ink`: the single primary non-decisive action on a view (New request, Prepare PO draft).
- `q-btn--approve`: accent fill. Only inside a DecisionBlock or a proposal that commits QUOMP to act. One per view.
- `q-link`: underlined text action for secondary and dismissive actions (Review draft, Not now). Use `q-link--danger` for destructive ones.

**Sizes:** `--s` 28px, default 36px, `--l` 44px.

**Labels** are verb-first and state the consequence. Icons are Lucide at 14px: lead with an icon for actions, trail with `arrow-up-right` for navigation.
