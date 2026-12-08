"""Deterministic parts of follow-ups: does a message refer to an existing case, and which case
states still accept automatic changes."""

import re

from procurement_agent.models.rfq import CaseState

# Before the RFQ leaves the company, a correction can still be applied automatically.
BEFORE_RFQ_SENT = {
    CaseState.INTAKE_DONE,
    CaseState.RFQ_DRAFTING,
    CaseState.RFQ_PENDING_APPROVAL,
    CaseState.RFQ_APPROVED,
}


def find_referenced_cases(text: str, case_ids: list[str]) -> list[str]:
    """Existing case IDs written in the text (as whole tokens, case-insensitive)."""
    found = []
    for case_id in sorted(case_ids, key=len, reverse=True):
        pattern = rf"(?<![A-Za-z0-9-]){re.escape(case_id)}(?![A-Za-z0-9])"
        if re.search(pattern, text or "", re.IGNORECASE):
            found.append(case_id)
    return found
