# AGENTS.md

> Entrada canónica para cualquier coding agent (Claude Code, Codex, etc.).
> Mantenlo escaso y exacto. Escribe solo lo que el agente no puede inferir solo.

## Proyecto
procurement-agent — agente de IA (pre-MVP) que asiste a un buyer de procurement:
recibe solicitudes de compra, prepara RFQs, compara cotizaciones y redacta órdenes
de compra, siempre con aprobación humana antes de enviar nada.

## Estado del proyecto
Antes de cualquier tarea, lee STATUS.md para saber qué feature está
activa y qué falta. Al completar una tarea (tests en verde), actualiza
el checklist correspondiente en STATUS.md como parte del cierre — no
como un paso aparte.

## Comandos
- Install: `uv sync`
- Build:   no aplica (Python)
- Test:    `uv run pytest`   # debe pasar antes de cualquier commit
- Lint:    `uv run ruff check .`

## Estructura
- `context/`  contexto durable (la base) — leer antes de cualquier task
  - `constitution.md` reglas invariantes (aprobación primero, LLM no calcula, etc.)
  - `decisions.md`    decisiones de dominio vigentes (moneda, artículos, incoterms, límites)
  - `roadmap.md`      fases del pre-MVP
  - `architecture.md` mapa del código: dónde están tools, llamadas al LLM, prompts, reglas
  - `foundation/`     tools del agente y set de evaluación
- `specs/`    spec por feature (contexto efímero)
- `src/procurement_agent/` código (`models/` = contratos Pydantic)
- `data/`     datos simulados (proveedores)
- `resources/examples/` benchmark de solicitudes (alimentar al agente SOLO `inputs/`; `evaluation/` es la respuesta esperada)
- `tests/`    verificación determinística (los sensores)
- `STATUS.md` dónde estamos parados ahora mismo

## Convenciones
Ver `context/conventions.md`.

## Boundaries
- Siempre: correr tests antes de commit; respetar la spec activa; actualizar STATUS.md al cerrar una tarea; respetar `context/constitution.md`
- Preguntar primero: cambios de schema, nuevas dependencias, cambios de arquitectura, cambios en `context/decisions.md`
- Nunca: commitear secrets; editar archivos generados a mano; modificar config de CI; exponer acciones de aprobación/selección como tools del agente
