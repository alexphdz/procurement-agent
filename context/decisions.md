# Decisiones de dominio (vigentes)

> Lo que está decidido para el pre-MVP. Cambiar algo aquí requiere confirmación del usuario.

## Entradas
- Canales a emular: email en texto plano, mensaje directo al agente, email con PDF adjunto, PDF suelto.
- Extracción híbrida: el código obtiene el texto (parseo de email, `pdfplumber`) → el LLM lo convierte a un modelo Pydantic → el código valida con reglas de negocio.
- Lo mismo aplica a las cotizaciones de proveedores.

## Datos simulados
- Proveedores en JSON (BD real en versiones posteriores).
- Envío de RFQ/PO y webhook de respuestas: simulados.

## Moneda
- Una moneda base por solicitud.
- Cotización en otra moneda → `no comparable: moneda`. Sin conversión FX por ahora.

## Artículos
- Una solicitud puede tener varios artículos; se adjudican todos a un solo proveedor.
- Artículo: descripción, cantidad, unidad (enum: `piece`, `box`, `kg`, `liter`, `meter`), especificaciones (texto), código interno opcional.
- Proveedor que no cotiza todos los artículos → cotización `incompleta`.

## Incoterms
- Dos campos: regla (enum, las 11 de Incoterms 2020: EXW, FCA, FAS, FOB, CFR, CIF, CPT, CIP, DAP, DPU, DDP) + lugar convenido (texto, obligatorio).
- La solicitud define el incoterm deseado; la cotización declara el ofrecido.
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
