"""What the LLM returns. Deliberately tolerant: raw text for quantity, unit and dates, so the LLM
never has to invent data to pass validation. Code turns it into a strict PurchaseRequest.

All fields are required and "" means "not stated in the document" (instead of optional/null):
the structured-output API rejects schemas with too many optional/union fields.
"""

from pydantic import BaseModel

from procurement_agent.models.enums import ApprovalStatus, Priority


class ExtractedItem(BaseModel):
    description: str
    quantity: str
    unit_text: str
    specifications: str


class ExtractedRequest(BaseModel):
    request_id: str
    requested_on: str
    department: str
    requester: str
    delivery_site: str
    cost_center: str
    requisition_approval: ApprovalStatus
    priority: Priority
    business_reason: str
    contract_reference: str
    items: list[ExtractedItem]
    required_by: str
    spec_gaps: list[str]
    spec_suggestions: list[str]
