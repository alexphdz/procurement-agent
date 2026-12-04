from pydantic import EmailStr, Field

from procurement_agent.models.enums import Currency, IncotermRule
from procurement_agent.models.request import NonEmptyStr, StrictModel


class Supplier(StrictModel):
    id: str = NonEmptyStr
    name: str = NonEmptyStr
    email: EmailStr
    country: str = NonEmptyStr
    city: str = NonEmptyStr
    categories: list[str] = Field(min_length=1)
    typical_lead_time_days: int = Field(ge=0)
    currency: Currency
    default_incoterm: IncotermRule | None = None
    active: bool = True
