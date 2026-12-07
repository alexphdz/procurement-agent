import json

import pytest

from procurement_agent.models import NextAction
from procurement_agent.models.extraction import ExtractedItem, ExtractedRequest
from procurement_agent.models.rfq import CaseState
from procurement_agent.store import CaseStore
from procurement_agent.workflow.intake import CaseExistsError, delete_case, intake_file


class FakeLLM:
    def __init__(self, response):
        self.response = response

    def extract(self, system_prompt, user_text, output_model):
        return self.response


def _extracted(**overrides) -> ExtractedRequest:
    data = {
        "request_id": "PR-1",
        "requested_on": "",
        "department": "Warehouse",
        "requester": "",
        "delivery_site": "Monterrey / Plant 02",
        "cost_center": "",
        "requisition_approval": "APPROVED",
        "priority": "NORMAL",
        "business_reason": "",
        "contract_reference": "",
        "items": [
            ExtractedItem(
                description="Nitrile gloves",
                quantity="40",
                unit_text="box",
                specifications="size M",
            )
        ],
        "required_by": "2026-12-20",
        "spec_gaps": [],
        "spec_suggestions": [],
    }
    return ExtractedRequest.model_validate({**data, **overrides})


@pytest.fixture
def request_file(tmp_path):
    path = tmp_path / "request.txt"
    path.write_text("Need 40 boxes of nitrile gloves", encoding="utf-8")
    return path


def test_intake_creates_and_stores_case(tmp_path, request_file):
    store = CaseStore(tmp_path / "runtime")
    case = intake_file(request_file, FakeLLM(_extracted()), store)

    assert case.case_id == "PR-1"
    assert case.state == CaseState.INTAKE_DONE
    assert case.decision.action == NextAction.RFQ
    assert case.inbound.text == "Need 40 boxes of nitrile gloves"  # what arrived is kept
    assert store.load("PR-1") == case
    events = store.read_audit("PR-1")
    assert [e.event for e in events] == ["case_created"]
    assert events[0].details["action"] == "RFQ"


def test_case_id_is_generated_when_request_has_no_id(tmp_path, request_file):
    case = intake_file(request_file, FakeLLM(_extracted(request_id="")), CaseStore(tmp_path))
    assert case.case_id.startswith("CASE-")


def test_unsafe_request_id_is_sanitized(tmp_path, request_file):
    case = intake_file(
        request_file, FakeLLM(_extracted(request_id="PR 26/42")), CaseStore(tmp_path)
    )
    assert case.case_id == "PR-26-42"


def test_same_request_twice_is_refused(tmp_path, request_file):
    store = CaseStore(tmp_path)
    intake_file(request_file, FakeLLM(_extracted()), store)
    with pytest.raises(CaseExistsError):
        intake_file(request_file, FakeLLM(_extracted()), store)


def test_delete_case_removes_file_but_keeps_audit(tmp_path, request_file):
    store = CaseStore(tmp_path)
    intake_file(request_file, FakeLLM(_extracted()), store)
    delete_case("PR-1", store, actor="tester")
    assert not store.exists("PR-1")
    assert [e.event for e in store.read_audit("PR-1")] == ["case_created", "case_deleted"]


def test_replace_overwrites_the_existing_case(tmp_path, request_file):
    store = CaseStore(tmp_path)
    intake_file(request_file, FakeLLM(_extracted()), store)
    intake_file(request_file, FakeLLM(_extracted(department="Maintenance")), store, replace=True)
    assert store.load("PR-1").purchase_request.department == "Maintenance"
    assert [e.event for e in store.read_audit("PR-1")] == [
        "case_created",
        "case_deleted",
        "case_created",
    ]


def _write_old_format_case(store: CaseStore, case_id: str) -> None:
    """A case stored by an older version (unknown field) cannot be loaded anymore."""
    store.cases_dir.mkdir(parents=True, exist_ok=True)
    stale = json.dumps({"case_id": case_id, "old_field": 1})
    (store.cases_dir / f"{case_id}.json").write_text(stale)


def test_replace_works_even_if_the_stored_case_is_unreadable(tmp_path, request_file):
    store = CaseStore(tmp_path)
    _write_old_format_case(store, "PR-1")
    case = intake_file(request_file, FakeLLM(_extracted()), store, replace=True)
    assert store.load("PR-1") == case


def test_unreadable_case_gives_a_clear_error_and_can_be_deleted(tmp_path):
    from procurement_agent.store import CaseFormatError

    store = CaseStore(tmp_path)
    _write_old_format_case(store, "PR-OLD")
    with pytest.raises(CaseFormatError, match="older format"):
        store.load("PR-OLD")
    assert store.list_cases() == []  # skipped, not a crash
    delete_case("PR-OLD", store, actor="tester")
    assert not store.exists("PR-OLD")
