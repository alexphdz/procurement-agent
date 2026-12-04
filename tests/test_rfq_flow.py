"""RFQ lifecycle: drafting, approval gate and sending. Approval-first is enforced here."""

from datetime import UTC, date, datetime

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest, SupplierCategory
from procurement_agent.models.rfq import ApprovalDecision, Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import (
    RfqError,
    draft_rfq,
    search_suppliers_for_case,
    send_rfq,
    start_rfq_drafting,
    submit_rfq_for_approval,
)
from procurement_agent.workflow.approvals import approve_rfq, edit_rfq, reject_rfq

TODAY = date(2026, 12, 4)
PPE = SupplierCategory.SAFETY_PPE
PPE_MX = ["SUP-026", "SUP-029"]  # active safety_ppe suppliers serving MX in data/suppliers.json


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


@pytest.fixture
def config():
    return load_buyer_config()


def _case(action=NextAction.RFQ, site="Monterrey / Plant 02") -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-26-9001",
            "approval_status": "APPROVED",
            "delivery_site": site,
            "items": [{"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"}],
            "required_by": "2026-12-20",
        }
    )
    return Case(
        case_id="PR-26-9001",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=action),
    )


def _drafting(store, config) -> Case:
    case = start_rfq_drafting(_case(), store, config)
    search_suppliers_for_case(case, PPE, store, config, today=TODAY)
    return case


def _pending(store, config) -> Case:
    case = _drafting(store, config)
    draft_rfq(case, PPE_MX, "Please quote.", store, config, today=TODAY)
    submit_rfq_for_approval(case, store)
    return case


def _approved(store, config) -> Case:
    case = _pending(store, config)
    approve_rfq(case, "Alexis", store)
    return case


# --- Starting -----------------------------------------------------------------------------------


@pytest.mark.parametrize("action", [a for a in NextAction if a != NextAction.RFQ])
def test_only_rfq_requests_can_start_drafting(store, config, action):
    with pytest.raises(RfqError):
        start_rfq_drafting(_case(action=action), store, config)


def test_unknown_delivery_site_cannot_start_drafting(store, config):
    with pytest.raises(RfqError, match="delivery site"):
        start_rfq_drafting(_case(site="Atlantis / Plant 9"), store, config)


def test_start_drafting_moves_state_and_is_audited(store, config):
    case = start_rfq_drafting(_case(), store, config)
    assert case.state == CaseState.RFQ_DRAFTING
    assert store.load(case.case_id).state == CaseState.RFQ_DRAFTING
    assert store.read_audit(case.case_id)[-1].event == "rfq_drafting_started"


# --- Search and draft (agent tools) -------------------------------------------------------------


def test_search_records_what_the_agent_saw(store, config):
    case = _drafting(store, config)
    assert sorted(case.searched_supplier_ids) == PPE_MX


def test_search_outside_drafting_is_refused(store, config):
    with pytest.raises(RfqError):
        search_suppliers_for_case(_case(), PPE, store, config, today=TODAY)


@pytest.mark.parametrize(
    "supplier_ids",
    [
        ["SUP-026", "SUP-001"],  # SUP-001 exists but was not returned by the search
        ["SUP-026", "SUP-999"],  # unknown
        ["SUP-026", "SUP-026"],  # duplicate
        ["SUP-026"],  # below the minimum of 2
    ],
)
def test_draft_rejects_invalid_supplier_selection(store, config, supplier_ids):
    case = _drafting(store, config)
    with pytest.raises(RfqError):
        draft_rfq(case, supplier_ids, "Please quote.", store, config, today=TODAY)
    assert case.rfq_versions == []


def test_draft_rejects_more_than_the_maximum(store, config):
    case = _drafting(store, config)
    case.searched_supplier_ids = ["A", "B", "C", "D", "E"]
    with pytest.raises(RfqError, match="between"):
        draft_rfq(case, ["A", "B", "C", "D", "E"], "Please quote.", store, config, today=TODAY)


def test_rfq_content_comes_from_request_and_config_not_from_the_llm(store, config):
    case = _drafting(store, config)
    rfq = draft_rfq(case, PPE_MX, "Please quote.", store, config, today=TODAY)

    assert rfq.items == case.purchase_request.items
    assert rfq.required_by == date(2026, 12, 20)
    assert rfq.delivery_site == "Monterrey / Plant 02"
    assert rfq.currency == "MXN"
    assert (rfq.incoterm.rule, rfq.incoterm.named_place) == ("DAP", "Monterrey / Plant 02")
    assert rfq.response_deadline == date(2026, 12, 9)  # today + 5 response days
    assert rfq.author == "agent"


def test_redrafting_replaces_the_agent_draft(store, config):
    case = _drafting(store, config)
    draft_rfq(case, PPE_MX, "First draft.", store, config, today=TODAY)
    draft_rfq(case, PPE_MX, "Second draft.", store, config, today=TODAY)
    assert [v.message_body for v in case.rfq_versions] == ["Second draft."]


def test_submit_requires_a_draft(store, config):
    case = _drafting(store, config)
    with pytest.raises(RfqError):
        submit_rfq_for_approval(case, store)


def test_submit_moves_to_pending_approval(store, config):
    assert _pending(store, config).state == CaseState.RFQ_PENDING_APPROVAL


# --- Human actions ------------------------------------------------------------------------------


def test_human_edit_adds_a_version_and_keeps_the_agent_proposal(store, config):
    case = _pending(store, config)
    edit_rfq(case, "Alexis", store, message_body="Edited by the buyer.")
    assert [v.author for v in case.rfq_versions] == ["agent", "Alexis"]
    assert case.current_rfq.message_body == "Edited by the buyer."
    assert case.rfq_versions[0].message_body == "Please quote."
    assert store.read_audit(case.case_id)[-1].event == "rfq_edited"


def test_human_edit_rejects_inactive_supplier(store, config):
    case = _pending(store, config)
    with pytest.raises(RfqError):
        edit_rfq(case, "Alexis", store, supplier_ids=["SUP-026", "SUP-028"])  # SUP-028 inactive


def test_edit_is_only_possible_while_pending(store, config):
    case = _approved(store, config)
    with pytest.raises(RfqError):
        edit_rfq(case, "Alexis", store, message_body="Too late.")


def test_approve_records_who_when_and_content_hash(store, config):
    case = _approved(store, config)
    assert case.state == CaseState.RFQ_APPROVED
    assert case.approval.decision == ApprovalDecision.APPROVED
    assert case.approval.decided_by == "Alexis"
    assert case.approval.content_hash == case.current_rfq.content_hash()
    assert store.read_audit(case.case_id)[-1].event == "rfq_approved"


def test_cannot_approve_twice(store, config):
    case = _approved(store, config)
    with pytest.raises(RfqError):
        approve_rfq(case, "Alexis", store)


def test_reject_closes_the_case(store, config):
    case = _pending(store, config)
    reject_rfq(case, "Alexis", store, comment="Wrong suppliers")
    assert case.state == CaseState.RFQ_REJECTED
    assert case.approval.decision == ApprovalDecision.REJECTED
    assert case.approval.comment == "Wrong suppliers"


@pytest.mark.parametrize("approver", ["", "   "])
def test_approval_needs_a_named_human(store, config, approver):
    case = _pending(store, config)
    with pytest.raises(RfqError):
        approve_rfq(case, approver, store)


# --- Sending: approval first ------------------------------------------------------------------


def test_send_refused_before_approval(store, config):
    case = _pending(store, config)
    with pytest.raises(RfqError):
        send_rfq(case, store)
    assert not store.outbox_dir.exists()


def test_send_refused_after_rejection(store, config):
    case = _pending(store, config)
    reject_rfq(case, "Alexis", store, comment="No")
    with pytest.raises(RfqError):
        send_rfq(case, store)
    assert not store.outbox_dir.exists()


def test_send_refused_when_content_changed_after_approval(store, config):
    case = _approved(store, config)
    # Simulates tampering (e.g. the stored JSON edited by hand after approval).
    tampered = case.current_rfq.model_copy(update={"message_body": "Changed after approval"})
    case.rfq_versions[-1] = tampered
    with pytest.raises(RfqError, match="changed after approval"):
        send_rfq(case, store)
    assert not store.outbox_dir.exists()


def test_send_writes_one_message_per_supplier_and_closes(store, config):
    case = _approved(store, config)
    paths = send_rfq(case, store)

    assert case.state == CaseState.RFQ_SENT
    assert len(paths) == 2
    message = paths[0].read_text(encoding="utf-8")
    assert "Please quote." in message
    assert "40 BOX" in message and "Nitrile gloves" in message
    assert "DAP Monterrey / Plant 02" in message
    assert store.read_audit(case.case_id)[-1].event == "rfq_sent"


def test_cannot_send_twice(store, config):
    case = _approved(store, config)
    send_rfq(case, store)
    with pytest.raises(RfqError):
        send_rfq(case, store)


def test_manual_drafting_records_the_real_actor(store, config):
    case = start_rfq_drafting(_case(), store, config)
    search_suppliers_for_case(case, PPE, store, config, today=TODAY, actor="Alexis (manual)")
    draft_rfq(case, PPE_MX, "Hi", store, config, today=TODAY, actor="Alexis (manual)")
    submit_rfq_for_approval(case, store, actor="Alexis (manual)")
    actors = [e.actor for e in store.read_audit(case.case_id)[1:]]
    assert actors == ["Alexis (manual)"] * 3
    assert case.current_rfq.author == "Alexis (manual)"
