from datetime import date

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.models import Supplier, SupplierCategory
from procurement_agent.tools.suppliers import search_suppliers

TODAY = date(2026, 12, 4)


def _supplier(id_, **overrides) -> Supplier:
    data = {
        "id": id_,
        "name": f"Supplier {id_}",
        "email": f"{id_.lower()}@example.com",
        "country": "MX",
        "city": "Monterrey",
        "categories": ["metals_steel"],
        "serves_countries": ["MX"],
        "lead_time_days": 5,
        "currency": "MXN",
    }
    return Supplier.model_validate({**data, **overrides})


SUPPLIERS = [
    _supplier("S1"),
    _supplier("S2", lead_time_days=3),
    _supplier("S3", categories=["packaging"]),  # wrong category
    _supplier("S4", serves_countries=["US"]),  # does not serve MX
    _supplier("S5", active=False),  # inactive
    _supplier("S6", lead_time_days=30),  # too slow
]


def _search(**overrides):
    params = {
        "suppliers": SUPPLIERS,
        "category": SupplierCategory.METALS_STEEL,
        "country": "MX",
        "required_by": date(2026, 12, 20),
        "today": TODAY,
    }
    return search_suppliers(**{**params, **overrides})


def test_filters_by_category_country_active_and_lead_time():
    result = _search()
    assert [s.id for s in result.suppliers] == ["S2", "S1"]  # fastest first
    assert result.excluded_by_lead_time == ["S6"]


def test_lead_time_must_fit_before_required_date():
    result = _search(required_by=date(2026, 12, 8))  # 4 days available
    assert [s.id for s in result.suppliers] == ["S2"]
    assert sorted(result.excluded_by_lead_time) == ["S1", "S6"]


def test_delivery_exactly_on_required_date_fits():
    result = _search(required_by=date(2026, 12, 9))  # S1: 4 Dec + 5 days = 9 Dec
    assert "S1" in [s.id for s in result.suppliers]


def test_no_required_date_means_no_lead_time_filter():
    result = _search(required_by=None)
    assert {s.id for s in result.suppliers} == {"S1", "S2", "S6"}


def test_no_match_returns_empty_result():
    result = _search(country="FR")
    assert result.suppliers == []


def test_real_database_has_two_steel_suppliers_for_monterrey():
    result = search_suppliers(
        category=SupplierCategory.METALS_STEEL,
        country="MX",
        required_by=date(2026, 12, 20),
        today=TODAY,
    )
    assert len(result.suppliers) >= 2


# --- site → country (finding a known city inside free text) -------------------------------------


@pytest.mark.parametrize(
    ("site", "country"),
    [
        ("Monterrey / Plant 02", "MX"),
        ("planta de Monterrey", "MX"),
        ("Plant 02, monterrey", "MX"),
        ("Calgary / Site 4", "CA"),
    ],
)
def test_site_country_finds_known_city_in_text(site, country):
    assert load_buyer_config().site_country(site) == country


@pytest.mark.parametrize("site", ["Atlantis / Plant 9", "Monterrey or Madrid", None, ""])
def test_site_country_is_none_when_unknown_or_ambiguous(site):
    assert load_buyer_config().site_country(site) is None
