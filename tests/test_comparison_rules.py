"""Comparison rules (Phase 4): comparability, totals, scores, ranking and summary. No LLM."""

from datetime import UTC, datetime

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.comparison import ComparisonStatus
from procurement_agent.models.quote import Quote, QuoteFlag, QuoteIssue
from procurement_agent.models.rfq import Case, CaseState, Rfq
from procurement_agent.rules.comparison import compare_quotes

NOW = datetime(2026, 12, 10, tzinfo=UTC)

# 2 items, MXN, DAP Monterrey; deadline 2026-12-09 with 5 response days → sent 2026-12-04;
# required by 2026-12-20 → on time when lead time <= 16 days.
RFQ = Rfq.model_validate(
    {
        "rfq_id": "RFQ-PR-1",
        "case_id": "PR-1",
        "supplier_ids": ["SUP-026", "SUP-029", "SUP-001"],
        "items": [
            {"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"},
            {"description": "Safety glasses", "quantity": 10, "unit": "EA"},
        ],
        "required_by": "2026-12-20",
        "delivery_site": "Monterrey / Plant 02",
        "incoterm": {"rule": "DAP", "named_place": "Monterrey / Plant 02"},
        "currency": "MXN",
        "response_deadline": "2026-12-09",
        "message_body": "Hola",
        "author": "agent",
    }
)


def _quote(supplier_id="SUP-026", prices=(250.0, 120.0), lead=5, issues=(), **overrides) -> Quote:
    data = {
        "quote_id": f"Q-RFQ-PR-1-{supplier_id}-1",
        "rfq_id": "RFQ-PR-1",
        "supplier_id": supplier_id,
        "received_at": datetime(2026, 12, 6, 10, tzinfo=UTC),
        "payload": {
            "from_email": "sales@example.com",
            "to": "purchasing@example.com",
            "subject": "RE: RFQ-PR-1",
            "body": "Prices...",
            "received_at": datetime(2026, 12, 6, 10, tzinfo=UTC),
        },
        "status": "VALID",
        "items": [
            {"rfq_item": n, "price": p} for n, p in enumerate(prices, start=1) if p is not None
        ],
        "currency": "MXN",
        "incoterm": {"rule": "DAP", "named_place": "Monterrey / Plant 02"},
        "lead_time_days": lead,
        "valid_until": "2026-12-31",
        "payment_terms": "30 days",
        "issues": [QuoteIssue(flag=f, detail=f"{f} detail") for f in issues],
    }
    return Quote.model_validate({**data, **overrides})


def _case(*quotes, required_by="2026-12-20") -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "items": [{"description": "x", "quantity": 1, "unit": "EA"}],
            "required_by": "2026-12-20",
            "requisition_approval": "APPROVED",
        }
    )
    rfq = Rfq.model_validate({**RFQ.model_dump(), "required_by": required_by})
    return Case(
        case_id="PR-1",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
        state=CaseState.QUOTES_CLOSED,
        rfq_versions=[rfq],
        quotes=list(quotes),
    )


def _compare(*quotes, status=ComparisonStatus.FINAL, **case_kwargs):
    return compare_quotes(_case(*quotes, **case_kwargs), load_buyer_config(), NOW, status)


def _row(comparison, supplier_id):
    return next(r for r in comparison.rows if r.supplier_id == supplier_id)


# --- Comparability -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "flag",
    [
        QuoteFlag.CURRENCY_MISMATCH,
        QuoteFlag.INCOTERM_MISMATCH,
        QuoteFlag.UNIT_MISMATCH,
        QuoteFlag.INCOMPLETE,
        QuoteFlag.EXPIRED,
    ],
)
def test_excluding_flags_make_a_quote_not_comparable(flag):
    comparison = _compare(_quote("SUP-026"), _quote("SUP-029", issues=[flag]))
    row = _row(comparison, "SUP-029")
    assert not row.comparable and row.rank is None and row.score is None
    assert [r.flag for r in row.reasons] == [flag]
    assert [r.supplier_id for r in comparison.ranked] == ["SUP-026"]
    assert [r.supplier_id for r in comparison.not_comparable] == ["SUP-029"]


def test_late_stays_comparable_as_a_warning():
    row = _row(_compare(_quote("SUP-026", issues=[QuoteFlag.LATE])), "SUP-026")
    assert row.comparable and row.rank == 1
    assert row.reasons == []
    assert [w.flag for w in row.warnings] == [QuoteFlag.LATE]


def test_extraction_failed_is_not_comparable_with_a_reason():
    failed = _quote("SUP-029", status="EXTRACTION_FAILED", items=[], error="bad json")
    row = _row(_compare(_quote("SUP-026"), failed), "SUP-029")
    assert not row.comparable and row.rank is None
    assert row.reasons[0].flag == QuoteFlag.EXTRACTION_FAILED
    assert "Extraction failed" in row.reasons[0].detail and "bad json" in row.reasons[0].detail


def test_only_latest_quote_of_invited_suppliers_is_compared():
    old = _quote("SUP-026", prices=(999.0, 999.0))
    new = _quote("SUP-026", quote_id="Q-RFQ-PR-1-SUP-026-2")
    outsider = _quote("SUP-999")
    comparison = _compare(old, new, outsider)
    assert [r.quote_id for r in comparison.rows] == ["Q-RFQ-PR-1-SUP-026-2"]


# --- Totals --------------------------------------------------------------------------------------


def test_totals_use_rfq_quantities_plus_extra_costs():
    quote = _quote(
        "SUP-026",
        prices=(250.0, 120.0),
        cost_lines=[
            {"kind": "FREIGHT", "description": "Flete", "amount": 300},
            {"kind": "TOOLING", "description": "Setup", "amount": 50},
        ],
    )
    row = _row(_compare(quote), "SUP-026")
    assert row.item_unit_prices == [250.0, 120.0]
    assert row.items_subtotal == 40 * 250 + 10 * 120  # 11,200
    assert row.extra_costs == 350
    assert row.total == 11_550


def test_price_per_pack_uses_the_unit_price():
    quote = _quote(
        "SUP-026",
        items=[
            {"rfq_item": 1, "price": 250.0},
            {"rfq_item": 2, "price": 1200.0, "price_per_quantity": 10},
        ],
    )
    row = _row(_compare(quote), "SUP-026")
    assert row.item_unit_prices == [250.0, 120.0]
    assert row.items_subtotal == 11_200


def test_missing_item_price_leaves_subtotal_and_total_empty():
    row = _row(
        _compare(_quote("SUP-026", prices=(250.0, None), issues=[QuoteFlag.INCOMPLETE])), "SUP-026"
    )
    assert row.item_unit_prices == [250.0, None]
    assert row.items_subtotal is None and row.total is None


def test_row_shows_terms_as_quoted():
    row = _row(
        _compare(
            _quote(
                "SUP-026", currency=None, currency_raw="GBP", issues=[QuoteFlag.CURRENCY_MISMATCH]
            )
        ),
        "SUP-026",
    )
    assert row.currency == "GBP"
    assert row.incoterm == "DAP Monterrey / Plant 02"
    assert row.payment_terms == "30 days" and str(row.valid_until) == "2026-12-31"


# --- On time -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("lead", "on_time"), [(16, True), (17, False), (None, None)])
def test_on_time_from_sent_date_plus_lead_time(lead, on_time):
    assert _row(_compare(_quote("SUP-026", lead=lead)), "SUP-026").on_time is on_time


def test_on_time_is_none_without_required_date():
    assert _row(_compare(_quote("SUP-026"), required_by=None), "SUP-026").on_time is None


# --- Scores and ranking --------------------------------------------------------------------------


def test_score_math_and_ranking():
    cheap_slow = _quote("SUP-026", prices=(200.0, 100.0), lead=10)  # total 9,000
    pricey_fast = _quote("SUP-029", prices=(250.0, 100.0), lead=5)  # total 11,000
    comparison = _compare(cheap_slow, pricey_fast)

    a, b = _row(comparison, "SUP-026"), _row(comparison, "SUP-029")
    assert (a.price_score, a.lead_score) == (1.0, 0.5)
    assert a.score == round(0.7 * 1.0 + 0.3 * 0.5, 4)  # 0.85
    assert b.price_score == round(9_000 / 11_000, 4) and b.lead_score == 1.0
    assert b.score == round(0.7 * 9_000 / 11_000 + 0.3 * 1.0, 4)  # 0.8727
    assert [r.supplier_id for r in comparison.ranked] == ["SUP-029", "SUP-026"]
    assert (b.rank, a.rank) == (1, 2)


def test_tie_breaks_by_lower_total_then_supplier_id():
    # Same score by construction: identical quotes → tie on score and total → supplier ID.
    comparison = _compare(_quote("SUP-029"), _quote("SUP-026"))
    assert [r.supplier_id for r in comparison.ranked] == ["SUP-026", "SUP-029"]


def test_tie_on_score_prefers_lower_total():
    # A: total 9,000, lead 10 → 0.7·1 + 0.3·(5/10) = 0.85
    # B: total 11,454.55, lead 5 → 0.7·(9,000/11,454.55) + 0.3·1 = 0.85 (rounded to 4 decimals)
    a = _quote("SUP-029", prices=(200.0, 100.0), lead=10)
    b = _quote("SUP-026", prices=(250.0, 145.455), lead=5)
    comparison = _compare(a, b)
    assert _row(comparison, "SUP-029").score == _row(comparison, "SUP-026").score == 0.85
    assert [r.supplier_id for r in comparison.ranked] == ["SUP-029", "SUP-026"]


def test_missing_lead_time_scores_zero_on_lead():
    comparison = _compare(_quote("SUP-026", lead=None), _quote("SUP-029", lead=5))
    row = _row(comparison, "SUP-026")
    assert row.comparable and row.lead_score == 0
    assert row.score == round(0.7 * 1.0, 4)


def test_zero_lead_time_does_not_divide_by_zero():
    comparison = _compare(_quote("SUP-026", lead=0), _quote("SUP-029", lead=5))
    assert _row(comparison, "SUP-026").lead_score == 1.0
    assert _row(comparison, "SUP-029").lead_score == 0.0


def test_rows_ordered_ranked_first_then_not_comparable():
    comparison = _compare(
        _quote("SUP-029", issues=[QuoteFlag.EXPIRED]),
        _quote("SUP-001", prices=(300.0, 200.0)),
        _quote("SUP-026"),
    )
    assert [r.supplier_id for r in comparison.rows] == ["SUP-026", "SUP-001", "SUP-029"]


def test_comparison_metadata():
    comparison = _compare(_quote("SUP-026"), status=ComparisonStatus.DRAFT)
    assert comparison.status == ComparisonStatus.DRAFT
    assert (comparison.case_id, comparison.rfq_id, comparison.currency) == (
        "PR-1",
        "RFQ-PR-1",
        "MXN",
    )
    assert comparison.weights == {"price": 0.7, "lead_time": 0.3}
    assert comparison.created_at == NOW
    assert _row(comparison, "SUP-026").supplier_name == "Ferretería Industrial Central"


# --- Summary -------------------------------------------------------------------------------------


def test_summary_names_the_best_and_the_excluded():
    comparison = _compare(
        _quote("SUP-026"),
        _quote("SUP-001", prices=(300.0, 200.0)),
        _quote("SUP-029", currency="USD", issues=[QuoteFlag.CURRENCY_MISMATCH]),
    )
    summary = comparison.summary
    assert summary.startswith("3 quotes, 2 comparable.")
    assert "Best: Ferretería Industrial Central" in summary
    assert "11,200.00 MXN" in summary and "5 days" in summary and "on time" in summary
    assert "Not comparable: Protección Industrial Regiomontana (CURRENCY_MISMATCH)" in summary


def test_summary_when_nothing_is_comparable():
    comparison = _compare(_quote("SUP-026", issues=[QuoteFlag.EXPIRED]))
    assert comparison.ranked == []
    assert comparison.summary.startswith("No comparable quote among 1 received.")


def test_summary_with_no_quotes():
    comparison = _compare()
    assert comparison.rows == []
    assert comparison.summary == "No comparable quote among 0 received."
