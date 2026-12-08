"""Supplier tools (Phase 2). Deterministic: no LLM."""

import json
import os
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError

from procurement_agent.models import Supplier, SupplierCategory

DEFAULT_SUPPLIERS_PATH = Path(__file__).resolve().parents[3] / "data" / "suppliers.json"

_suppliers_adapter = TypeAdapter(list[Supplier])


class SupplierSearchResult(BaseModel):
    suppliers: list[Supplier]
    # Matching suppliers whose lead time would miss the required date (shown, never invited).
    excluded_by_lead_time: list[str]


def added_suppliers_path() -> Path:
    """Suppliers the buyer typed by hand (Phase 14), kept in the runtime folder."""
    runtime = os.environ.get("PROCURE_RUNTIME_DIR") or DEFAULT_SUPPLIERS_PATH.parents[1] / "runtime"
    return Path(runtime) / "suppliers_added.json"


def load_suppliers(path: Path = DEFAULT_SUPPLIERS_PATH) -> list[Supplier]:
    """Load and validate the supplier database (+ the buyer's added suppliers). Fails on
    duplicate IDs."""
    suppliers = _suppliers_adapter.validate_python(json.loads(path.read_text(encoding="utf-8")))
    added = added_suppliers_path()
    if path == DEFAULT_SUPPLIERS_PATH and added.exists():
        suppliers += _suppliers_adapter.validate_python(json.loads(added.read_text("utf-8")))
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


def add_supplier(
    name: str,
    email: str,
    country: str,
    category: str,
    city: str = "",
    currency: str | None = None,
) -> Supplier:
    """A supplier typed by the buyer. Validated like any supplier and saved for next time.
    Lead time is unknown (0): the quote tells it."""
    from procurement_agent.config import load_buyer_config

    try:
        category = SupplierCategory(category)
    except ValueError as error:
        raise ValueError(f"Unknown category '{category}'") from error
    country = country.strip().upper()
    config = load_buyer_config()
    path = added_suppliers_path()
    added = json.loads(path.read_text("utf-8")) if path.exists() else []
    try:
        supplier = Supplier(
            id=f"SUP-A{len(added) + 1:03d}",
            name=name.strip(),
            email=email.strip(),
            country=country,
            city=city.strip() or "(not given)",
            categories=[category],
            serves_countries=[country],
            lead_time_days=0,
            currency=currency or config.currency_by_country.get(country, "USD"),
        )
    except ValidationError as error:
        fields = ", ".join(str(e["loc"][0]) for e in error.errors())
        raise ValueError(f"Invalid supplier ({fields}): check the email and country") from error
    if any(s["email"].casefold() == supplier.email.casefold() for s in added):
        raise ValueError(f"A supplier with email {supplier.email} was already added")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([*added, supplier.model_dump(mode="json")], indent=2), "utf-8")
    return supplier
