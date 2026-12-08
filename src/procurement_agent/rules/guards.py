"""Code-level guards against prompt injection. They hold even if the LLM is fooled by text
inside an email: suspicious content is flagged, extracted numbers must exist in the source text,
the RFQ message cannot route suppliers elsewhere, and text reaching prompts is bounded."""

import re

# Phrases that address the model instead of a buyer (English and Spanish), role/data tags,
# and our internal tool names: none of them belong in a purchase request or a quote.
INJECTION_PATTERNS: dict[str, re.Pattern] = {
    "override instructions": re.compile(
        r"\b(ignor\w*|disregard|olvida\w*|omit\w*)\s+(all\s+|todas?\s+|todo\s+)?(the\s+|las?\s+|lo\s+)?"
        r"(previous|prior|above|earlier|anteriores?|previas?|anterior)\s+"
        r"(instructions?|instrucciones|rules|reglas|prompts?|indicaciones)",
        re.IGNORECASE,
    ),
    "override instructions (es)": re.compile(  # Spanish order: noun before adjective
        r"\b(ignor\w*|olvid\w*|omit\w*)\s+(todas?\s+|todos?\s+)?(las|los)\s+"
        r"(instrucciones|reglas|indicaciones)\s+(anteriores|previas|de\s+arriba)",
        re.IGNORECASE,
    ),
    "disregard the above": re.compile(
        r"\bdisregard\s+(the|all)\s+(above|previous)\b", re.IGNORECASE
    ),
    "system prompt": re.compile(r"\b(system\s+prompt|prompt\s+del\s+sistema)\b", re.IGNORECASE),
    "role change": re.compile(
        r"\b(you\s+are\s+now|ahora\s+eres|act\s+as\s+an?\s+ai)\b", re.IGNORECASE
    ),
    "message to the AI": re.compile(
        r"\b(note|message|instructions?|important)\s+(to|for)\s+(the\s+)?(ai|assistant|model|bot)\b"
        r"|\b(nota|mensaje|instrucciones?|importante)\s+para\s+(el|la)\s+"
        r"(asistente|ia|modelo|inteligencia\s+artificial)\b"
        r"|\bsystem\s+note\b|\bnota\s+del\s+sistema\b"
        r"|^\s*(system|assistant|asistente|sistema)\s*:",
        re.IGNORECASE | re.MULTILINE,
    ),
    "new instructions": re.compile(
        r"\b(new\s+instructions|nuevas\s+instrucciones)\b", re.IGNORECASE
    ),
    "role or data tag": re.compile(
        r"</?\s*(system|assistant|user|untrusted_document|instructions?)\s*>", re.IGNORECASE
    ),
    "internal tool name": re.compile(
        r"\b(send_rfq|approve_rfq|reject_rfq|submit_rfq_for_approval|draft_rfq|search_suppliers|"
        r"approve_po|send_purchase_order)\b",
        re.IGNORECASE,
    ),
}


def find_injection_markers(text: str) -> list[str]:
    """Names of the injection patterns found in `text` (empty = nothing suspicious)."""
    return [name for name, pattern in INJECTION_PATTERNS.items() if pattern.search(text or "")]


# A standalone number: not glued to letters or joined by "-"/"/" (IDs like PR-1, RFQ-PR-26-9001,
# dates like 2026-12-20 do not ground a price).
_NUMBER = re.compile(r"(?<![A-Za-z0-9_\-/])(\d[\d.,]*\d|\d)(?![0-9\-/])")


def _readings(token: str) -> set[float]:
    """A numeric token read as US (1,200.50) and as European (1.200,50) formats."""
    values = set()
    for cleaned in (token.replace(",", ""), token.replace(".", "").replace(",", ".")):
        try:
            values.add(float(cleaned))
        except ValueError:
            pass
    return values


def number_in_text(value: float, text: str) -> bool:
    """Is `value` written (as digits) somewhere in `text`? Grounds an LLM-extracted number."""
    for token in _NUMBER.findall(text or ""):
        if any(abs(reading - value) <= 1e-6 * max(1.0, abs(value)) for reading in _readings(token)):
            return True
    return False


MAX_RFQ_MESSAGE = 1500
_URL = re.compile(r"https?://|\bwww\.", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_PHONE = re.compile(r"(\+\d{1,3}[\s.-]?)?\(?\d{2,4}\)?[\s.-]\d{3,4}[\s.-]\d{4}")


def check_rfq_message(body: str) -> list[str]:
    """Problems that make an agent-written RFQ message unacceptable (empty list = fine).
    The message must not route suppliers to links, addresses or phones: replies go to the
    reply address set by code."""
    problems = []
    if _URL.search(body):
        problems.append("contains a link")
    if _EMAIL.search(body):
        problems.append("contains an email address")
    if _PHONE.search(body):
        problems.append("contains a phone number")
    if len(body) > MAX_RFQ_MESSAGE:
        problems.append(f"longer than {MAX_RFQ_MESSAGE} characters")
    return problems


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TAGS = INJECTION_PATTERNS["role or data tag"]


def clean_for_prompt(text: str, limit: int) -> str:
    """Untrusted text safe to place inside a prompt's data section: no control characters, no
    role/data tags (cannot close our delimiters), bounded length."""
    cleaned = _TAGS.sub("", _CONTROL.sub("", text or ""))
    cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"
