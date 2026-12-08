"""Phase 14: invite more suppliers to an RFQ already sent (the click is the approval)."""

from datetime import date

import pytest
from test_comparison_workflow import SUP_026, SUP_029, _receive, sent_case, store  # noqa: F401

from procurement_agent.config import load_buyer_config
from procurement_agent.models.rfq import CaseState
from procurement_agent.tools.rfq import RfqError
from procurement_agent.tools.suppliers import add_supplier, load_suppliers
from procurement_agent.workflow.invitations import candidate_suppliers, invite_suppliers

TODAY = date(2026, 12, 11)


def _invite(store, ids, case_id="PR-26-9001"):  # noqa: F811
    return invite_suppliers(store.load(case_id), ids, "Alexis", store, load_buyer_config(), TODAY)


def _sent_emails(store):  # noqa: F811
    """Outbox files (one per supplier) with their modification time."""
    return {p.name: p.stat().st_mtime_ns for p in store.outbox_dir.rglob("*.txt")}


def test_candidates_are_active_suppliers_of_the_category_not_yet_invited(store, sent_case):  # noqa: F811
    ids = [s.id for s in candidate_suppliers(store.load("PR-26-9001"))]
    assert ids and "SUP-026" not in ids and "SUP-029" not in ids
    assert all(s.active for s in load_suppliers() if s.id in ids)


def test_invite_while_receiving_sends_only_to_the_new_supplier(store, sent_case):  # noqa: F811
    _receive(store, SUP_026)
    before = _sent_emails(store)
    new_id = candidate_suppliers(store.load("PR-26-9001"))[0].id
    case = _invite(store, [new_id])
    rfq = case.current_rfq
    assert rfq.supplier_ids == ["SUP-026", "SUP-029", new_id]
    assert len(case.rfq_versions) == 2 and rfq.response_deadline == date(2026, 12, 16)
    assert case.approval.decided_by == "Alexis"
    assert case.approval.content_hash == rfq.content_hash()  # the click approved this version
    assert case.state == CaseState.RECEIVING_QUOTES
    after = _sent_emails(store)
    assert len(after) == len(before) + 1  # only the new supplier was emailed
    assert all(after[name] == mtime for name, mtime in before.items())  # nobody else again
    assert set(case.reply_tokens.values()) == {"SUP-026", "SUP-029", new_id}
    assert [q.supplier_id for q in case.quotes] == ["SUP-026"]  # quotes kept


def test_invite_after_the_comparison_reopens_reception_and_compares_again(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    assert store.load("PR-26-9001").state == CaseState.COMPARISON_READY
    new_id = candidate_suppliers(store.load("PR-26-9001"))[0].id
    case = _invite(store, [new_id])
    assert case.state == CaseState.RECEIVING_QUOTES
    assert case.comparison.status == "DRAFT"


def test_refusals(store, sent_case):  # noqa: F811
    with pytest.raises(RfqError, match="already invited"):
        _invite(store, ["SUP-026"])
    with pytest.raises(RfqError, match="inactive"):
        _invite(store, ["SUP-028"])
    with pytest.raises(RfqError, match="Unknown supplier"):
        _invite(store, ["SUP-999"])
    with pytest.raises(RfqError, match="at least one"):
        _invite(store, [])
    assert len(store.load("PR-26-9001").rfq_versions) == 1  # nothing changed


def test_no_invitations_once_a_supplier_is_chosen(store, sent_case):  # noqa: F811
    from procurement_agent.workflow.selection import select_supplier

    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    select_supplier(store.load("PR-26-9001"), "SUP-029", "Alexis", None, store)
    with pytest.raises(RfqError, match="SUPPLIER_SELECTED"):
        _invite(store, ["SUP-001"])


def test_a_blocked_email_rolls_back_the_invitation(store, sent_case, monkeypatch):  # noqa: F811
    import procurement_agent.workflow.invitations as invitations

    def blocked(case, *args, **kwargs):
        raise RfqError("Sending blocked, nothing was sent: not allowed")

    monkeypatch.setattr(invitations, "send_rfq", blocked)
    new_id = candidate_suppliers(store.load("PR-26-9001"))[0].id
    with pytest.raises(RfqError, match="blocked"):
        _invite(store, [new_id])
    case = store.load("PR-26-9001")
    assert case.state == CaseState.RFQ_SENT and len(case.rfq_versions) == 1


def test_a_supplier_typed_by_hand_is_saved_and_can_be_invited(store, sent_case):  # noqa: F811
    supplier = add_supplier(
        name="Guantes del Bajío",
        email="ventas@guantesbajio.example",
        country="MX",
        category="safety_ppe",
        city="León",
    )
    assert supplier.id.startswith("SUP-A") and supplier in load_suppliers()
    assert supplier.id in [s.id for s in candidate_suppliers(store.load("PR-26-9001"))]
    case = _invite(store, [supplier.id])
    assert supplier.id in case.current_rfq.supplier_ids


def test_a_typed_supplier_needs_a_valid_email_and_a_known_category():
    with pytest.raises(ValueError, match="email"):
        add_supplier(name="X", email="not-an-email", country="MX", category="safety_ppe")
    with pytest.raises(ValueError, match="category"):
        add_supplier(name="X", email="a@b.example", country="MX", category="rockets")


# --- API ---------------------------------------------------------------------------------------


def _client(store):  # noqa: F811
    from fastapi.testclient import TestClient

    from procurement_agent.server import create_app

    return TestClient(create_app(store=store, config=load_buyer_config(), llm_factory=lambda: None))


def test_api_lists_candidates_and_invites_a_typed_supplier(store, sent_case, monkeypatch):  # noqa: F811
    simulated = []
    monkeypatch.setattr(
        "procurement_agent.simulation.suppliers.simulate_replies",
        lambda case_id, *a, supplier_ids=None, **k: simulated.append(supplier_ids),
    )
    client = _client(store)
    listing = client.get("/api/cases/PR-26-9001/candidates").json()
    assert listing["allowed"] and listing["suppliers"] and "safety_ppe" in listing["categories"]
    assert client.get("/api/cases/PR-26-9001").json()["can_invite"]

    response = client.post(
        "/api/cases/PR-26-9001/invite",
        json={
            "supplier_ids": [listing["suppliers"][0]["id"]],
            "new_suppliers": [
                {
                    "name": "Guantes del Bajío",
                    "email": "ventas@gb.example",
                    "country": "mx",
                    "category": "safety_ppe",
                }
            ],
        },
    )
    assert response.status_code == 200
    invited = response.json()["supplier_ids"]
    assert len(invited) == 2 and invited[1].startswith("SUP-A")
    assert store.load("PR-26-9001").current_rfq.supplier_ids[-2:] == invited
    assert simulated == [invited]  # demo mode: only the new ones reply


def test_api_refusals_are_messages(store, sent_case):  # noqa: F811
    client = _client(store)
    assert client.post("/api/cases/PR-26-9001/invite", json={}).status_code == 409
    bad = client.post(
        "/api/cases/PR-26-9001/invite",
        json={
            "new_suppliers": [
                {"name": "X", "email": "nope", "country": "MX", "category": "safety_ppe"}
            ]
        },
    )
    assert bad.status_code == 409 and "email" in bad.json()["detail"]
