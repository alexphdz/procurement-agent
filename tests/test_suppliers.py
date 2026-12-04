import json

import pytest

from procurement_agent.suppliers import load_suppliers


def test_default_supplier_db_is_valid():
    suppliers = load_suppliers()
    assert len(suppliers) >= 5
    assert len({s.id for s in suppliers}) == len(suppliers)


def test_duplicate_supplier_ids_are_rejected(tmp_path):
    supplier = load_suppliers()[0].model_dump(mode="json")
    path = tmp_path / "suppliers.json"
    path.write_text(json.dumps([supplier, supplier]))
    with pytest.raises(ValueError, match="Duplicate supplier ids"):
        load_suppliers(path)
