"""Deadline scheduler (Phase 12): closes quote reception of every case whose RFQ response
deadline has passed, even if no more replies arrive. Runs periodically in `procure serve` and on
demand with `procure check-deadlines`. Idempotent."""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from procurement_agent.config import BuyerConfig
from procurement_agent.models.rfq import CaseState
from procurement_agent.store import CaseStore
from procurement_agent.workflow.quotes import close_reception_if_due

logger = logging.getLogger(__name__)
OPEN_STATES = (CaseState.RFQ_SENT, CaseState.RECEIVING_QUOTES)


@dataclass
class DeadlineCheck:
    checked: int = 0
    closed: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)


def check_deadlines(store: CaseStore, config: BuyerConfig, now: datetime) -> DeadlineCheck:
    result = DeadlineCheck()
    for case in store.list_cases():
        if case.state not in OPEN_STATES:
            continue
        result.checked += 1
        try:
            after = close_reception_if_due(case.case_id, store, config, now)
        except Exception as error:  # one broken case must not stop the others
            logger.exception("Deadline check failed for %s", case.case_id)
            result.errors[case.case_id] = str(error)
            continue
        if after.state not in OPEN_STATES:
            result.closed.append(case.case_id)
    return result
