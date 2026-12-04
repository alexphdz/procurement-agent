from pydantic import EmailStr, Field

from procurement_agent.models.enums import Currency, IncotermRule, SupplierCategory
from procurement_agent.models.request import NonEmptyStr, StrictModel

CountryCode = Field(pattern=r"^[A-Z]{2}$")  # ISO 3166-1 alpha-2


class Supplier(StrictModel):
    id: str = NonEmptyStr
    name: str = NonEmptyStr
    email: EmailStr
    country: str = CountryCode
    city: str = NonEmptyStr
    categories: list[SupplierCategory] = Field(min_length=1)
    serves_countries: list[str] = Field(min_length=1)
    lead_time_days: int = Field(ge=0)
    currency: Currency
    default_incoterm: IncotermRule | None = None
    active: bool = True
