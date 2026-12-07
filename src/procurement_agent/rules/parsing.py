"""Text → value conversions for LLM outputs ("" = not stated). Unparseable → None, not guessed."""

import re
from datetime import date


def blank_to_none(value: str) -> str | None:
    return value.strip() or None


def parse_number(value: str) -> float | None:
    """'5000', '5,000', '$1,200.50', 'MXN 250' → number. Anything ambiguous → None."""
    cleaned = re.sub(r"[^\d.,-]", "", value).replace(",", "")
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_int(value: str) -> int | None:
    number = parse_number(value)
    return int(number) if number is not None and number.is_integer() else None


def parse_date(value: str) -> date | None:
    """ISO date (YYYY-MM-DD) or None."""
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None
