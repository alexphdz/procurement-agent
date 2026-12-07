import pytest

from procurement_agent.rules.parsing import parse_date, parse_int, parse_number


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("5000", 5000),
        ("5,000", 5000),
        ("$1,200.50", 1200.5),
        ("MXN 250", 250),
        ("", None),
        ("TBD", None),
    ],
)
def test_parse_number(raw, value):
    assert parse_number(raw) == value


def test_parse_int_rejects_fractions():
    assert parse_int("7") == 7
    assert parse_int("7.5") is None


def test_parse_date_is_iso_only():
    assert str(parse_date("2026-12-31")) == "2026-12-31"
    assert parse_date("31/12/2026") is None
