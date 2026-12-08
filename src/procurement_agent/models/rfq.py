"""RFQ lifecycle: the case (one purchase request's journey), RFQ versions, approvals, audit."""

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from procurement_agent.models.comparison import Comparison, Notification
from procurement_agent.models.decision import ActionDecision
from procurement_agent.models.enums import Currency
from procurement_agent.models.follow_up import ChangeRequest, FollowUpRecord
from procurement_agent.models.inbound import InboundDocument
from procurement_agent.models.purchase_order import PurchaseOrder, SupplierSelection, content_hash
from procurement_agent.models.questions import RequesterQuestions
from procurement_agent.models.quote import Quote
from procurement_agent.models.request import (
    Incoterm,
    LineItem,
    NonEmptyStr,
    PurchaseRequest,
    StrictModel,
)

# Case IDs become file names: letters, digits, dash, underscore, dot (no path separators).
SafeId = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def utc_now() -> datetime:
    return datetime.now(UTC)


class CaseState(StrEnum):
    INTAKE_DONE = "INTAKE_DONE"
    RFQ_DRAFTING = "RFQ_DRAFTING"
    RFQ_PENDING_APPROVAL = "RFQ_PENDING_APPROVAL"
    RFQ_APPROVED = "RFQ_APPROVED"
    RFQ_REJECTED = "RFQ_REJECTED"
    RFQ_SENT = "RFQ_SENT"
    RECEIVING_QUOTES = "RECEIVING_QUOTES"
    QUOTES_CLOSED = "QUOTES_CLOSED"
    QUOTES_INSUFFICIENT = "QUOTES_INSUFFICIENT"
    COMPARISON_READY = "COMPARISON_READY"
    SUPPLIER_SELECTED = "SUPPLIER_SELECTED"
    PO_PENDING_APPROVAL = "PO_PENDING_APPROVAL"
    PO_APPROVED = "PO_APPROVED"
    PO_REJECTED = "PO_REJECTED"
    PO_SENT = "PO_SENT"


class Rfq(StrictModel):
    """One RFQ version. Everything except supplier_ids and message_body comes from code."""

    rfq_id: str = NonEmptyStr
    case_id: str = NonEmptyStr
    supplier_ids: list[str] = Field(min_length=1)
    items: list[LineItem] = Field(min_length=1)
    required_by: date | None
    delivery_site: str = NonEmptyStr
    incoterm: Incoterm
    currency: Currency
    response_deadline: date
    message_body: str = NonEmptyStr
    author: str = NonEmptyStr  # "agent" or the human editor's name; not part of the content

    def content_hash(self) -> str:
        """SHA-256 of what would be sent. Approval is bound to this exact content."""
        return content_hash(self, exclude={"author"})


class ApprovalDecision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ApprovalRecord(StrictModel):
    decision: ApprovalDecision
    decided_by: str = NonEmptyStr
    decided_at: datetime
    content_hash: str = NonEmptyStr
    comment: str | None = None


class ToolCall(StrictModel):
    """One tool call made by the agent: what it asked for and what code answered."""

    at: datetime = Field(default_factory=utc_now)
    tool: str
    input: dict[str, Any]
    output: Any
    is_error: bool = False


class Case(StrictModel):
    """One purchase request's journey through the flow. Stored as runtime/cases/<case_id>.json."""

    case_id: str = SafeId
    created_at: datetime
    # What arrived, as parsed (headers, text sent to the LLM). Kept for audit and the sandbox.
    inbound: InboundDocument | None = None
    purchase_request: PurchaseRequest
    decision: ActionDecision
    state: CaseState = CaseState.INTAKE_DONE
    # rfq_versions[0] is the agent's proposal; later entries are human edits.
    rfq_versions: list[Rfq] = Field(default_factory=list)
    approval: ApprovalRecord | None = None
    # Supplier IDs returned by search_suppliers during drafting: the only ones the agent may invite.
    searched_supplier_ids: list[str] = Field(default_factory=list)
    # The agent's tool calls while drafting, in order, and its final message.
    agent_trajectory: list[ToolCall] = Field(default_factory=list)
    agent_note: str | None = None
    # Reply-address tokens given to each invited supplier when the RFQ was sent: token → supplier.
    reply_tokens: dict[str, str] = Field(default_factory=dict)
    # Every supplier reply received, in arrival order (history kept).
    quotes: list[Quote] = Field(default_factory=list)
    comparison: Comparison | None = None
    notifications: list[Notification] = Field(default_factory=list)
    # Phase 5: the buyer's choice, the PO versions (system first, human edits after), approval.
    selection: SupplierSelection | None = None
    po_versions: list[PurchaseOrder] = Field(default_factory=list)
    po_approval: ApprovalRecord | None = None
    # Phase 11: corrections/duplicates/cancellations received, and previous request versions.
    follow_ups: list[FollowUpRecord] = Field(default_factory=list)
    request_history: list[PurchaseRequest] = Field(default_factory=list)
    # Phase 15: the buyer's requests for changes on RFQ/PO drafts.
    change_requests: list[ChangeRequest] = Field(default_factory=list)
    # Phase 16: questions sent to the requester when the request is incomplete.
    questions: list[RequesterQuestions] = Field(default_factory=list)

    @property
    def current_rfq(self) -> Rfq | None:
        return self.rfq_versions[-1] if self.rfq_versions else None

    @property
    def current_questions(self) -> RequesterQuestions | None:
        return self.questions[-1] if self.questions else None

    @property
    def current_po(self) -> PurchaseOrder | None:
        return self.po_versions[-1] if self.po_versions else None

    def current_quotes(self) -> list[Quote]:
        """The latest quote of each supplier, in order of first arrival."""
        latest: dict[str, Quote] = {}
        for quote in self.quotes:
            latest[quote.supplier_id] = quote
        return list(latest.values())


class AuditEvent(StrictModel):
    """One line of runtime/audit.jsonl: who did what, when."""

    at: datetime = Field(default_factory=utc_now)
    case_id: str = NonEmptyStr
    actor: str = NonEmptyStr  # "agent", "system" or a human name
    event: str = NonEmptyStr  # e.g. case_created, rfq_drafted, rfq_edited, rfq_approved, rfq_sent
    details: dict[str, Any] = Field(default_factory=dict)
