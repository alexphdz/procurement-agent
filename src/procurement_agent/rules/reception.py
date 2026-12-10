"""When does quote reception close? Deterministic, from decisions.md:
all invited suppliers replied, or the deadline passed (closed if ≥ min valid quotes)."""

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel

from procurement_agent.config import BuyerConfig
from procurement_agent.models.quote import QuoteStatus
from procurement_agent.models.rfq import Case


class ReceptionOutcome(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    INSUFFICIENT = "INSUFFICIENT"


class ReceptionStatus(BaseModel):
    invited: int
    received: int  # suppliers who replied (any outcome)
    valid: int  # suppliers whose latest quote was extracted
    min_quotes: int
    deadline: date
    deadline_passed: bool
    outcome: ReceptionOutcome


def quote_status(
    case: Case, config: BuyerConfig, now: datetime, closed: bool = False
) -> ReceptionStatus:
    """`closed=True`: reception is already closed (a quote added by the buyer afterwards), so
    the outcome only depends on the number of valid quotes."""
    rfq = case.current_rfq
    current = case.current_quotes()
    received = {q.supplier_id for q in current} & set(rfq.supplier_ids)
    valid = sum(q.status == QuoteStatus.VALID for q in current if q.supplier_id in rfq.supplier_ids)
    deadline_passed = now.date() > rfq.response_deadline
    everyone_replied = len(received) == len(rfq.supplier_ids)

    if closed or everyone_replied or deadline_passed:
        enough = valid >= config.min_quotes
        outcome = ReceptionOutcome.CLOSED if enough else ReceptionOutcome.INSUFFICIENT
    else:
        outcome = ReceptionOutcome.OPEN
    return ReceptionStatus(
        invited=len(rfq.supplier_ids),
        received=len(received),
        valid=valid,
        min_quotes=config.min_quotes,
        deadline=rfq.response_deadline,
        deadline_passed=deadline_passed,
        outcome=outcome,
    )
