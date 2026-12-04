from pydantic import Field

from procurement_agent.models.enums import NextAction
from procurement_agent.models.request import StrictModel


class ActionDecision(StrictModel):
    """What to do next with a purchase request, and why (human-readable reasons)."""

    action: NextAction
    reasons: list[str] = Field(default_factory=list)
