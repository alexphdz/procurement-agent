import json
from pathlib import Path

from pydantic import TypeAdapter

from procurement_agent.models import Supplier

DEFAULT_SUPPLIERS_PATH = Path(__file__).resolve().parents[2] / "data" / "suppliers.json"

_suppliers_adapter = TypeAdapter(list[Supplier])


def load_suppliers(path: Path = DEFAULT_SUPPLIERS_PATH) -> list[Supplier]:
    """Load and validate the simulated supplier database. Fails on duplicate IDs."""
    suppliers = _suppliers_adapter.validate_python(json.loads(path.read_text(encoding="utf-8")))
    ids = [s.id for s in suppliers]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"Duplicate supplier ids: {sorted(duplicates)}")
    return suppliers
