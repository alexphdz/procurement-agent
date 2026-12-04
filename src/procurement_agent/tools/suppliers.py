"""Supplier tools (Phase 2). Deterministic: no LLM."""

import json
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from procurement_agent.models import Supplier, SupplierCategory

DEFAULT_SUPPLIERS_PATH = Path(__file__).resolve().parents[3] / "data" / "suppliers.json"

_suppliers_adapter = TypeAdapter(list[Supplier])


class SupplierSearchResult(BaseModel):
    suppliers: list[Supplier]
    # Matching suppliers whose lead time would miss the required date (shown, never invited).
    excluded_by_lead_time: list[str]


def load_suppliers(path: Path = DEFAULT_SUPPLIERS_PATH) -> list[Supplier]:
    """Load and validate the simulated supplier database. Fails on duplicate IDs."""
    suppliers = _suppliers_adapter.validate_python(json.loads(path.read_text(encoding="utf-8")))
    ids = [s.id for s in suppliers]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"Duplicate supplier ids: {sorted(duplicates)}")
    return suppliers


def search_suppliers(
    category: SupplierCategory,
    country: str,
    required_by: date | None,
    today: date,
    suppliers: list[Supplier] | None = None,
) -> SupplierSearchResult:
    """Active suppliers of `category` serving `country` that can deliver by `required_by`.

    Sorted by lead time (fastest first). Without a required date, lead time is not filtered.
    """
    candidates = [
        s
        for s in (suppliers if suppliers is not None else load_suppliers())
        if s.active and category in s.categories and country in s.serves_countries
    ]
    fits, late = [], []
    for supplier in candidates:
        arrival = today + timedelta(days=supplier.lead_time_days)
        (fits if required_by is None or arrival <= required_by else late).append(supplier)
    fits.sort(key=lambda s: (s.lead_time_days, s.id))
    return SupplierSearchResult(suppliers=fits, excluded_by_lead_time=[s.id for s in late])
