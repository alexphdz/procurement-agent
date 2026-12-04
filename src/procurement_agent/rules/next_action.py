from procurement_agent.models import ActionDecision, ApprovalStatus, NextAction, PurchaseRequest


def decide_next_action(request: PurchaseRequest) -> ActionDecision:
    """Decide what happens to a purchase request. Order matters; first match wins.

    1. Cancelled                    → DO_NOT_SOURCE
    2. Missing data or spec gaps    → CLARIFY
    3. Not explicitly approved      → HOLD_FOR_APPROVAL (UNKNOWN counts as not approved)
    4. Has a contract reference     → CONTRACT_RELEASE
    5. Otherwise                    → RFQ
    """
    status = request.requisition_approval
    if status == ApprovalStatus.CANCELLED:
        return ActionDecision(action=NextAction.DO_NOT_SOURCE, reasons=["request is cancelled"])

    gaps = [f"missing: {field}" for field in request.missing_fields]
    gaps += [f"spec gap: {gap}" for gap in request.spec_gaps]
    if gaps:
        if status != ApprovalStatus.APPROVED:
            gaps.append(f"requisition approval is {status}")
        return ActionDecision(action=NextAction.CLARIFY, reasons=gaps)

    if status != ApprovalStatus.APPROVED:
        return ActionDecision(
            action=NextAction.HOLD_FOR_APPROVAL, reasons=[f"requisition approval is {status}"]
        )

    if request.contract_reference:
        return ActionDecision(
            action=NextAction.CONTRACT_RELEASE,
            reasons=[f"contract: {request.contract_reference}"],
        )

    return ActionDecision(action=NextAction.RFQ)
