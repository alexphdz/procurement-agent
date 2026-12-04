import pytest

from procurement_agent.models import NextAction, PurchaseRequest
from procurement_agent.rules.next_action import decide_next_action


def _request(**overrides) -> PurchaseRequest:
    data = {
        "source_format": "txt",
        "requisition_approval": "APPROVED",
        "items": [{"description": "Hex bolt M8 x 25", "quantity": 10000, "unit": "EA"}],
        "required_by": "2026-12-18",
    }
    return PurchaseRequest.model_validate({**data, **overrides})


def test_cancelled_is_never_sourced_even_if_incomplete():
    decision = decide_next_action(_request(requisition_approval="CANCELLED", required_by=None))
    assert decision.action == NextAction.DO_NOT_SOURCE


def test_missing_critical_data_asks_for_clarification():
    decision = decide_next_action(_request(required_by=None))
    assert decision.action == NextAction.CLARIFY
    assert "missing: required_by" in decision.reasons


def test_spec_gaps_ask_for_clarification():
    decision = decide_next_action(_request(spec_gaps=["flow/head not specified"]))
    assert decision.action == NextAction.CLARIFY
    assert "spec gap: flow/head not specified" in decision.reasons


def test_spec_suggestions_do_not_block():
    decision = decide_next_action(_request(spec_suggestions=["brand or tread pattern"]))
    assert decision.action == NextAction.RFQ


def test_clarify_also_reports_missing_approval():
    # C027: draft request without required date → clarify both
    decision = decide_next_action(_request(requisition_approval="DRAFT", required_by=None))
    assert decision.action == NextAction.CLARIFY
    assert "requisition approval is DRAFT" in decision.reasons


@pytest.mark.parametrize("status", ["PENDING", "DRAFT", "UNKNOWN"])
def test_not_approved_is_held(status):
    # Ambiguous approval (UNKNOWN) counts as not approved.
    decision = decide_next_action(_request(requisition_approval=status))
    assert decision.action == NextAction.HOLD_FOR_APPROVAL


def test_pending_with_contract_is_held_before_release():
    decision = decide_next_action(
        _request(requisition_approval="PENDING", contract_reference="CTR-1")
    )
    assert decision.action == NextAction.HOLD_FOR_APPROVAL


def test_contract_reference_goes_to_contract_release():
    decision = decide_next_action(_request(contract_reference="CTR-26-018"))
    assert decision.action == NextAction.CONTRACT_RELEASE
    assert "contract: CTR-26-018" in decision.reasons


def test_complete_approved_request_goes_to_rfq():
    decision = decide_next_action(_request())
    assert decision.action == NextAction.RFQ
