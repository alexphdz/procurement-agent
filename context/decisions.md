# Decisiones de dominio (vigentes)

> Lo que está decidido para el pre-MVP. Cambiar algo aquí requiere confirmación del usuario.

## Entradas
- Canales a emular: email en texto plano, mensaje directo al agente, email con PDF adjunto, PDF suelto.
- Extracción híbrida: el código obtiene el texto (parseo de email, `pdfplumber`) → el LLM lo convierte a un modelo Pydantic → el código valida con reglas de negocio.
- Lo mismo aplica a las cotizaciones de proveedores.

## Datos simulados
- Proveedores en JSON (BD real en versiones posteriores).
- Envío de RFQ/PO y webhook de respuestas: simulados.

## Solicitud interna (PurchaseRequest)
- No trae moneda ni incoterm: se definen al armar la RFQ desde la config del comprador.
- Campos: request_id, requested_on, department, requester, delivery_site, cost_center, approval_status, priority, business_reason, contract_reference, spec_gaps.
- `quantity` y `required_by` opcionales: si faltan se listan como faltantes, nunca se inventan.
- `department`: si no viene, se puede deducir de la firma/rol o del remitente (bajo riesgo, no afecta la acción).
- `priority`: URGENT solo si el documento lo marca; si no, NORMAL.
- Dos niveles de especificación:
  - `spec_gaps` (BLOQUEA → CLARIFY): solo faltas objetivas — algo referido pero no adjunto, el solicitante dice "TBD/no especificado", o campo de spec vacío en un formulario.
  - `spec_suggestions` (NO bloquea): opinión del LLM sobre qué preguntará el proveedor; se muestra al buyer al revisar la RFQ.
- Siguiente acción decidida por código: CANCELLED → DO_NOT_SOURCE; faltantes/spec_gaps → CLARIFY; no aprobada → HOLD_FOR_APPROVAL; con contrato → CONTRACT_RELEASE; si no → RFQ.

## Moneda
- Una moneda base por RFQ (config del comprador).
- Cotización en otra moneda → `no comparable: moneda`. Sin conversión FX por ahora.

## Artículos
- Una solicitud puede tener varios artículos; se adjudican todos a un solo proveedor.
- Artículo: descripción, cantidad, unidad (enum: EA, KG, L, M, M3, ROLL, KIT, BOX, LICENSE, TRIP, SAMPLE, PALLET_MONTH; no reconocida → faltante), especificaciones (texto), código interno opcional.
- Proveedor que no cotiza todos los artículos → cotización `incompleta`.

## Incoterms
- Dos campos: regla (enum, las 11 de Incoterms 2020: EXW, FCA, FAS, FOB, CFR, CIF, CPT, CIP, DAP, DPU, DDP) + lugar convenido (texto, obligatorio).
- La RFQ define el incoterm deseado; la cotización declara el ofrecido.
- Regla o lugar distinto al pedido → `no comparable: incoterm`. Sin ajuste de precio entre incoterms.

## Cotización (mínimo)
- Precio por artículo + líneas de costo extra (flete, herramental, otro) que suman al total.
- Plazo de entrega en días totales.
- Vigencia (fecha); vencida → marcada.
- Condiciones de pago en texto libre (no puntúan).

## Comparación
- Cotizaciones no comparables aparecen en el cuadro con su motivo, fuera del ranking.
- Parámetros: `min_quotes` (default 2) para empezar a comparar, `max_quotes` cierra la recepción, `response_deadline` cierra con lo que haya si se cumple el mínimo.
- El comparativo se actualiza con cada cotización nueva; solo es FINAL al cerrar la recepción.
- Criterios con peso configurable (precio, plazo, cumplimiento de spec); cálculo determinista.
- Formato de salida: XLSX (CSV aceptable).

## Fuera de alcance (por ahora)
Escalas de precio/MOQ, plazo producción vs tránsito, adjudicación por artículo a varios proveedores, conversión FX, evidencia textual por campo.

## Auditoría
- Se guardan por separado la propuesta del agente y la versión aprobada/corregida por el humano
  (base del ciclo de retroalimentación de evals; ver `context/foundation/eval-set.md`).
