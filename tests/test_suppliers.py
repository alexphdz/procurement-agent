import json

import pytest

from procurement_agent.models import SupplierCategory
from procurement_agent.tools.suppliers import load_suppliers


def test_default_supplier_db_is_valid():
    suppliers = load_suppliers()
    assert len(suppliers) >= 25
    assert len({s.id for s in suppliers}) == len(suppliers)
    assert any(not s.active for s in suppliers)  # keeps the "inactive" filter testable


def test_every_supplier_country_code_is_iso2():
    for supplier in load_suppliers():
        assert all(len(c) == 2 and c.isupper() for c in supplier.serves_countries), supplier.id


def test_unknown_category_is_rejected(tmp_path):
    supplier = load_suppliers()[0].model_dump(mode="json")
    supplier["categories"] = ["rocket_fuel"]
    path = tmp_path / "suppliers.json"
    path.write_text(json.dumps([supplier]))
    with pytest.raises(ValueError):
        load_suppliers(path)


def test_duplicate_supplier_ids_are_rejected(tmp_path):
    supplier = load_suppliers()[0].model_dump(mode="json")
    path = tmp_path / "suppliers.json"
    path.write_text(json.dumps([supplier, supplier]))
    with pytest.raises(ValueError, match="Duplicate supplier ids"):
        load_suppliers(path)


def test_categories_cover_the_main_buyer_needs():
    used = {c for s in load_suppliers() if s.active for c in s.categories}
    assert SupplierCategory.METALS_STEEL in used
    assert SupplierCategory.LOGISTICS_SERVICES in used
