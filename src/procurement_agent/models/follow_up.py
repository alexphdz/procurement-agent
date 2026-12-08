"""Follow-ups of a purchase request: corrections, duplicates, cancellations."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from procurement_agent.models.request import NonEmptyStr, StrictModel


class FollowUpKind(StrEnum):
    CORRECTION = "CORRECTION"
    DUPLICATE = "DUPLICATE"
    CANCELLATION = "CANCELLATION"
    OTHER = "OTHER"


ChangeField = Literal[
    "quantity", "unit", "specifications", "required_by", "delivery_site", "requisition_approval"
]


class ExtractedChange(BaseModel):
    """One change the requester asks for. `item` is the 1-based item number (0 = whole request)."""

    field: ChangeField
    item: int
    value: str  # as written; code parses and validates it


class ExtractedFollowUp(BaseModel):
    """What the LLM returns when reading a message about an existing request."""

    kind: FollowUpKind
    changes: list[ExtractedChange]
    summary: str  # one sentence in English
    # Open specification gaps (exact text) that the message answers; code removes them only if
    # the item specifications were changed in the same message.
    resolved_gaps: list[str] = Field(default_factory=list)


class FollowUpStatus(StrEnum):
    APPLIED = "APPLIED"  # the case was updated
    NEEDS_BUYER = "NEEDS_BUYER"  # too late to apply automatically (RFQ already sent) or unclear
    RECORDED = "RECORDED"  # nothing to change (duplicate, other)


class FollowUpRecord(StrictModel):
    at: datetime
    source: str = NonEmptyStr  # file or email it came from
    kind: FollowUpKind
    summary: str
    changes: list[dict[str, Any]] = Field(default_factory=list)  # field, item, old, new
    rejected_changes: list[str] = Field(default_factory=list)  # not applied, with the reason
    status: FollowUpStatus
    detail: str = ""


class ChangeTarget(StrEnum):
    RFQ = "RFQ"
    PO = "PO"


class ChangeRequest(StrictModel):
    """The buyer asked for changes on a draft instead of approving it (Phase 15)."""

    at: datetime
    by: str = NonEmptyStr
    target: ChangeTarget
    comment: str = NonEmptyStr
    previous_hash: str
    previous_message: str
    previous_supplier_ids: list[str] = Field(default_factory=list)
    note: str = ""  # what the agent says it did (or could not do)


class PoCoverRevision(BaseModel):
    """The LLM's new PO cover message after the buyer's comment."""

    body: str
    note: str  # one sentence in English: what changed, and what could not (and why)
