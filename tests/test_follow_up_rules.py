import pytest

from procurement_agent.models.rfq import CaseState
from procurement_agent.rules.follow_ups import BEFORE_RFQ_SENT, find_referenced_cases

CASES = ["PR-26-4202", "PR-26-4229", "PR-26-420"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Correction to PR-26-4202: please increase sugar to 6,000 kg.", ["PR-26-4202"]),
        ("resending pr-26-4229 in case it got lost", ["PR-26-4229"]),
        ("New request for 40 boxes of gloves", []),
        ("About PR-26-42020 (not ours)", []),  # longer ID is a different request
        ("Re: PR-26-420 and PR-26-4202", ["PR-26-4202", "PR-26-420"]),
    ],
)
def test_find_referenced_cases(text, expected):
    assert find_referenced_cases(text, CASES) == expected


def test_corrections_apply_automatically_only_before_the_rfq_is_sent():
    assert CaseState.RFQ_PENDING_APPROVAL in BEFORE_RFQ_SENT
    assert CaseState.RFQ_SENT not in BEFORE_RFQ_SENT
    assert CaseState.COMPARISON_READY not in BEFORE_RFQ_SENT
