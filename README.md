# procurement-agent

Pre-MVP de un agente de procurement: recibe solicitudes de compra, prepara RFQs,
compara cotizaciones y redacta órdenes de compra — siempre con aprobación humana
antes de enviar nada.

## Uso

```bash
uv sync
uv run pytest
uv run ruff check .
```

Reglas y decisiones del proyecto: `AGENTS.md` y `context/`.
