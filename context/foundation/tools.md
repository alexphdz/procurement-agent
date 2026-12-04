# Tools del agente

> Borrador acordado en la conversación inicial. Se detalla (schema de entrada/salida) en la fase que implementa cada tool.
> Determinista = sin LLM. Las acciones humanas (aprobar, rechazar, seleccionar) NO son tools del agente.

| Tool | Fase | Tipo | Qué hace |
|---|---|---|---|
| `parse_inbound_message(path)` | 1 ✅ | Determinista | txt/eml/pdf/xlsx/json → `InboundDocument` (`tools/intake.py`) |
| `extract_purchase_request(doc, llm)` | 1 ✅ | LLM + validación | → `PurchaseRequest` (`tools/intake.py`) |
| `search_suppliers(filters)` | 2 | Determinista | Filtra proveedores (categoría, ubicación, plazo) |
| `draft_rfq(request_id, supplier_ids)` | 2 | LLM redacta / código estructura | Borrador de RFQ |
| `submit_rfq_for_approval(rfq_id)` | 2 | Determinista | Cambia estado a espera de aprobación |
| `send_rfq(rfq_id)` | 2 | Determinista | Falla si no hay aprobación válida |
| `ingest_quote(payload)` | 3 | LLM + validación | → `Quote` asociada a RFQ + proveedor |
| `get_quote_status(rfq_id)` | 3 | Determinista | Recibidas, mín/máx, plazo |
| `compare_quotes(rfq_id)` | 4 | Determinista | Tabla + puntajes + no comparables |
| `generate_comparison_report(rfq_id, format)` | 4 | Determinista | XLSX/CSV |
| `draft_purchase_order(rfq_id, supplier_id)` | 5 | LLM redacta / código estructura | Requiere selección humana registrada |
| `send_purchase_order(po_id)` | 5 | Determinista | Falla si no hay aprobación válida |

## Regla de visibilidad
El agente solo recibe las tools válidas para el estado actual de la solicitud.

## Reglas deterministas (no son tools)
- `decide_next_action(request)` — `rules/next_action.py` ✅
- `normalize_unit(raw)` — `rules/units.py` ✅
