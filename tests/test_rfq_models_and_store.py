from datetime import UTC, date, datetime

import pytest

from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.rfq import (
    ApprovalDecision,
    ApprovalRecord,
    AuditEvent,
    Case,
    CaseState,
    Rfq,
)
from procurement_agent.store import CaseNotFoundError, CaseStore


def _request(**overrides) -> PurchaseRequest:
    data = {
        "source_format": "txt",
        "request_id": "PR-26-4202",
        "requisition_approval": "APPROVED",
        "delivery_site": "Puebla / WH01",
        "items": [{"description": "Refined sugar", "quantity": 5000, "unit": "KG"}],
        "required_by": "2026-12-18",
    }
    return PurchaseRequest.model_validate({**data, **overrides})


def _rfq(**overrides) -> Rfq:
    data = {
        "rfq_id": "RFQ-PR-26-4202",
        "case_id": "PR-26-4202",
        "supplier_ids": ["SUP-003", "SUP-004"],
        "items": [{"description": "Refined sugar", "quantity": 5000, "unit": "KG"}],
        "required_by": "2026-12-18",
        "delivery_site": "Puebla / WH01",
        "incoterm": {"rule": "DAP", "named_place": "Puebla / WH01"},
        "currency": "MXN",
        "response_deadline": "2026-12-09",
        "message_body": "Dear supplier, please quote the items below.",
        "author": "agent",
    }
    return Rfq.model_validate({**data, **overrides})


def _case(**overrides) -> Case:
    data = {
        "case_id": "PR-26-4202",
        "created_at": datetime(2026, 12, 4, tzinfo=UTC),
        "purchase_request": _request(required_by=None),  # has missing_fields
        "decision": ActionDecision(action=NextAction.CLARIFY, reasons=["missing: required_by"]),
    }
    return Case.model_validate({**data, **overrides})


# --- Rfq content hash -------------------------------------------------------------------------


def test_content_hash_is_stable():
    assert _rfq().content_hash() == _rfq().content_hash()


@pytest.mark.parametrize(
    "change",
    [
        {"message_body": "Different text"},
        {"supplier_ids": ["SUP-003"]},
        {"items": [{"description": "Refined sugar", "quantity": 500, "unit": "KG"}]},
        {"response_deadline": "2026-12-10"},
    ],
)
def test_content_hash_changes_with_content(change):
    assert _rfq(**change).content_hash() != _rfq().content_hash()


def test_author_is_not_part_of_the_content():
    assert _rfq(author="Alexis").content_hash() == _rfq().content_hash()


# --- Case ----------------------------------------------------------------------------------------


def test_new_case_starts_after_intake_without_rfq():
    case = _case()
    assert case.state == CaseState.INTAKE_DONE
    assert case.current_rfq is None
    assert case.approval is None


def test_current_rfq_is_the_latest_version():
    case = _case(rfq_versions=[_rfq(), _rfq(message_body="Edited", author="Alexis")])
    assert case.current_rfq.author == "Alexis"
    assert case.rfq_versions[0].author == "agent"  # agent proposal is kept


# --- Store ---------------------------------------------------------------------------------------


def test_case_round_trip(tmp_path):
    store = CaseStore(tmp_path)
    approval = ApprovalRecord(
        decision=ApprovalDecision.APPROVED,
        decided_by="Alexis",
        decided_at=datetime(2026, 12, 4, 10, tzinfo=UTC),
        content_hash=_rfq().content_hash(),
    )
    case = _case(state=CaseState.RFQ_APPROVED, rfq_versions=[_rfq()], approval=approval)
    store.save(case)

    loaded = store.load("PR-26-4202")
    assert loaded == case
    assert loaded.purchase_request.missing_fields == ["required_by"]
    assert loaded.current_rfq.required_by == date(2026, 12, 18)


def test_loading_unknown_case_fails(tmp_path):
    with pytest.raises(CaseNotFoundError):
        CaseStore(tmp_path).load("NOPE")


@pytest.mark.parametrize("bad_id", ["../etc", "a/b", ""])
def test_unsafe_case_ids_are_rejected(bad_id):
    with pytest.raises(ValueError):
        _case(case_id=bad_id)


def test_audit_log_is_append_only_and_filterable(tmp_path):
    store = CaseStore(tmp_path)
    store.append_audit(AuditEvent(case_id="A", actor="system", event="case_created"))
    store.append_audit(AuditEvent(case_id="B", actor="system", event="case_created"))
    store.append_audit(
        AuditEvent(case_id="A", actor="Alexis", event="rfq_approved", details={"hash": "x"})
    )

    events = store.read_audit("A")
    assert [e.event for e in events] == ["case_created", "rfq_approved"]
    assert events[1].actor == "Alexis"
    assert len(store.read_audit()) == 3
