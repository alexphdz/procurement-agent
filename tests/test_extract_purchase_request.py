import pytest

from procurement_agent.llm.client import LLMOutputError
from procurement_agent.models import ApprovalStatus, InboundDocument, SourceFormat, Unit
from procurement_agent.models.extraction import ExtractedItem, ExtractedRequest
from procurement_agent.tools.intake import ExtractionError, extract_purchase_request

DOC = InboundDocument(
    source_format=SourceFormat.TXT,
    file_name="PR-26-4202.txt",
    text="Could you arrange 5000 KG of refined sugar for Puebla / WH01? Approval: Approved.",
)


def _item(**overrides) -> ExtractedItem:
    data = {
        "description": "Refined sugar",
        "quantity": "5000",
        "unit_text": "KG",
        "specifications": "Food grade; 25 kg bags",
    }
    return ExtractedItem.model_validate({**data, **overrides})


def _extracted(**overrides) -> ExtractedRequest:
    data = {
        "request_id": "PR-26-4202",
        "requested_on": "2026-12-03",
        "department": "Warehouse",
        "requester": "",
        "delivery_site": "Puebla / WH01",
        "cost_center": "",
        "requisition_approval": "APPROVED",
        "priority": "NORMAL",
        "business_reason": "",
        "contract_reference": "",
        "items": [_item()],
        "required_by": "2026-12-18",
        "spec_gaps": [],
        "spec_suggestions": [],
    }
    return ExtractedRequest.model_validate({**data, **overrides})


class FakeLLM:
    """Returns (or raises) the queued responses in order and records each call."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def extract(self, system_prompt, user_text, output_model):
        self.calls.append({"system_prompt": system_prompt, "user_text": user_text})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def test_valid_extraction_builds_purchase_request():
    llm = FakeLLM(_extracted())
    request = extract_purchase_request(DOC, llm)

    assert request.source_format == SourceFormat.TXT
    assert request.request_id == "PR-26-4202"
    assert request.requisition_approval == ApprovalStatus.APPROVED
    assert request.items[0].unit == Unit.KG
    assert request.required_by.isoformat() == "2026-12-18"
    assert request.missing_fields == []
    assert DOC.text in llm.calls[0]["user_text"]


def test_unknown_unit_becomes_missing_not_guessed():
    request = extract_purchase_request(DOC, FakeLLM(_extracted(items=[_item(unit_text="dozen")])))
    assert request.items[0].unit is None
    assert "items[1].unit" in request.missing_fields


def test_blank_fields_become_none():
    request = extract_purchase_request(DOC, FakeLLM(_extracted(items=[_item(quantity="")])))
    assert request.cost_center is None
    assert request.contract_reference is None
    assert request.items[0].quantity is None
    assert "items[1].quantity" in request.missing_fields


def test_quantity_with_thousands_separator_is_parsed():
    doc = DOC.model_copy(update={"text": "Please increase to 6,000 KG of refined sugar."})
    request = extract_purchase_request(doc, FakeLLM(_extracted(items=[_item(quantity="6,000")])))
    assert request.items[0].quantity == 6000


def test_unparseable_date_becomes_missing():
    request = extract_purchase_request(DOC, FakeLLM(_extracted(required_by="next Friday")))
    assert request.required_by is None
    assert "required_by" in request.missing_fields


def test_invalid_output_is_retried_once():
    llm = FakeLLM(LLMOutputError("bad json"), _extracted())
    request = extract_purchase_request(DOC, llm)
    assert request.request_id == "PR-26-4202"
    assert len(llm.calls) == 2


def test_output_that_fails_business_validation_is_retried():
    llm = FakeLLM(_extracted(items=[_item(quantity="0")]), _extracted())
    extract_purchase_request(DOC, llm)
    assert len(llm.calls) == 2


def test_second_failure_raises_instead_of_correcting():
    llm = FakeLLM(LLMOutputError("bad"), _extracted(items=[]))
    with pytest.raises(ExtractionError):
        extract_purchase_request(DOC, llm)
    assert len(llm.calls) == 2


def test_spec_suggestions_are_kept_separate_from_gaps():
    llm = FakeLLM(_extracted(spec_suggestions=["sugar grade (ICUMSA)", " "]))
    request = extract_purchase_request(DOC, llm)
    assert request.spec_suggestions == ["sugar grade (ICUMSA)"]
    assert request.spec_gaps == []
