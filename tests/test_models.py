import pytest
from pydantic import ValidationError

from procurement_agent.models import Incoterm, IncotermRule, LineItem, PurchaseRequest


def _item(**overrides):
    data = {"description": "Refined sugar", "quantity": 5000, "unit": "KG"}
    return {**data, **overrides}


def _request(**overrides):
    data = {
        "source_format": "txt",
        "request_id": "PR-26-4202",
        "department": "Warehouse",
        "requisition_approval": "APPROVED",
        "items": [_item()],
        "required_by": "2026-12-18",
    }
    return {**data, **overrides}


def test_complete_request_has_no_missing_fields():
    request = PurchaseRequest.model_validate(_request())
    assert request.missing_fields == []
    assert request.priority == "UNKNOWN"  # not stated → UNKNOWN, never guessed


def test_missing_quantity_unit_and_date_are_listed():
    request = PurchaseRequest.model_validate(
        _request(items=[_item(quantity=None, unit=None)], required_by=None)
    )
    assert request.missing_fields == ["items[1].quantity", "items[1].unit", "required_by"]


def test_missing_fields_is_in_the_serialized_output():
    request = PurchaseRequest.model_validate(_request(required_by=None))
    assert request.model_dump()["missing_fields"] == ["required_by"]


@pytest.mark.parametrize("quantity", [0, -5])
def test_line_item_rejects_non_positive_quantity(quantity):
    with pytest.raises(ValidationError):
        LineItem.model_validate(_item(quantity=quantity))


def test_purchase_request_requires_items():
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(items=[]))


def test_request_has_no_currency_or_incoterm():
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(currency="MXN"))
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(incoterm={"rule": "DAP", "named_place": "WH01"}))


@pytest.mark.parametrize("named_place", ["", "   "])
def test_incoterm_requires_named_place(named_place):
    with pytest.raises(ValidationError):
        Incoterm.model_validate({"rule": "FOB", "named_place": named_place})


def test_incoterm_rejects_unknown_rule():
    with pytest.raises(ValidationError):
        Incoterm.model_validate({"rule": "DDU", "named_place": "Laredo"})  # retired in 2010


def test_incoterms_2020_has_all_11_rules():
    assert len(IncotermRule) == 11


def test_rejects_unknown_unit_and_status():
    with pytest.raises(ValidationError):
        LineItem.model_validate(_item(unit="pallet"))
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(requisition_approval="maybe"))


def test_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(invented_field="x"))
