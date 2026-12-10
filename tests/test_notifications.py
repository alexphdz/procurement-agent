"""V1-05: the buyer is emailed when a case needs them (one email per event, never twice)."""

from datetime import UTC, datetime

import pytest
from test_comparison_workflow import sent_case  # noqa: F401

from procurement_agent import auth
from procurement_agent.accounts import FileAccounts, Member
from procurement_agent.models.rfq import AuditEvent
from procurement_agent.notify import notify_event, retry_failed
from procurement_agent.store import CaseStore

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


@pytest.fixture
def store(tmp_path, monkeypatch):
    """One company with two active members and one inactive; runtime folder = tmp_path."""
    monkeypatch.setenv("PROCURE_RUNTIME_DIR", str(tmp_path))
    accounts = FileAccounts(tmp_path)
    auth.create_organization(accounts, "default", "Demo Manufacturing Group", "pa-alexis",
                             "alexphyt@gmail.com", "Alexis")  # fmt: skip
    for email, active in (("luis@demo.example", True), ("old@demo.example", False)):
        accounts.save_member(
            Member(id="", organization_id="default", email=email, name="X", active=active)
        )
    return CaseStore(tmp_path)


@pytest.fixture
def case(store, sent_case):  # noqa: F811
    """A sent RFQ; the emails its own events produced are cleared, so each test starts empty."""
    import shutil

    shutil.rmtree(store.root / "notifications", ignore_errors=True)
    return sent_case


def _sent(store):
    folder = store.root / "notifications" / "outbox"
    return sorted(p.read_text() for p in folder.glob("*.txt")) if folder.exists() else []


def _event(name, case_id="PR-26-9001", **details):
    return AuditEvent(case_id=case_id, actor="agent", event=name, at=NOW, details=details)


def test_rfq_waiting_for_approval_emails_every_active_member_once(store, case):
    event = _event("rfq_awaiting_buyer_approval", hash="abc")
    notify_event(event, store)
    notify_event(event, store)  # the same event again: nothing more
    mails = _sent(store)
    assert len(mails) == 1
    mail = mails[0]
    assert "To: alexphyt@gmail.com, luis@demo.example" in mail
    assert "old@demo.example" not in mail
    assert "PR-26-9001" in mail and "RFQ ready for your approval" in mail
    assert "http://127.0.0.1:8000/app#/cases/PR-26-9001" in mail


def test_events_that_do_not_need_the_buyer_send_nothing(store, case):
    notify_event(_event("quote_received", supplier_id="SUP-026"), store)
    notify_event(_event("po_sent"), store)  # off by default
    assert _sent(store) == []


def test_reception_closed_without_valid_quotes_only(store, case):
    notify_event(_event("reception_insufficient", valid=1, received=1, min_quotes=2), store)
    assert _sent(store) == []  # the comparison-ready email says "only 1 valid"
    notify_event(_event("reception_insufficient", valid=0, received=0, min_quotes=2), store)
    assert "no valid quote" in _sent(store)[0]


def test_each_kind_has_its_message(store, case):
    notify_event(_event("comparison_ready", summary="2 quotes, 2 comparable. Best: X"), store)
    notify_event(_event("po_drafted", po_number="PO-1", total=10000.0, currency="MXN"), store)
    notify_event(_event("questions_drafted", needed=["Size"]), store)
    notify_event(_event("follow_up_needs_buyer", kind="CORRECTION", summary="Qty 50"), store)
    notify_event(_event("job_failed", job="Reading", error="timeout"), store)
    text = "\n".join(_sent(store))
    for words in ("Choose a supplier", "PO ready for your approval", "10,000.00 MXN",
                  "Questions to the requester", "Qty 50", "could not finish: timeout"):  # fmt: skip
        assert words in text


def test_company_settings_can_turn_events_off_or_on(store, case):
    import json

    accounts = FileAccounts(store.root)
    org = accounts.organization("default")
    settings = json.loads(open("config/buyer.json", encoding="utf-8").read())
    settings["notifications"] = {"events": {"rfq_awaiting_buyer_approval": False, "po_sent": True},
                                 "extra_to": ["boss@demo.example"]}  # fmt: skip
    accounts.save_organization(org.model_copy(update={"settings": settings}))
    notify_event(_event("rfq_awaiting_buyer_approval"), store)
    assert _sent(store) == []
    notify_event(_event("po_sent", supplier_id="SUP-026"), store)
    assert "boss@demo.example" in _sent(store)[0]


def test_failures_are_recorded_and_retried_at_most_three_times(store, case, monkeypatch):
    from procurement_agent import notify

    calls = []

    def broken(to, subject, text, store):
        calls.append(subject)
        raise RuntimeError("mailgun down")

    monkeypatch.setattr(notify, "send_email", broken)
    event = _event("rfq_awaiting_buyer_approval")
    notify_event(event, store)  # does not raise
    for _ in range(4):
        retry_failed(store)
    assert len(calls) == 3  # first try + 2 retries, then it gives up
    record = notify.records(store)[0]
    assert record["status"] == "failed" and "mailgun down" in record["error"]
    monkeypatch.undo()


def test_writing_the_audit_notifies_and_never_breaks_the_case(store, case, monkeypatch):
    store.append_audit(_event("rfq_awaiting_buyer_approval", hash="zzz"))
    assert len(_sent(store)) == 1  # the audit is the single hook
    from procurement_agent import notify

    monkeypatch.setattr(notify, "notify_event", lambda e, s: 1 / 0)
    store.append_audit(_event("rfq_awaiting_buyer_approval", hash="yyy"))  # no exception
    assert any(e.details.get("hash") == "yyy" for e in store.read_audit("PR-26-9001"))


def test_without_members_nothing_is_sent(tmp_path, monkeypatch):
    monkeypatch.setenv("PROCURE_RUNTIME_DIR", str(tmp_path))
    store = CaseStore(tmp_path)
    notify_event(_event("job_failed", case_id="system", error="x"), store)
    assert _sent(store) == []
