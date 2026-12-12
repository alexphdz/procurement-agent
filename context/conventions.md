# Conventions

- Language: English for everything in the repo (code, comments, prompts, docs, specs, STATUS,
  commits). Exceptions: data/datasets in other languages. See `AGENTS.md` → Language.
- Naming: `snake_case` for functions/variables/modules, `PascalCase` for classes and Pydantic
  models, `UPPER_SNAKE` for constants and state enum values.
- Models: Pydantic v2; closed enums (`StrEnum`) for states, units, currencies and incoterms.
- Style: paste a real example of well-written code here once one exists.
- Git: branch `main`; commit messages in English, imperative summary line ("Phase 1: ...").
- UI copy: follow the design system's "Voice and content" (`frontend/src/design-system/quomp/README.md`)
  plus these rules:
  - Talk like a friendly colleague who shows the way: short, direct, warm. Use contractions
    ("didn't", "we'll"). No exclamation marks or emoji.
  - Don't describe how the interface works ("Nothing is saved until you confirm", "Enter sends",
    "This screen updates by itself"). The button label already states what happens.
  - Help the buyer decide or fill a field: give an example ("e.g. Laura Méndez, by email") or a
    short reason ("A short reason helps your team later").
  - Empty states say what the place is for and the next step to take.
  - Errors say what went wrong and what to try: "The search didn't go through. Try again."
  - Warn only about consequences that can't be undone ("Once rejected, the case closes for good").
- SEO: the app is private. `index.html` is `noindex, nofollow`, every response carries
  `X-Robots-Tag: noindex, nofollow`, and `robots.txt` keeps crawlers out of `/api/`. Each screen
  sets its browser tab title ("PR-26-9302 · QUOMP"). Public pages for search belong on a separate
  marketing site.
