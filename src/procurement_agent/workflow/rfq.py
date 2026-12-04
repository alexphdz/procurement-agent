"""RFQ drafting orchestration. Until the agent exists (task 6), a human can act as the agent:
same tools, same validations, recorded under the human's name."""

from datetime import date

from procurement_agent.config import BuyerConfig
from procurement_agent.models import SupplierCategory
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import (
    draft_rfq,
    search_suppliers_for_case,
    start_rfq_drafting,
    submit_rfq_for_approval,
)
from procurement_agent.tools.suppliers import SupplierSearchResult


def manual_draft(
    case: Case,
    category: SupplierCategory,
    supplier_ids: list[str],
    message_body: str,
    actor: str,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
) -> SupplierSearchResult:
    """start (if needed) → search_suppliers → draft_rfq → submit_rfq_for_approval."""
    if case.state == CaseState.INTAKE_DONE:  # a failed manual draft can simply be retried
        start_rfq_drafting(case, store, config)
    result = search_suppliers_for_case(case, category, store, config, today, actor=actor)
    draft_rfq(case, supplier_ids, message_body, store, config, today, actor=actor)
    submit_rfq_for_approval(case, store, actor=actor)
    return result
