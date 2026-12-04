# Arquitectura — mapa del código

> Dónde vive cada cosa. Si agregas un archivo que no encaja aquí, actualiza este mapa.

## Regla de oro
Cada responsabilidad tiene UN solo lugar:

| Pregunta | Dónde |
|---|---|
| ¿Qué forma tienen los datos? | `src/procurement_agent/models/` |
| ¿Qué hace cada tool (la lógica real)? | `src/procurement_agent/tools/` |
| ¿Cómo ve el agente cada tool (nombre, descripción, schema)? | `src/procurement_agent/tools/registry.py` (desde Fase 2) |
| ¿Dónde se llama al LLM? | `src/procurement_agent/llm/client.py` — único archivo que importa `anthropic` |
| ¿Qué le decimos al LLM? | `src/procurement_agent/llm/prompts/*.md` — prompts en texto, legibles |
| ¿Qué decide el código sin LLM? | `src/procurement_agent/rules/` |

## Árbol

```
src/procurement_agent/
├── models/                 Contratos Pydantic (sin lógica)
│   ├── enums.py            Unit, Currency, IncotermRule, ApprovalStatus, Priority, NextAction
│   ├── request.py          PurchaseRequest, LineItem, Incoterm
│   ├── decision.py         ActionDecision (acción + motivos)
│   ├── inbound.py          InboundDocument (archivo convertido a texto + metadatos)
│   ├── extraction.py       ExtractedRequest: lo que devuelve el LLM (tolerante, "" = no viene)
│   └── supplier.py         Supplier
├── tools/                  Las tools reales: funciones Python normales, mismo nombre que en tools.md
│   ├── intake.py           parse_inbound_message, extract_purchase_request      (Fase 1)
│   ├── suppliers.py        search_suppliers                                     (Fase 2)
│   ├── rfq.py              draft_rfq, submit_rfq_for_approval, send_rfq         (Fase 2)
│   └── registry.py         Nombre + descripción + schema de cada tool, por estado (Fase 2)
├── llm/
│   ├── client.py           Llamada a Claude (messages.parse → Pydantic). Nadie más llama a la API.
│   └── prompts/
│       └── extract_purchase_request.md
├── rules/                  Lógica determinista de negocio
│   ├── next_action.py      decide_next_action (regla de 5 pasos)
│   └── units.py            normalize_unit: alias escritos (pcs, kg, m³...) → Unit
└── suppliers.py            Carga de data/suppliers.json (se moverá a tools/suppliers.py en Fase 2)
```

## Fuera de `src/`
- `scripts/run_intake_eval.py` — eval de intake contra `resources/examples/` (llama al LLM real; resultados en `output/`)

## Flujo de la Fase 1 (sin agente todavía)
En Fase 1 no hay un agente que *elija* tools: el código llama a las funciones en orden fijo.
El LLM se usa en un solo punto (extracción).

```
archivo ──► tools/intake.parse_inbound_message      (código)
        ──► tools/intake.extract_purchase_request   (LLM vía llm/client.py + prompt .md, luego validación)
        ──► rules/next_action.decide_next_action    (código)
        ──► PurchaseRequest + NextAction
```

## Desde Fase 2: el agente
- La máquina de estados decide qué tools están disponibles.
- `tools/registry.py` expone esas tools al LLM (nombre, descripción, schema generado desde Pydantic).
- Cuando el LLM pide una tool, el registry llama a la función real de `tools/`.
- Las acciones humanas (aprobar, rechazar, seleccionar) NO están en el registry.
