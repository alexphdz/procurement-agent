"""Supplier selection: a human-only action (CLI / sandbox), never an agent tool."""

from procurement_agent.models.comparison import ComparisonStatus
from procurement_agent.models.purchase_order import SupplierSelection
from procurement_agent.models.rfq import Case, CaseState, utc_now
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError, require_state, save_with_audit
from procurement_agent.workflow.approvals import named_person


def select_supplier(
    case: Case, supplier_id: str, selected_by: str, reason: str | None, store: CaseStore
) -> Case:
    """COMPARISON_READY → SUPPLIER_SELECTED. Any choice other than rank 1 needs a reason."""
    require_state(case, CaseState.COMPARISON_READY)
    selected_by = named_person(selected_by)
    comparison = case.comparison
    if comparison is None or comparison.status != ComparisonStatus.FINAL:
        raise RfqError("A supplier can only be chosen from a FINAL comparison")
    row = next((r for r in comparison.rows if r.supplier_id == supplier_id), None)
    if row is None:
        raise RfqError(f"Supplier {supplier_id} is not in the comparison")
    reason = (reason or "").strip() or None
    if row.rank != 1 and reason is None:
        why = "not comparable" if row.rank is None else f"rank {row.rank}"
        raise RfqError(f"{row.supplier_name} is {why}: a written reason is required")

    case.selection = SupplierSelection(
        supplier_id=supplier_id,
        quote_id=row.quote_id,
        rank=row.rank,
        selected_by=selected_by,
        selected_at=utc_now(),
        reason=reason,
    )
    case.state = CaseState.SUPPLIER_SELECTED
    save_with_audit(
        case,
        store,
        selected_by,
        "supplier_selected",
        supplier_id=supplier_id,
        rank=row.rank,
        reason=reason,
    )
    return case
