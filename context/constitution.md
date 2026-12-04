# Constitution

Principios invariantes del proyecto. Cambian casi nunca.

1. Testing: ninguna feature es "done" sin criterios de aceptación verificables.
2. Simplicidad: la solución más simple que cumple los criterios gana. Es un pre-MVP para probar el flujo; se robustece por fases.
3. Aprobación primero: nada sale hacia un proveedor (RFQ, PO) sin aprobación humana explícita registrada. Lo ambiguo o ausente cuenta como DENEGADO. La verificación la hace el código, no el LLM.
4. El humano decide: aprobar, rechazar y seleccionar proveedor son acciones exclusivas del humano (CLI/API). Nunca se exponen como tools del agente. Sin selección, el flujo queda en espera.
5. El LLM interpreta y redacta; el código calcula, valida y autoriza. Ningún cálculo numérico (totales, conversiones, puntajes, ranking) lo hace el LLM.
6. Todo lo que cruza la frontera LLM ↔ código pasa por un modelo Pydantic. Si no valida, no avanza (reintento o error visible); nunca se corrige en silencio.
7. No inventar datos: si falta información crítica, el estado pasa a incompleto y se pregunta; el agente no rellena campos por su cuenta.
8. Flujo como máquina de estados: cada solicitud tiene un estado explícito y el agente solo ve las tools válidas para ese estado.
9. Trazabilidad: toda aprobación, rechazo, selección y envío queda registrado (quién, qué, cuándo).
10. Se conservan los datos originales (`raw`) separados de los normalizados.
