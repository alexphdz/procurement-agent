"""Invite more suppliers to an RFQ already sent (Phase 14). A human action: the buyer's
"Approve and send" click approves a new RFQ version (same content, more suppliers, new deadline)
and the RFQ goes only to the new suppliers. Reception reopens; quotes received are kept."""

from datetime import UTC, date, datetime, timedelta

from procurement_agent.config import BuyerConfig
from procurement_agent.models import Supplier
from procurement_agent.models.comparison import ComparisonStatus
from procurement_agent.models.rfq import ApprovalDecision, ApprovalRecord, Case, CaseState, utc_now
from procurement_agent.rules.comparison import compare_quotes
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError, require_state, save_with_audit, send_rfq
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.approvals import named_person

INVITABLE = (
    CaseState.RFQ_SENT,
    CaseState.RECEIVING_QUOTES,
    CaseState.QUOTES_INSUFFICIENT,
    CaseState.COMPARISON_READY,
)


def rfq_categories(case: Case) -> list[str]:
    """What the RFQ buys: the categories the agent searched; else the ones every invited
    supplier shares; else any of theirs."""
    searched = [
        str(call.input.get("category"))
        for call in case.agent_trajectory
        if call.tool == "search_suppliers" and call.input.get("category")
    ]
    if searched:
        return list(dict.fromkeys(searched))
    invited = [s for s in load_suppliers() if s.id in case.current_rfq.supplier_ids]
    sets = [set(map(str, s.categories)) for s in invited]
    common = set.intersection(*sets) if sets else set()
    return sorted(common or set().union(*sets))


def candidate_suppliers(case: Case, config: BuyerConfig | None = None) -> list[Supplier]:
    """Active suppliers not yet invited in the RFQ's category (and serving the delivery
    country when it is known), fastest first."""
    rfq = case.current_rfq
    categories = set(rfq_categories(case))
    country = config.site_country(rfq.delivery_site) if config else None
    found = [
        s
        for s in load_suppliers()
        if s.active
        and s.id not in rfq.supplier_ids
        and categories & set(map(str, s.categories))
        and (country is None or country in s.serves_countries)
    ]
    return sorted(found, key=lambda s: (s.lead_time_days, s.id))


def invite_suppliers(
    case: Case,
    supplier_ids: list[str],
    approver: str,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    sender=None,
) -> Case:
    with store.lock(case.case_id):
        case = store.load(case.case_id)
        require_state(case, *INVITABLE)
        approver = named_person(approver)
        new_ids = _validated(case, supplier_ids)
        previous = case.model_copy(deep=True)

        rfq = case.current_rfq
        deadline = max(rfq.response_deadline, today + timedelta(days=config.rfq_response_days))
        version = rfq.model_copy(
            update={
                "supplier_ids": [*rfq.supplier_ids, *new_ids],
                "response_deadline": deadline,
            }
        )
        case.rfq_versions.append(version)
        case.approval = ApprovalRecord(
            decision=ApprovalDecision.APPROVED,
            decided_by=approver,
            decided_at=utc_now(),
            content_hash=version.content_hash(),
            comment=f"Invited {', '.join(new_ids)}",
        )
        case.state = CaseState.RFQ_APPROVED
        save_with_audit(
            case,
            store,
            approver,
            "suppliers_invited",
            suppliers=new_ids,
            hash=version.content_hash(),
            deadline=deadline.isoformat(),
        )
        try:
            send_rfq(case, store, config, sender, only=new_ids)
        except RfqError:
            store.save(previous)  # nothing went out: back to how it was
            raise

        case.state = CaseState.RECEIVING_QUOTES if case.quotes else CaseState.RFQ_SENT
        if case.comparison is not None:  # reception is open again: the ranking is provisional
            comparison = compare_quotes(case, config, datetime.now(UTC), ComparisonStatus.DRAFT)
            from procurement_agent.memory.history import attach_history

            attach_history(comparison, case, store)
            case.comparison = comparison
        save_with_audit(case, store, "system", "reception_reopened", suppliers=new_ids)
        return case


def _validated(case: Case, supplier_ids: list[str]) -> list[str]:
    ids = list(dict.fromkeys(i.strip() for i in supplier_ids if i.strip()))
    if not ids:
        raise RfqError("Choose at least one supplier to invite")
    known = {s.id: s for s in load_suppliers()}
    for supplier_id in ids:
        supplier = known.get(supplier_id)
        if supplier is None:
            raise RfqError(f"Unknown supplier {supplier_id}")
        if not supplier.active:
            raise RfqError(f"{supplier.name} is inactive")
        if supplier_id in case.current_rfq.supplier_ids:
            raise RfqError(f"{supplier.name} is already invited")
    return ids
