"""Phase 19: supplier directory — Excel/CSV import with preview, edits, used by the agent."""

import io
from datetime import date

import openpyxl
import pytest
from procurement_agent.tools.supplier_import import apply_import, preview_import

from procurement_agent.config import load_buyer_config
from procurement_agent.models import SupplierCategory
from procurement_agent.tools.suppliers import load_suppliers, search_suppliers

CSV = (
    "Nombre,Correo,País,Ciudad,Categorías,Tiempo de entrega,Moneda,Activo\n"
    "Guantes del Bajío,ventas@gb.example,MX,León,EPP,4,MXN,sí\n"
    "Aceros del Norte,ventas@acerosnorte.example,MX,Monterrey,acero,9,MXN,si\n"  # update SUP-001
    # blank cells in an existing supplier mean "keep": nothing changes
    "Steelco Bajío,cotizaciones@steelco-bajio.example,MX,Querétaro,"
    "metals_steel;construction_materials,,MXN,\n"
    "Sin correo,,MX,Puebla,EPP,3,MXN,si\n"
    "Raro,raro@x.example,MX,Puebla,cohetes,3,MXN,si\n"
    "Duplicado,ventas@gb.example,MX,León,EPP,4,MXN,si\n"
).encode()


def _actions(preview):
    return [(r["row"], r["action"]) for r in preview["rows"]]


def test_preview_classifies_every_row_and_saves_nothing():
    before = len(load_suppliers())
    preview = preview_import(CSV, "proveedores.csv", load_buyer_config())
    assert _actions(preview) == [
        (2, "add"),
        (3, "update"),
        (4, "unchanged"),
        (5, "reject"),
        (6, "reject"),
        (7, "reject"),
    ]
    rows = preview["rows"]
    assert rows[0]["supplier"]["categories"] == ["safety_ppe"]  # "EPP" understood
    assert rows[1]["changes"] == {"lead_time_days": [6, 9]}  # by email: SUP-001
    assert "email" in rows[3]["reason"]
    assert "cohetes" in rows[4]["reason"] and "duplicate" in rows[5]["reason"].lower()
    assert preview["summary"] == {"add": 1, "update": 1, "unchanged": 1, "reject": 3}
    assert len(load_suppliers()) == before


def test_apply_saves_adds_and_updates_and_the_agent_finds_them():
    preview = preview_import(CSV, "proveedores.csv", load_buyer_config())
    counts = apply_import(preview)
    assert counts == {"added": 1, "updated": 1}
    suppliers = {s.name: s for s in load_suppliers()}
    assert suppliers["Aceros del Norte"].lead_time_days == 9
    new = suppliers["Guantes del Bajío"]
    found = search_suppliers(SupplierCategory.SAFETY_PPE, "MX", None, date(2026, 12, 4))
    assert new.id in [s.id for s in found.suppliers]


def test_xlsx_with_english_headers():
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(
        [
            "Name",
            "Email",
            "Country",
            "City",
            "Categories",
            "Lead time (days)",
            "Currency",
            "Serves countries",
        ]
    )
    sheet.append(
        ["Bolt Co", "sales@bolt.example", "US", "Austin", "industrial_mro", 5, "USD", "US, MX"]
    )
    data = io.BytesIO()
    book.save(data)
    row = preview_import(data.getvalue(), "suppliers.xlsx", load_buyer_config())["rows"][0]
    assert row["action"] == "add" and row["supplier"]["serves_countries"] == ["US", "MX"]


def test_missing_lead_time_and_currency_get_defaults_with_a_note():
    csv = "Nombre,Correo,País,Ciudad,Categorías\nX,x@x.example,MX,Puebla,EPP\n".encode()
    row = preview_import(csv, "p.csv", load_buyer_config())["rows"][0]
    assert row["supplier"]["currency"] == "MXN" and row["supplier"]["lead_time_days"] == 0
    assert "lead time" in row["note"]


def test_unknown_file_type_is_refused():
    with pytest.raises(ValueError, match="CSV or XLSX"):
        preview_import(b"x", "p.pdf", load_buyer_config())


def test_edit_a_supplier_through_the_store():
    from procurement_agent.store import open_store

    store = open_store()
    supplier = next(s for s in load_suppliers() if s.id == "SUP-002")
    store.save_supplier(supplier.model_copy(update={"active": False}), source="manual")
    assert not next(s for s in load_suppliers() if s.id == "SUP-002").active


# --- API + UI page ---------------------------------------------------------------------------


def test_api_preview_apply_list_and_edit(tmp_path):
    from fastapi.testclient import TestClient

    from procurement_agent.server import create_app
    from procurement_agent.store import open_store

    client = TestClient(
        create_app(store=open_store(), config=load_buyer_config(), llm_factory=lambda: None)
    )
    preview = client.post(
        "/api/suppliers/import/preview", files={"file": ("p.csv", CSV, "text/csv")}
    ).json()
    assert preview["summary"]["add"] == 1
    assert client.post("/api/suppliers/import/apply", json={"token": preview["token"]}).json() == {
        "added": 1,
        "updated": 1,
    }
    listing = client.get("/api/suppliers").json()["suppliers"]
    assert any(s["name"] == "Guantes del Bajío" for s in listing)
    edited = client.patch("/api/suppliers/SUP-002", json={"lead_time_days": 11, "active": False})
    assert edited.status_code == 200 and edited.json()["lead_time_days"] == 11
    bad = client.patch("/api/suppliers/SUP-002", json={"email": "nope"})
    assert bad.status_code == 409
    assert client.get("/api/suppliers/template.csv").text.startswith("Name,Email")
