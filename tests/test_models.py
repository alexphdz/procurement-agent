import pytest
from pydantic import ValidationError

from procurement_agent.models import Incoterm, LineItem, PurchaseRequest


def _item(**overrides):
    data = {"description": "Guantes de nitrilo talla M", "quantity": 10, "unit": "box"}
    return {**data, **overrides}


def _request(**overrides):
    data = {
        "channel": "email_text",
        "requester_area": "Almacén",
        "items": [_item()],
        "currency": "MXN",
        "delivery_location": "Planta Querétaro",
    }
    return {**data, **overrides}


def test_valid_purchase_request():
    incoterm = {"rule": "DAP", "named_place": "Planta Querétaro"}
    request = PurchaseRequest.model_validate(_request(incoterm=incoterm))
    assert request.items[0].quantity == 10
    assert request.incoterm.rule == "DAP"


@pytest.mark.parametrize("quantity", [0, -5])
def test_line_item_rejects_non_positive_quantity(quantity):
    with pytest.raises(ValidationError):
        LineItem.model_validate(_item(quantity=quantity))


def test_purchase_request_requires_items():
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(items=[]))


@pytest.mark.parametrize("named_place", ["", "   "])
def test_incoterm_requires_named_place(named_place):
    with pytest.raises(ValidationError):
        Incoterm.model_validate({"rule": "FOB", "named_place": named_place})


def test_incoterm_rejects_unknown_rule():
    with pytest.raises(ValidationError):
        Incoterm.model_validate({"rule": "DDU", "named_place": "Laredo"})  # retired in 2010


def test_incoterms_2020_has_all_11_rules():
    from procurement_agent.models import IncotermRule

    assert len(IncotermRule) == 11


def test_rejects_unknown_unit_and_currency():
    with pytest.raises(ValidationError):
        LineItem.model_validate(_item(unit="pallet"))
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(currency="JPY"))


def test_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate(_request(invented_field="x"))
