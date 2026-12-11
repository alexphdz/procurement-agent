# Source of these files

Verbatim copies of the QUOMP design system. **Do not edit them here.** Change the design system
first, then replace the files. App-specific additions live in `../app.css`.

| File | From | Version / checksum |
|---|---|---|
| `tokens.css`, `tokens.json` | https://claude.ai/artifact/9gv6fvpZEj8j959hTs9snw `project/tokens.*` | version 1796925188-9e0f · tokens.css sha256 `6cdf089b…c27` |
| `bundle.css` | same artifact, `project/components/bundle.css` (Instrument `q-` + App layer `qx-`, incl. AgentOrb and Loading) | version 1797024145-a87f · bundle.css sha256 `53ccab2d86fa48d6…` |
| `bundle.js` | same artifact, `project/components/bundle.js` (draws the AgentOrb, assigns `window.QUOMP`) | sha256 `755cf5f799d8ee2b…` |
| `fonts/*.woff2` | same artifact, `project/fonts/` (Geist, Instrument Serif, IBM Plex Mono — SIL OFL 1.1) | |
| `logos/*.svg` | same artifact, asset group Logos | |
| `icons/*.svg` | `lucide-static@1.89.0` (ISC licence, © Lucide Icons and Contributors): the 52 curated icons of the asset group Icons (same files as the design system's assets) + 14 used by the prototypes | |
| `logos/*.svg` use | the rail and the agent's avatar use the Resolve symbol in ink (`quomp-symbol-resolve-ink.svg`), as in the prototypes; the app icon is for favicons and app tiles only | |
| `README.md`, `guidelines/*.md` | same artifact, `project/README.md` and `project/components/*/README.md` | |

The prototypes that use these classes: https://claude.ai/artifact/TRA7KGJSj4oWxRg3y24grf (frames
tagged as in `docs/ui-functional-spec.md`, Annex A).

To re-sync: download the files again, replace them, update the checksums above, run
`npm run icons` and `npm test`, and check the catalog (`#/design-system`).
