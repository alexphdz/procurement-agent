from pydantic import Field

from procurement_agent.models.enums import SourceFormat
from procurement_agent.models.request import NonEmptyStr, StrictModel


class InboundDocument(StrictModel):
    """Raw inbound content converted to plain text, ready for extraction."""

    source_format: SourceFormat
    file_name: str
    text: str = NonEmptyStr
    # Email headers (from, to, date, subject, message_id) and attachment names, when present.
    metadata: dict[str, str] = Field(default_factory=dict)
