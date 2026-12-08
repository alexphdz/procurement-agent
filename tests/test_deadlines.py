"""Phase 12: quote reception closes by itself when the response deadline passes."""

from datetime import UTC, datetime

from test_comparison_workflow import SUP_026, SUP_029, _receive, sent_case, store  # noqa: F401

from procurement_agent.config import load_buyer_config
from procurement_agent.models.rfq import CaseState
from procurement_agent.workflow.deadlines import check_deadlines

BEFORE = datetime(2026, 12, 9, 12, tzinfo=UTC)  # deadline day (2026-12-09): still open
AFTER = datetime(2026, 12, 10, 9, tzinfo=UTC)


def _check(store, now):  # noqa: F811
    return check_deadlines(store, load_buyer_config(), now)


def test_nothing_changes_before_the_deadline(store, sent_case):  # noqa: F811
    _receive(store, SUP_026)
    assert _check(store, BEFORE).closed == []
    assert store.load("PR-26-9001").state == CaseState.RECEIVING_QUOTES


def test_after_the_deadline_the_quotes_received_are_compared(store, sent_case):  # noqa: F811
    _receive(store, SUP_026)
    result = _check(store, AFTER)
    case = store.load("PR-26-9001")
    assert result.closed == ["PR-26-9001"]
    assert case.state == CaseState.COMPARISON_READY
    assert "Only 1 valid quote" in case.comparison.summary  # below min_quotes: said explicitly
    assert case.notifications[-1].kind == "comparison_ready"


def test_no_replies_at_all_closes_insufficient_with_a_notice(store, sent_case):  # noqa: F811
    _check(store, AFTER)
    case = store.load("PR-26-9001")
    assert case.state == CaseState.QUOTES_INSUFFICIENT
    assert case.notifications[-1].kind == "reception_closed"
    assert "no valid quote" in case.notifications[-1].message.lower()


def test_running_twice_changes_nothing_more(store, sent_case):  # noqa: F811
    _check(store, AFTER)
    notices = len(store.load("PR-26-9001").notifications)
    assert _check(store, AFTER).closed == []
    assert len(store.load("PR-26-9001").notifications) == notices


def test_cases_not_receiving_quotes_are_not_touched(store, sent_case):  # noqa: F811
    _receive(store, SUP_026)
    _receive(store, SUP_029)  # everyone replied: already COMPARISON_READY
    result = _check(store, AFTER)
    assert result.checked == 0 and result.closed == []


def test_a_broken_case_does_not_stop_the_others(store, sent_case, monkeypatch):  # noqa: F811
    import procurement_agent.workflow.deadlines as deadlines

    def boom(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(deadlines, "close_reception_if_due", boom)
    result = _check(store, AFTER)
    assert result.errors == {"PR-26-9001": "disk full"}


def test_interval_is_configurable():
    assert load_buyer_config().deadline_check_minutes == 15


def test_server_checks_deadlines_while_running(store, sent_case):  # noqa: F811
    """The periodic loop runs at startup: an overdue case is closed without any email."""
    import time

    from fastapi.testclient import TestClient

    from procurement_agent.server import create_app

    app = create_app(
        store=store,
        config=load_buyer_config(),
        check_deadlines_periodically=True,
        clock=lambda: AFTER,
    )
    with TestClient(app):
        for _ in range(50):
            if store.load("PR-26-9001").state == CaseState.QUOTES_INSUFFICIENT:
                break
            time.sleep(0.05)
    assert store.load("PR-26-9001").state == CaseState.QUOTES_INSUFFICIENT
