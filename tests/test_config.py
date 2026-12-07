import json

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.models import Currency, IncotermRule


def test_default_buyer_config_loads():
    config = load_buyer_config()
    assert config.default_incoterm_rule == IncotermRule.DAP
    assert config.rfq_response_days == 5
    assert (config.min_suppliers_per_rfq, config.max_suppliers_per_rfq) == (2, 4)


def test_site_country_from_delivery_site():
    config = load_buyer_config()
    assert config.site_country("Monterrey / Plant 02") == "MX"
    assert config.site_country("Calgary / Site 4") == "CA"
    assert config.currency_by_country["CA"] == Currency.CAD


@pytest.mark.parametrize("site", [None, "", "Atlantis / Plant 9"])
def test_unknown_site_is_none_not_guessed(site):
    assert load_buyer_config().site_country(site) is None


def test_site_country_without_currency_is_rejected(tmp_path):
    data = json.loads(load_buyer_config().model_dump_json())
    data["sites"]["Tokyo"] = "JP"
    path = tmp_path / "buyer.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="No currency configured"):
        load_buyer_config(path)


def test_min_suppliers_cannot_exceed_max(tmp_path):
    data = json.loads(load_buyer_config().model_dump_json())
    data["min_suppliers_per_rfq"] = 5
    path = tmp_path / "buyer.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_buyer_config(path)


def test_comparison_defaults():
    config = load_buyer_config()
    assert (config.comparison_weights.price, config.comparison_weights.lead_time) == (0.7, 0.3)
    assert config.comparison_formats == ["XLSX"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("comparison_weights", {"price": 0.7, "lead_time": 0.7}),  # does not add up to 1
        ("comparison_formats", ["XLSX", "PPTX"]),  # unknown format
        ("comparison_formats", []),  # at least one format
    ],
)
def test_invalid_comparison_settings_are_rejected(tmp_path, key, value):
    data = json.loads(load_buyer_config().model_dump_json())
    data[key] = value
    path = tmp_path / "buyer.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_buyer_config(path)
