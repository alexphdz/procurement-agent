from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from procurement_agent.models.enums import (
    ApprovalStatus,
    IncotermRule,
    Priority,
    SourceFormat,
    Unit,
)

NonEmptyStr = Field(min_length=1)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Incoterm(StrictModel):
    """An Incoterm is only complete with its named place (e.g. FOB + 'Puerto de Manzanillo').

    Not part of the internal request: it is set when building the RFQ (Phase 2).
    """

    rule: IncotermRule
    named_place: str = NonEmptyStr


class LineItem(StrictModel):
    description: str = NonEmptyStr
    # None = not stated in the request (or unit not recognized). Never invented.
    quantity: float | None = Field(default=None, gt=0)
    unit: Unit | None = None
    specifications: str | None = None


class PurchaseRequest(StrictModel):
    """Internal purchase request, normalized from any inbound format.

    Currency and Incoterm are intentionally absent: internal requests don't carry them.
    """

    source_format: SourceFormat
    request_id: str | None = None
    requested_on: date | None = None
    department: str | None = None
    requester: str | None = None
    delivery_site: str | None = None
    cost_center: str | None = None
    requisition_approval: ApprovalStatus = ApprovalStatus.UNKNOWN
    priority: Priority = Priority.UNKNOWN
    business_reason: str | None = None
    contract_reference: str | None = None
    items: list[LineItem] = Field(min_length=1)
    required_by: date | None = None
    # Objective gaps (referenced-but-missing, "TBD", empty form field). BLOCKING → CLARIFY.
    spec_gaps: list[str] = Field(default_factory=list)
    # LLM's advice on what a supplier may ask. NON-BLOCKING: shown to the buyer at RFQ review.
    spec_suggestions: list[str] = Field(default_factory=list)
    # Code checks on the source text: injection markers, values dropped for not being written.
    security_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _drop_computed_fields(cls, data: Any) -> Any:
        """Serialized requests include `missing_fields`; it is always recomputed, never loaded."""
        if isinstance(data, dict) and "missing_fields" in data:
            data = {k: v for k, v in data.items() if k != "missing_fields"}
        return data

    @computed_field
    @property
    def missing_fields(self) -> list[str]:
        """Critical fields that are empty. Derived by code, never set by hand or by the LLM."""
        missing = []
        for index, item in enumerate(self.items, start=1):
            if item.quantity is None:
                missing.append(f"items[{index}].quantity")
            if item.unit is None:
                missing.append(f"items[{index}].unit")
        if self.required_by is None:
            missing.append("required_by")
        return missing
