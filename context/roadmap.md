# Roadmap (pre-MVP)

Una fase activa a la vez. Cada fase es una feature en `specs/` con su spec, plan y tasks.

| Fase | Objetivo | Entregable |
|---|---|---|
| 0. Bases | Estructura, reglas, modelos Pydantic, datos simulados | Esqueleto Python, JSON de proveedores, ejemplos de solicitudes |
| 1. Entrada | Email/mensaje/PDF → `PurchaseRequest` validada | Las solicitudes de ejemplo entran y salen estructuradas |
| 2. RFQ | Buscar proveedores, redactar RFQ, aprobación, envío simulado | Primera puerta de aprobación funcionando |
| 3. Cotizaciones | Webhook simulado, ingesta de cotizaciones validadas | Respuestas asociadas a RFQ + proveedor |
| 4. Comparativo | Cálculo determinista + XLSX | Cuadro comparativo generado y notificado |
| 5. Orden de compra | Selección humana, borrador PO, aprobación, envío simulado | Flujo completo de punta a punta |

## Ciclo por fase
1. Spec (`spec.md`) → revisión del usuario
2. Plan (`plan.md`)
3. Tests primero (sobre todo puertas de aprobación y cálculos)
4. Implementar
5. Verificar (tests + prueba manual)
6. Cerrar: actualizar `STATUS.md` y elegir la siguiente fase juntos

## Backlog (fuera del pre-MVP por ahora)
- **Follow-ups de solicitudes**: correcciones (ej. C002 cantidad 5000 → 6000) y duplicados (ej. C029 reenvío). Detectar por `request_id` y actualizar/ignorar.
- **Preguntas al solicitante**: enviar las aclaraciones de `CLARIFY` y procesar la respuesta (hoy solo se genera la lista).
- **Liberación contra contrato**: `contracts.json` simulado (proveedor, artículos, precio, vigencia, saldo); validar contrato y redactar la PO de liberación con aprobación. Hoy solo se marca `CONTRACT_RELEASE`.
- **Specs obligatorias por categoría**: checklist determinista (ej. bomba → caudal, altura, material) para detectar faltas implícitas sin depender del LLM.
- Conversión de moneda (FX), escalas de precio/MOQ, adjudicación por artículo, evidencia textual por campo.
