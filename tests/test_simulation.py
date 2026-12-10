"""Supplier simulator: facts chosen by code (reproducible), email written by the LLM (faked)."""

from datetime import UTC, date, datetime

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.quote_extraction import ExtractedQuote, ExtractedQuotedItem
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.simulation.suppliers import (
    Quirk,
    SimulatedEmail,
    choose_facts,
    load_facts,
    simulate_replies,
)
from procurement_agent.store import CaseStore
from procurement_agent.tools.registry import ToolContext, execute
from procurement_agent.tools.rfq import start_rfq_drafting
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.pipeline import approve_and_send

SUPPLIERS = {s.id: s for s in load_suppliers()}


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


@pytest.fixture
def sent_case(store) -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-26-9001",
            "requisition_approval": "APPROVED",
            "delivery_site": "Monterrey / Plant 02",
            "items": [
                {"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"},
                {"description": "Safety glasses", "quantity": 10, "unit": "EA"},
            ],
            "required_by": "2026-12-20",
        }
    )
    case = Case(
        case_id="PR-26-9001",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
    )
    config = load_buyer_config()
    start_rfq_drafting(case, store, config)
    ctx = ToolContext(store=store, config=config, today=date(2026, 12, 4))
    execute("search_suppliers", {"category": "safety_ppe"}, case, ctx)
    execute(
        "draft_rfq", {"supplier_ids": ["SUP-026", "SUP-029"], "message_body": "Hola"}, case, ctx
    )
    execute("submit_rfq_for_approval", {}, case, ctx)
    approve_and_send(case, "Alexis", store)
    return case


def _facts(case, supplier_id="SUP-026", **kwargs):
    return choose_facts(case.current_rfq, SUPPLIERS[supplier_id], load_buyer_config(), **kwargs)


# --- Facts (code) --------------------------------------------------------------------------------


def test_facts_are_reproducible(sent_case):
    assert _facts(sent_case, seed=7) == _facts(sent_case, seed=7)


def test_different_seeds_change_the_facts(sent_case):
    prices = {_facts(sent_case, seed=s).items[0].price for s in range(5)}
    assert len(prices) > 1


def test_normal_reply_matches_the_rfq_terms(sent_case):
    facts = _facts(sent_case, quirk=Quirk.NONE)
    rfq = sent_case.current_rfq
    assert facts.replies and facts.currency == rfq.currency
    assert (facts.incoterm_rule, facts.incoterm_place) == ("DAP", rfq.incoterm.named_place)
    assert [i.rfq_item for i in facts.items if i.quoted] == [1, 2]
    assert facts.received_at.date() <= rfq.response_deadline


def test_quirks_change_the_right_fact(sent_case):
    assert _facts(sent_case, quirk=Quirk.OTHER_CURRENCY).currency != "MXN"
    assert _facts(sent_case, quirk=Quirk.OTHER_INCOTERM).incoterm_rule == "EXW"
    assert [i.quoted for i in _facts(sent_case, quirk=Quirk.MISSING_ITEM).items] == [True, False]
    assert _facts(sent_case, quirk=Quirk.PRICE_PER_PACK).items[1].price_per_quantity == 10
    late = _facts(sent_case, quirk=Quirk.LATE).received_at.date()
    assert late > sent_case.current_rfq.response_deadline
    assert not _facts(sent_case, quirk=Quirk.NO_REPLY).replies


def test_price_per_pack_keeps_the_same_unit_price(sent_case):
    normal = _facts(sent_case, quirk=Quirk.NONE, seed=3).items[1]
    pack = _facts(sent_case, quirk=Quirk.PRICE_PER_PACK, seed=3).items[1]
    assert pack.price / pack.price_per_quantity == pytest.approx(normal.price)


def test_expected_flags_follow_the_quirk(sent_case):
    assert _facts(sent_case, quirk=Quirk.NONE).expected_flags == []
    assert _facts(sent_case, quirk=Quirk.OTHER_CURRENCY).expected_flags == ["CURRENCY_MISMATCH"]
    assert _facts(sent_case, quirk=Quirk.LATE).expected_flags == ["LATE"]


# --- Simulating replies --------------------------------------------------------------------------


class FakeLLM:
    """Writes a dummy email; 'extracts' a correct quote for whatever it is given."""

    def __init__(self):
        self.calls = []

    def extract(self, system_prompt, user_text, output_model):
        self.calls.append(output_model.__name__)
        if output_model is SimulatedEmail:
            return SimulatedEmail(
                subject="RE: Request for Quotation RFQ-PR-26-9001", body="Prices attached."
            )
        return ExtractedQuote(
            declined=False,
            items=[
                ExtractedQuotedItem(
                    rfq_item=n, quantity="", unit_text="", price="100", price_per_quantity=""
                )
                for n in (1, 2)
            ],
            currency="MXN",
            incoterm_rule="DAP",
            incoterm_place="Monterrey / Plant 02",
            lead_time_days="5",
            valid_until="",
            valid_days="",
            payment_terms="",
            cost_lines=[],
            notes="",
        )


def test_simulate_replies_delivers_through_the_webhook_and_closes(store, sent_case):
    llm = FakeLLM()
    replies = simulate_replies(
        "PR-26-9001",
        llm,
        store,
        load_buyer_config(),
        quirks={"SUP-026": Quirk.NONE, "SUP-029": Quirk.NONE},
    )
    case = store.load("PR-26-9001")
    assert len(replies) == 2 and all(r.receipt for r in replies)
    assert len(case.quotes) == 2
    assert case.state == CaseState.COMPARISON_READY
    assert llm.calls.count("SimulatedEmail") == 2


def test_no_reply_and_deadline_make_reception_insufficient(store, sent_case):
    simulate_replies(
        "PR-26-9001",
        FakeLLM(),
        store,
        load_buyer_config(),
        quirks={"SUP-026": Quirk.NONE, "SUP-029": Quirk.NO_REPLY},
    )
    case = store.load("PR-26-9001")
    assert case.state == CaseState.COMPARISON_READY  # one valid quote is still compared
    assert "minimum" in case.comparison.summary


def test_facts_are_saved_outside_the_case_for_the_sandbox_and_eval(store, sent_case):
    simulate_replies("PR-26-9001", FakeLLM(), store, load_buyer_config())
    facts = load_facts("PR-26-9001", store)
    assert {f.supplier_id for f in facts} == {"SUP-026", "SUP-029"}


def test_simulation_requires_a_sent_rfq(store, sent_case):
    sent_case.state = CaseState.RFQ_PENDING_APPROVAL
    store.save(sent_case)
    with pytest.raises(ValueError, match="sent"):
        simulate_replies("PR-26-9001", FakeLLM(), store, load_buyer_config())
