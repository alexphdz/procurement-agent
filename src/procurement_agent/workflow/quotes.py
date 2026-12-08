"""Quote webhook: supplier reply → match → extract → flag → store → close if due.
Fixed order, no agent loop: the LLM is only used to read the reply."""

from dataclasses import dataclass
from datetime import datetime

from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM
from procurement_agent.llm.usage import usage_scope
from procurement_agent.memory.history import attach_history, record_case_prices_safely
from procurement_agent.models.comparison import ComparisonStatus, Notification
from procurement_agent.models.quote import Quote, QuoteStatus, WebhookPayload
from procurement_agent.models.rfq import AuditEvent, Case, CaseState
from procurement_agent.reports.comparison_report import write_comparison_reports
from procurement_agent.rules.comparison import compare_quotes
from procurement_agent.rules.quote_flags import flag_quote
from procurement_agent.rules.reception import ReceptionOutcome, ReceptionStatus, quote_status
from procurement_agent.store import CaseStore
from procurement_agent.tools.quotes import QuoteRejected, extract_quote, match_quote
from procurement_agent.tools.rfq import save_with_audit

UNMATCHED = "unmatched"  # audit case_id for messages that belong to no case
CLOSING_STATE = {
    ReceptionOutcome.CLOSED: (CaseState.QUOTES_CLOSED, "reception_closed"),
    ReceptionOutcome.INSUFFICIENT: (CaseState.QUOTES_INSUFFICIENT, "reception_insufficient"),
}


@dataclass
class QuoteReceipt:
    case: Case | None = None
    quote: Quote | None = None
    reception: ReceptionStatus | None = None
    rejected_reason: str | None = None


def receive_quote_webhook(
    payload: WebhookPayload,
    llm: LLM,
    store: CaseStore,
    config: BuyerConfig,
    now: datetime | None = None,
) -> QuoteReceipt:
    try:
        case, supplier = match_quote(payload, store)
    except QuoteRejected as rejection:
        store.append_audit(
            AuditEvent(
                case_id=UNMATCHED,
                actor="system",
                event="quote_rejected",
                details={
                    "from": payload.from_email,
                    "subject": payload.subject,
                    "reason": str(rejection),
                },
            )
        )
        return QuoteReceipt(rejected_reason=str(rejection))

    with store.lock(case.case_id):
        # Reload inside the lock: another reply may have changed the case meanwhile.
        case = store.load(case.case_id)
        return _receive_locked(case, supplier, payload, llm, store, config, now)


def _receive_locked(case, supplier, payload, llm, store, config, now) -> QuoteReceipt:
    if case.state not in (CaseState.RFQ_SENT, CaseState.RECEIVING_QUOTES):
        reason = f"Case {case.case_id} is {case.state}: not receiving quotes"
        store.append_audit(
            AuditEvent(
                case_id=UNMATCHED,
                actor="system",
                event="quote_rejected",
                details={"from": payload.from_email, "reason": reason},
            )
        )
        return QuoteReceipt(rejected_reason=reason)
    rfq = case.current_rfq
    number = sum(q.supplier_id == supplier.id for q in case.quotes) + 1
    with usage_scope(purpose="quote_extraction", case_id=case.case_id):
        quote = extract_quote(payload, rfq, supplier.id, llm, number)
    quote.issues = flag_quote(quote, rfq)
    case.quotes.append(quote)
    case.state = CaseState.RECEIVING_QUOTES
    now = now or payload.received_at
    comparison = compare_quotes(case, config, now, ComparisonStatus.DRAFT)
    attach_history(comparison, case, store)  # each quote vs past purchases (Phase 20)
    case.comparison = comparison
    save_with_audit(
        case,
        store,
        "system",
        "quote_received",
        supplier_id=supplier.id,
        quote_id=quote.quote_id,
        status=quote.status,
        flags=[issue.flag for issue in quote.issues],
    )
    reception = _close_if_due(case, store, config, now)
    return QuoteReceipt(case=case, quote=quote, reception=reception)


def close_reception_if_due(
    case_id: str, store: CaseStore, config: BuyerConfig, now: datetime
) -> Case:
    """Deadline check (a scheduler will call this; the simulator does for now)."""
    with store.lock(case_id):
        case = store.load(case_id)
        if case.state in (CaseState.RFQ_SENT, CaseState.RECEIVING_QUOTES):
            _close_if_due(case, store, config, now)
        return case


def _close_if_due(
    case: Case, store: CaseStore, config: BuyerConfig, now: datetime
) -> ReceptionStatus:
    reception = quote_status(case, config, now)
    if reception.outcome in CLOSING_STATE:
        case.state, event = CLOSING_STATE[reception.outcome]
        save_with_audit(case, store, "system", event, **reception.model_dump(mode="json"))
        _finalize_comparison(case, store, config, now, reception)
    return reception


def _finalize_comparison(
    case: Case, store: CaseStore, config: BuyerConfig, now: datetime, reception: ReceptionStatus
) -> None:
    """Reception closed: FINAL comparison → report files → buyer notice → COMPARISON_READY.
    With no valid quote there is nothing to compare: the case stays QUOTES_INSUFFICIENT."""
    if not any(q.status == QuoteStatus.VALID for q in case.current_quotes()):
        case.comparison = None
        case.notifications.append(
            Notification(
                at=now,
                kind="reception_closed",
                message=f"{case.case_id}: quote reception closed with no valid quote "
                f"({reception.received} received). Nothing to compare: review the case.",
            )
        )
        store.save(case)
        return
    comparison = compare_quotes(case, config, now, ComparisonStatus.FINAL)
    attach_history(comparison, case, store)
    if reception.outcome == ReceptionOutcome.INSUFFICIENT:
        comparison.summary = (
            f"Only {reception.valid} valid quote(s), below the minimum of "
            f"{reception.min_quotes}. {comparison.summary}"
        )
    folder = store.root / "reports" / case.case_id
    files = write_comparison_reports(comparison, case, config, folder)
    comparison.report_files = [str(path) for path in files]
    case.comparison = comparison
    case.notifications.append(
        Notification(
            at=now, kind="comparison_ready", message=f"Comparison ready: {comparison.summary}"
        )
    )
    case.state = CaseState.COMPARISON_READY
    save_with_audit(
        case,
        store,
        "system",
        "comparison_ready",
        summary=comparison.summary,
        files=comparison.report_files,
    )
    record_case_prices_safely(case, store)  # the quotes now feed the purchase memory
