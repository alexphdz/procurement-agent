"""Supplier import from Excel/CSV (Phase 19). Deterministic, no LLM: headers and categories are
recognized in English and Spanish; every row is classified before anything is saved
(add / update / unchanged / reject with the reason). Blank cells of an existing supplier keep
its current value."""

import csv
import io
import unicodedata
import uuid
from typing import Any

import openpyxl
from pydantic import ValidationError

from procurement_agent.config import BuyerConfig
from procurement_agent.models import Supplier, SupplierCategory

FIELDS = {  # normalized header → field
    "id": "id",
    "supplier_id": "id",
    "codigo": "id",
    "clave": "id",
    "name": "name",
    "supplier": "name",
    "nombre": "name",
    "proveedor": "name",
    "razon_social": "name",
    "email": "email",
    "e_mail": "email",
    "correo": "email",
    "correo_electronico": "email",
    "country": "country",
    "pais": "country",
    "city": "city",
    "ciudad": "city",
    "categories": "categories",
    "category": "categories",
    "categorias": "categories",
    "categoria": "categories",
    "giro": "categories",
    "serves_countries": "serves_countries",
    "serves": "serves_countries",
    "atiende": "serves_countries",
    "paises_que_atiende": "serves_countries",
    "lead_time": "lead_time_days",
    "lead_time_days": "lead_time_days",
    "lead_time_(days)": "lead_time_days",
    "tiempo_de_entrega": "lead_time_days",
    "tiempo_de_entrega_(dias)": "lead_time_days",
    "dias_de_entrega": "lead_time_days",
    "currency": "currency",
    "moneda": "currency",
    "incoterm": "default_incoterm",
    "default_incoterm": "default_incoterm",
    "active": "active",
    "activo": "active",
    "estatus": "active",
}

CATEGORY_WORDS = {  # words (normalized) → category, besides the category values themselves
    "metals_steel": ["acero", "metal", "metales", "steel", "lamina"],
    "construction_materials": ["construccion", "materiales_de_construccion", "construction"],
    "food_ingredients": ["alimentos", "ingredientes", "food"],
    "chemicals": ["quimicos", "quimico", "chemical"],
    "packaging": ["empaque", "embalaje", "envase"],
    "textiles": ["textil", "telas"],
    "industrial_mro": ["mro", "ferreteria", "tornilleria", "mantenimiento_industrial"],
    "industrial_equipment": ["equipo_industrial", "maquinaria", "bombas", "equipment"],
    "electrical_electronics": ["electrico", "electronica", "material_electrico", "electrical"],
    "it_hardware_software": ["ti", "it", "computo", "software", "hardware"],
    "logistics_services": ["logistica", "transporte", "fletes", "logistics"],
    "fleet_automotive": ["flotilla", "automotriz", "refacciones_automotrices"],
    "testing_services": ["laboratorio", "pruebas", "analisis", "testing"],
    "maintenance_services": ["servicios_de_mantenimiento", "mantenimiento", "maintenance"],
    "office_furniture": ["mobiliario", "muebles_de_oficina", "oficina", "furniture"],
    "safety_ppe": ["epp", "seguridad", "equipo_de_proteccion", "ppe", "safety"],
}
_CATEGORIES = {c.value: c.value for c in SupplierCategory} | {
    word: category for category, words in CATEGORY_WORDS.items() for word in words
}
YES = {"si", "yes", "true", "1", "activo", "active", "x"}
NO = {"no", "false", "0", "inactivo", "inactive"}
TEMPLATE = "Name,Email,Country,City,Categories,Lead time (days),Currency,Serves countries,Active\n"


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return "_".join(text.strip().lower().replace("-", " ").split())


def read_rows(data: bytes, filename: str) -> list[dict[str, str]]:
    name = filename.lower()
    if name.endswith(".xlsx"):
        sheet = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True).active
        table = [
            ["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)
        ]
    elif name.endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t") if text else "excel"
        table = list(csv.reader(io.StringIO(text), dialect))
    else:
        raise ValueError("Upload a CSV or XLSX file")
    table = [row for row in table if any(str(c).strip() for c in row)]
    if not table:
        return []
    headers = [FIELDS.get(_norm(h)) for h in table[0]]
    return [
        {f: str(row[i]).strip() for i, f in enumerate(headers) if f and i < len(row)}
        for row in table[1:]
    ]


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.replace(";", ",").replace("|", ",").split(",") if v.strip()]


def _categories(value: str) -> list[str]:
    result, unknown = [], []
    for raw in _list(value):
        category = _CATEGORIES.get(_norm(raw))
        (result.append(category) if category else unknown.append(raw))
    if unknown:
        valid = ", ".join(c.value for c in SupplierCategory)
        raise ValueError(
            f"unknown category {', '.join(unknown)} (valid: {valid}, or Spanish "
            "names like EPP, acero, ferretería)"
        )
    return list(dict.fromkeys(result))


def _row_supplier(
    row: dict[str, str], current: Supplier | None, config: BuyerConfig, new_id: str
) -> tuple[dict, str]:
    """The supplier as it would be saved, and a note about defaults used."""
    data = current.model_dump(mode="json") if current else {"id": new_id, "active": True}
    notes = []
    for field in ("name", "email", "city", "currency", "default_incoterm"):
        if row.get(field):
            data[field] = (
                row[field].upper() if field in ("currency", "default_incoterm") else row[field]
            )
    if row.get("country"):
        data["country"] = row["country"].upper()
    if row.get("categories"):
        data["categories"] = _categories(row["categories"])
    if row.get("serves_countries"):
        data["serves_countries"] = [c.upper() for c in _list(row["serves_countries"])]
    if row.get("lead_time_days"):
        try:
            data["lead_time_days"] = int(float(row["lead_time_days"]))
        except ValueError as error:
            raise ValueError(f"lead time '{row['lead_time_days']}' is not a number") from error
    if row.get("active"):
        flag = _norm(row["active"])
        if flag not in YES | NO:
            raise ValueError(f"active '{row['active']}' is not yes/no")
        data["active"] = flag in YES
    if current is None:  # defaults only for new suppliers
        if "serves_countries" not in data and data.get("country"):
            data["serves_countries"] = [data["country"]]
        if "currency" not in data and data.get("country"):
            data["currency"] = config.currency_by_country.get(data["country"], "USD")
        if "lead_time_days" not in data:
            data["lead_time_days"] = 0
            notes.append("lead time unknown (0): the quote will tell")
        data.setdefault("city", "(not given)")
    return data, "; ".join(notes)


def preview_import(data: bytes, filename: str, config: BuyerConfig) -> dict[str, Any]:
    """Classify every row; nothing is saved. The result is what `apply_import` saves."""
    from procurement_agent.tools.suppliers import load_suppliers

    existing = load_suppliers()
    by_id = {s.id: s for s in existing}
    by_email = {s.email.casefold(): s for s in existing}
    by_name = {s.name.casefold(): s for s in existing}
    next_number = len([s for s in existing if s.id.startswith("SUP-A")]) + 1
    seen_emails: set[str] = set()
    rows = []
    for number, row in enumerate(read_rows(data, filename), start=2):  # row 1 = headers
        result: dict[str, Any] = {"row": number, "input": row, "note": ""}
        email = row.get("email", "").casefold()
        current = (
            by_id.get(row.get("id", ""))
            or by_email.get(email)
            or by_name.get(row.get("name", "").casefold())
        )
        try:
            if not row.get("email") and current is None:
                raise ValueError("email is required for a new supplier")
            if email and email in seen_emails:
                raise ValueError(f"duplicate of an earlier row (same email {row['email']})")
            seen_emails.add(email)
            new_id = row.get("id") or f"SUP-A{next_number:03d}"
            data, note = _row_supplier(row, current, config, new_id)
            supplier = Supplier.model_validate(data)
        except ValidationError as error:
            fields = ", ".join(str(e["loc"][0]) for e in error.errors())
            rows.append({**result, "action": "reject", "reason": f"invalid {fields}"})
            continue
        except ValueError as error:
            rows.append({**result, "action": "reject", "reason": str(error)})
            continue
        saved = supplier.model_dump(mode="json")
        if current is None:
            next_number += 0 if row.get("id") else 1
            rows.append({**result, "action": "add", "supplier": saved, "note": note})
            continue
        before = current.model_dump(mode="json")
        changes = {k: [before[k], saved[k]] for k in saved if before.get(k) != saved[k]}
        rows.append(
            {
                **result,
                "action": "update" if changes else "unchanged",
                "supplier": saved,
                "changes": changes,
                "note": note,
            }
        )
    summary = {
        a: sum(r["action"] == a for r in rows) for a in ("add", "update", "unchanged", "reject")
    }
    return {"token": uuid.uuid4().hex[:12], "rows": rows, "summary": summary}


def apply_import(preview: dict[str, Any]) -> dict[str, int]:
    """Save the rows a preview classified as add/update (source: import)."""
    from procurement_agent.store import open_store

    store = open_store()
    counts = {"added": 0, "updated": 0}
    for row in preview["rows"]:
        if row["action"] in ("add", "update"):
            store.save_supplier(Supplier.model_validate(row["supplier"]), source="import")
            counts["added" if row["action"] == "add" else "updated"] += 1
    return counts
