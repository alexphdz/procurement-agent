from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from procurement_agent.models.enums import Currency, IncotermRule, RequestChannel, Unit

NonEmptyStr = Field(min_length=1)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Incoterm(StrictModel):
    """An Incoterm is only complete with its named place (e.g. FOB + 'Puerto de Manzanillo')."""

    rule: IncotermRule
    named_place: str = NonEmptyStr


class LineItem(StrictModel):
    description: str = NonEmptyStr
    quantity: float = Field(gt=0)
    unit: Unit
    specifications: str | None = None
    internal_code: str | None = None


class PurchaseRequest(StrictModel):
    """Internal purchase request, normalized from any inbound channel."""

    channel: RequestChannel
    requester_area: str = NonEmptyStr
    requester_name: str | None = None
    requester_email: EmailStr | None = None
    items: list[LineItem] = Field(min_length=1)
    currency: Currency
    delivery_location: str = NonEmptyStr
    required_by: date | None = None
    incoterm: Incoterm | None = None
    notes: str | None = None
