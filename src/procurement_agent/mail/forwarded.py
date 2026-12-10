"""Forwarded supplier replies (V1-01): the buyer forwards a quote that reached their own mailbox.
Pure code: who wrote the forwarded message, and which RFQ of ours it answers."""

import re

from procurement_agent.config import EmailSettings
from procurement_agent.mail.addresses import base_address, effective_supplier_email
from procurement_agent.models import Supplier
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.models.rfq import Case
from procurement_agent.store import CaseStore
from procurement_agent.tools.quotes import RFQ_ID, QuoteRejected
from procurement_agent.tools.suppliers import load_suppliers

# Gmail (EN/ES), Outlook and Apple Mail markers that open a forwarded block.
MARKERS = re.compile(
    r"^\s*(-{3,}\s*(forwarded message|mensaje reenviado|original message|mensaje original)"
    r"\s*-{3,}|_{10,}|begin forwarded message:|inicio del mensaje reenviado:)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
FORWARD_SUBJECT = re.compile(r"^\s*(fwd?|rv|reenviar|tr)\s*:", re.IGNORECASE)
FROM_LINE = re.compile(r"^\s*[*>]*\s*(from|de)\s*:\s*\**\s*(.+)$", re.IGNORECASE | re.MULTILINE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def forwarded_sender(body: str, subject: str = "") -> str | None:
    """The address in the first From:/De: line of the forwarded block, if there is one."""
    marker = MARKERS.search(body)
    if marker is not None:
        text = body[marker.end() :]
    elif FORWARD_SUBJECT.match(subject):
        text = body
    else:
        return None
    line = FROM_LINE.search(text)
    if line is None:
        return None
    found = EMAIL.search(line.group(2))
    return found.group(0).casefold() if found else None


def rfq_ids(payload: WebhookPayload) -> set[str]:
    return set(RFQ_ID.findall(f"{payload.subject}\n{payload.body}"))


def is_buyer_address(address: str, settings: EmailSettings) -> bool:
    return base_address(address) in {base_address(a) for a in settings.buyer_addresses}


def match_forwarded_quote(
    payload: WebhookPayload, store: CaseStore, settings: EmailSettings
) -> tuple[Case, Supplier]:
    """The case (from the RFQ ID) and the invited supplier (from the forwarded sender).
    Raises QuoteRejected with a reason the buyer can act on."""
    found = rfq_ids(payload)
    if len(found) != 1:
        raise QuoteRejected(f"Forwarded quote references several RFQs: {sorted(found)}")
    rfq_id = found.pop()
    case_id = rfq_id.removeprefix("RFQ-")
    if not store.exists(case_id) or store.load(case_id).current_rfq is None:
        raise QuoteRejected(f"Forwarded quote for unknown {rfq_id}")
    case = store.load(case_id)
    sender = forwarded_sender(payload.body, payload.subject)
    suppliers = load_suppliers()
    ids = [s.id for s in suppliers]
    for supplier in suppliers:
        if supplier.id not in case.current_rfq.supplier_ids or sender is None:
            continue
        # Test inboxes differ only by +tag (you+sup1@, you+sup2@): compared exactly.
        test_inbox = effective_supplier_email(supplier, ids, settings).casefold()
        if sender == test_inbox or base_address(sender) == base_address(str(supplier.email)):
            return case, supplier
    raise QuoteRejected(
        f"Forwarded quote for {rfq_id}: could not tell which supplier sent it "
        f"({sender or 'no original sender found'}). Add it from the case page."
    )
