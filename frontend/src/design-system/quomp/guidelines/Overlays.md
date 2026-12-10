# Overlays

Floating layers: dialog, side panel, menu and confirmation.

- `qx-toast`: one sentence confirming what happened, light surface with a mark (`qx-toast--err` for errors). Bottom centre, a few seconds; outcomes that arrive late stay until dismissed.
- `qx-modal`: a focused action over `qx-shade`. The footer states the consequence. Final actions (reject) get their own confirm dialog.
- `qx-drawer`: reference on demand, such as the case record or the activity feed, with `qx-tabs` for sections.
- `qx-menu`: the account menu and row menus.
