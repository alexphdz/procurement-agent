"""Purchase memory (Phase 20). Every quote received and every PO sent leaves a price record;
historical purchases can be imported. "Similar" is found by meaning (embeddings), but the
numbers are computed by code and only over records in the SAME unit and currency (others are
shown, never converted). The LLM never calculates prices."""

import csv
import io
import random
import statistics
import uuid
from datetime import date, timedelta
from typing import Any

import openpyxl

from procurement_agent.memory.embeddings import default_embedder
from procurement_agent.models.memory import PriceRecord
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.rules.parsing import parse_date, parse_number
from procurement_agent.rules.units import normalize_unit

MIN_SIMILARITY = {"fake-embeddings": 0.3}  # per embedding model; default below
DEFAULT_MIN_SIMILARITY = 0.55  # Cohere multilingual v3: unrelated items scored up to 0.53
CLUSTER_MARGIN = 0.10  # keep only matches close to the best one (the same item family)


def canonical_unit(raw: str | None) -> str:
    unit = normalize_unit(raw)
    return str(unit) if unit else (raw or "").strip().upper() or "?"


def _save(records: list[PriceRecord], store) -> int:
    if not records:
        return 0
    embedder = default_embedder()
    vectors = embedder.embed([r.text() for r in records], kind="document")
    return store.add_prices(list(zip(records, vectors, strict=True)), embedder.model)


# --- Feeding the memory -------------------------------------------------------------------------


def record_case_prices(case: Case, store) -> int:
    """Quotes of a FINAL comparison and the PO once sent. Idempotent (source_ref)."""
    records: list[PriceRecord] = []
    rfq, comparison = case.current_rfq, case.comparison
    if rfq is not None and comparison is not None and str(comparison.status) == "FINAL":
        quotes = {q.quote_id: q for q in case.quotes}
        for row in comparison.rows:
            quote = quotes.get(row.quote_id)
            for index, price in enumerate(row.item_unit_prices):
                if price is None or row.currency is None:
                    continue
                item = rfq.items[index]
                records.append(
                    PriceRecord(
                        source="quote",
                        source_ref=f"{row.quote_id}:{index + 1}",
                        case_id=case.case_id,
                        supplier_id=row.supplier_id,
                        supplier_name=row.supplier_name,
                        description=item.description,
                        specifications=item.specifications or "",
                        quantity=item.quantity,
                        unit=canonical_unit(item.unit and str(item.unit)),
                        unit_price=price,
                        currency=row.currency,
                        at=(quote.received_at.date() if quote else comparison.created_at.date()),
                    )
                )
    po = case.current_po
    if po is not None and case.state == CaseState.PO_SENT:
        for line in po.lines:
            records.append(
                PriceRecord(
                    source="po",
                    source_ref=f"{po.po_number}:{line.rfq_item}",
                    case_id=case.case_id,
                    supplier_id=po.supplier_id,
                    supplier_name=po.supplier_name,
                    description=line.description,
                    quantity=line.quantity,
                    unit=canonical_unit(line.unit and str(line.unit)),
                    unit_price=line.unit_price,
                    currency=po.currency,
                    at=date.today(),
                    awarded=True,
                )
            )
    return _save(records, store)


def record_case_prices_safely(case: Case, store) -> None:
    """Feeding the memory never blocks the procurement flow."""
    try:
        record_case_prices(case, store)
    except Exception as error:  # e.g. embeddings service down: recorded, flow continues
        from procurement_agent.models.rfq import AuditEvent

        store.append_audit(
            AuditEvent(
                case_id=case.case_id,
                actor="system",
                event="price_memory_failed",
                details={"error": str(error)[:300]},
            )
        )


# --- Similar purchases --------------------------------------------------------------------------


def find_similar(
    description: str,
    specifications: str,
    unit: str | None,
    currency: str | None,
    store,
    exclude_case: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Past prices of items like this one, newest first, and statistics by code over those in the
    same unit and currency."""
    embedder = default_embedder()
    text = f"{description}. {specifications}".strip(". ")
    [vector] = embedder.embed([text], kind="query")
    threshold = MIN_SIMILARITY.get(embedder.model, DEFAULT_MIN_SIMILARITY)
    candidates = store.search_prices(vector, limit=limit * 3, exclude_case=exclude_case)
    best = max((s for _, s in candidates), default=0.0)
    cutoff = (
        max(threshold, best - CLUSTER_MARGIN) if embedder.model not in MIN_SIMILARITY else threshold
    )
    found = [(r, s) for r, s in candidates if s >= cutoff]
    found = sorted(found, key=lambda pair: (pair[0].at, pair[1]), reverse=True)[:limit]
    unit_c = canonical_unit(unit) if unit else None
    currency_c = (currency or "").upper() or None
    same = [
        r
        for r, _ in found
        if (unit_c is None or r.unit == unit_c) and (currency_c is None or r.currency == currency_c)
    ]
    return {
        "query": text,
        "unit": unit_c,
        "currency": currency_c,
        "matches": [
            {
                "description": r.description,
                "specifications": r.specifications,
                "supplier": r.supplier_name,
                "unit_price": r.unit_price,
                "unit": r.unit,
                "currency": r.currency,
                "quantity": r.quantity,
                "date": r.at.isoformat(),
                "source": r.source,
                "bought": r.awarded,
                "case_id": r.case_id,
                "similarity": round(s, 3),
            }
            for r, s in found
        ],
        "stats": stats(same),
        "not_comparable": len(found) - len(same),
    }


def stats(records: list[PriceRecord]) -> dict[str, Any]:
    if not records:
        return {"n": 0}
    prices = [r.unit_price for r in records]
    last = max(records, key=lambda r: r.at)
    bought = [r for r in records if r.awarded]
    return {
        "n": len(records),
        "min": min(prices),
        "max": max(prices),
        "median": round(statistics.median(prices), 4),
        "last": {
            "unit_price": last.unit_price,
            "date": last.at.isoformat(),
            "supplier": last.supplier_name,
            "bought": last.awarded,
        },
        "bought": len(bought),
    }


def pct(value: float, reference: float | None) -> float | None:
    if reference in (None, 0):
        return None
    return round((value - reference) / reference * 100, 1)


# --- Comparison: each quote against history ------------------------------------------------------


def attach_history(comparison, case: Case, store) -> None:
    """Baseline per RFQ item (computed once per RFQ version) and, per quote, the difference of
    its unit price vs the median and the last purchase. Never blocks the comparison."""
    rfq = case.current_rfq
    try:
        key = rfq.content_hash()
        previous = case.comparison.history if case.comparison is not None else []
        if previous and all(b.get("rfq_hash") == key for b in previous):
            baseline = previous
        else:
            baseline = []
            for index, item in enumerate(rfq.items, start=1):
                result = find_similar(
                    item.description,
                    item.specifications or "",
                    item.unit and str(item.unit),
                    rfq.currency,
                    store,
                    exclude_case=case.case_id,
                    limit=10,
                )
                s = result["stats"]
                baseline.append(
                    {
                        "item": index,
                        "rfq_hash": key,
                        "unit": result["unit"],
                        "currency": result["currency"],
                        "n": s["n"],
                        "median": s.get("median"),
                        "min": s.get("min"),
                        "max": s.get("max"),
                        "last_price": s.get("last", {}).get("unit_price"),
                        "last_date": s.get("last", {}).get("date"),
                        "last_supplier": s.get("last", {}).get("supplier"),
                        "not_comparable": result["not_comparable"],
                    }
                )
    except Exception:
        return  # no history is better than no comparison
    comparison.history = baseline
    for row in comparison.rows:
        row.history = []
        for base in baseline:
            index = base["item"] - 1
            price = row.item_unit_prices[index] if index < len(row.item_unit_prices) else None
            same_currency = row.currency == base["currency"]
            row.history.append(
                {
                    "item": base["item"],
                    "unit_price": price,
                    "vs_median_pct": pct(price, base["median"])
                    if price and same_currency
                    else None,
                    "vs_last_pct": pct(price, base["last_price"])
                    if price and same_currency
                    else None,
                }
            )


# --- Importing historical purchases ---------------------------------------------------------

HEADERS = {
    "date": "date",
    "fecha": "date",
    "description": "description",
    "descripcion": "description",
    "item": "description",
    "articulo": "description",
    "specifications": "specifications",
    "especificaciones": "specifications",
    "specs": "specifications",
    "quantity": "quantity",
    "cantidad": "quantity",
    "unit": "unit",
    "unidad": "unit",
    "uom": "unit",
    "unit_price": "unit_price",
    "precio_unitario": "unit_price",
    "price": "unit_price",
    "precio": "unit_price",
    "currency": "currency",
    "moneda": "currency",
    "supplier": "supplier",
    "proveedor": "supplier",
    "reference": "reference",
    "referencia": "reference",
    "po": "reference",
    "oc": "reference",
}


def _rows(data: bytes, filename: str) -> list[dict[str, str]]:
    from procurement_agent.tools.supplier_import import _norm

    if filename.lower().endswith(".xlsx"):
        sheet = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True).active
        table = [
            ["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)
        ]
    elif filename.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t")
        table = list(csv.reader(io.StringIO(text), dialect))
    else:
        raise ValueError("Upload a CSV or XLSX file")
    table = [r for r in table if any(str(c).strip() for c in r)]
    headers = [HEADERS.get(_norm(h)) for h in table[0]] if table else []
    return [
        {f: str(row[i]).strip() for i, f in enumerate(headers) if f and i < len(row)}
        for row in table[1:]
    ]


def preview_history_import(data: bytes, filename: str) -> dict[str, Any]:
    """Each row → a price record or a rejection with the reason. Nothing is saved."""
    rows = []
    for number, row in enumerate(_rows(data, filename), start=2):
        try:
            if not row.get("description"):
                raise ValueError("description is required")
            price = parse_number(row.get("unit_price", ""))
            if price is None or price <= 0:
                raise ValueError(
                    f"unit price '{row.get('unit_price', '')}' is not a positive number"
                )
            quantity = parse_number(row.get("quantity", "")) if row.get("quantity") else None
            if row.get("quantity") and quantity is None:
                raise ValueError(f"quantity '{row['quantity']}' is not a number")
            day = parse_date(row.get("date", ""))
            if day is None:
                raise ValueError(f"date '{row.get('date', '')}' is not a date (YYYY-MM-DD)")
            currency = row.get("currency", "").upper()
            if len(currency) != 3:
                raise ValueError(f"currency '{row.get('currency', '')}' is not a 3-letter code")
            reference = row.get("reference") or f"row-{number}"
            record = PriceRecord(
                source="import",
                source_ref=f"import:{reference}:{row['description'][:60]}:{day}:{price}",
                supplier_name=row.get("supplier") or "(unknown)",
                description=row["description"],
                specifications=row.get("specifications", ""),
                quantity=quantity,
                unit=canonical_unit(row.get("unit")),
                unit_price=price,
                currency=currency,
                at=day,
                awarded=True,
            )
            rows.append({"row": number, "action": "add", "record": record.model_dump(mode="json")})
        except ValueError as error:
            rows.append({"row": number, "action": "reject", "reason": str(error), "input": row})
    return {
        "token": uuid.uuid4().hex[:12],
        "rows": rows,
        "summary": {
            "add": sum(r["action"] == "add" for r in rows),
            "reject": sum(r["action"] == "reject" for r in rows),
        },
    }


def apply_history_import(preview: dict[str, Any], store) -> int:
    records = [
        PriceRecord.model_validate(r["record"]) for r in preview["rows"] if r["action"] == "add"
    ]
    return _save(records, store)


# --- Demo history (clearly labelled "demo") -------------------------------------------------

DEMO_ITEMS = [  # description, specifications, unit, currency, typical price, suppliers
    (
        "Guantes de nitrilo talla M",
        "sin polvo, caja de 100",
        "BOX",
        "MXN",
        245,
        [
            "Ferretería Industrial Central",
            "Protección Industrial Regiomontana",
            "EPP Industrial del Bajío",
        ],
    ),
    (
        "Nitrile gloves size L",
        "powder free, box of 100",
        "BOX",
        "MXN",
        255,
        ["Seguridad Total del Norte", "Protección Industrial Regiomontana"],
    ),
    (
        "Lentes de seguridad claros antiempaño",
        "ANSI Z87.1",
        "PAIR",
        "MXN",
        68,
        ["Protección Industrial Regiomontana", "Seguridad Total del Norte"],
    ),
    (
        "Casco de seguridad clase E",
        "blanco, con suspensión de matraca",
        "EA",
        "MXN",
        185,
        ["Seguridad Total del Norte", "EPP Industrial del Bajío"],
    ),
    (
        "Lámina de acero rolada en frío",
        "calibre 18, 1.2 mm",
        "KG",
        "MXN",
        24.5,
        ["Aceros del Norte", "Steelco Bajío"],
    ),
    (
        "Cold rolled steel sheet",
        "1.5 mm, SAE 1010",
        "KG",
        "MXN",
        25.8,
        ["Aceros del Norte", "Steelco Bajío"],
    ),
    (
        "Bomba centrífuga de acero inoxidable",
        "caudal 20 m3/h, altura 35 m",
        "EA",
        "MXN",
        48500,
        ["Tornillería Regiomontana", "Ferretería Industrial Central"],
    ),
    (
        "Tornillo hexagonal grado 5",
        "1/2 x 2 in, galvanizado",
        "BOX",
        "MXN",
        520,
        ["Tornillería Regiomontana", "Ferretería Industrial Central"],
    ),
    (
        "Silla ergonómica de oficina",
        "respaldo de malla, ajuste lumbar",
        "EA",
        "MXN",
        3900,
        ["Mobiliario Corporativo"],
    ),
    (
        "Azúcar refinada",
        "grado alimenticio, saco de 50 kg",
        "KG",
        "MXN",
        27.5,
        ["Ingredientes del Bajío"],
    ),
    ("Stretch film", "23 micron, 18 in roll", "ROLL", "USD", 19.5, ["CartonPack USA"]),
    ("Etiquetas térmicas", "4 x 6 in, rollo de 500", "ROLL", "MXN", 210, ["Empaques del Norte"]),
]


def demo_history(seed: int = 7, months: int = 18) -> list[PriceRecord]:
    """A realistic synthetic history for demos and evals (source "demo"), never mixed up with
    real data: prices drift up ~0.5% a month with noise; quotes and purchases."""
    rng = random.Random(seed)
    today = date.today()
    records = []
    for n, (description, specs, unit, currency, price, suppliers) in enumerate(DEMO_ITEMS):
        for k in range(rng.randint(8, 12)):
            days_ago = rng.randint(5, months * 30)
            drift = 1 - 0.005 * days_ago / 30
            supplier = rng.choice(suppliers)
            records.append(
                PriceRecord(
                    source="demo",
                    source_ref=f"demo:{seed}:{n}:{k}",
                    supplier_name=supplier,
                    description=description,
                    specifications=specs,
                    quantity=float(rng.choice([10, 20, 40, 50, 100, 500])),
                    unit=unit,
                    unit_price=round(price * drift * rng.uniform(0.92, 1.08), 2),
                    currency=currency,
                    at=today - timedelta(days=days_ago),
                    awarded=rng.random() < 0.6,
                )
            )
    return records


def load_demo_history(store, seed: int = 7) -> int:
    return _save(demo_history(seed), store)
