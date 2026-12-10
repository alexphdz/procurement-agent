# Buyer UI (official)

React 19 + TypeScript + Vite. Built from the QUOMP design system and the prototypes tagged in
`../docs/ui-functional-spec.md` (Annex A).

```
npm install          # once
npm run dev          # http://localhost:5173/ui/  (API forwarded to the Python server on :8000)
npm run build        # → dist/, served by FastAPI at /ui
npm test             # vitest
npm run typecheck
npm run icons        # after replacing SVG files in src/design-system/quomp/icons
```

Catalog of the design system: `/ui/#/design-system`.

## Rules

- Screens import from `src/design-system` only. They never write the design system's
  `q-`/`qx-` classes or colours by hand; if a piece is missing, add it to the design system first
  (with its state in the catalog and a test).
- `src/design-system/quomp/` is a verbatim copy of the design system (see its `SOURCE.md`); never
  edit it here. App-only additions go to `src/design-system/app.css`.
- Text from outside (emails, quotes, documents) is always plain text: `MailPreview`, `PlainText`.
- Data formats come from `format.ts` (spec §17), never ad hoc `toFixed`/`toLocaleString`.
