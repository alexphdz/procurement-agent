# Conventions

- Language: English for everything in the repo (code, comments, prompts, docs, specs, STATUS,
  commits). Exceptions: data/datasets in other languages. See `AGENTS.md` → Language.
- Naming: `snake_case` for functions/variables/modules, `PascalCase` for classes and Pydantic
  models, `UPPER_SNAKE` for constants and state enum values.
- Models: Pydantic v2; closed enums (`StrEnum`) for states, units, currencies and incoterms.
- Style: paste a real example of well-written code here once one exists.
- Git: branch `main`; commit messages in English, imperative summary line ("Phase 1: ...").
