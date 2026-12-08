import pytest

from procurement_agent.models import Unit
from procurement_agent.rules.units import normalize_unit


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("EA", Unit.EA),
        ("pcs", Unit.EA),
        ("pieza", Unit.EA),
        ("pzas", Unit.EA),
        ("pares", Unit.PAIR),
        ("pairs", Unit.PAIR),
        ("kg", Unit.KG),
        ("Kilograms", Unit.KG),
        ("L", Unit.L),
        ("litre", Unit.L),
        ("m³", Unit.M3),
        ("M3", Unit.M3),
        ("rolls", Unit.ROLL),
        ("licence", Unit.LICENSE),
        ("PALLET-MONTH", Unit.PALLET_MONTH),
        (" pallet month ", Unit.PALLET_MONTH),
    ],
)
def test_known_aliases_are_normalized(raw, expected):
    assert normalize_unit(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "pallet", "dozen", "lote"])
def test_unknown_unit_is_none_not_guessed(raw):
    assert normalize_unit(raw) is None
