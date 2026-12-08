"""Questions to the requester (Phase 16). Code decides WHAT to ask (missing fields, open spec
gaps); the LLM writes only greeting and closing; the buyer approves the exact email (always);
the answer, sent to a reply address bound to the case, is applied as a correction."""

import json
from dataclasses import dataclass
from datetime import date

from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM, load_prompt
from procurement_agent.llm.usage import usage_scope
from procurement_agent.mail.addresses import (
    base_address,
    buyer_address,
    new_reply_token,
    reply_address,
)
from procurement_agent.models import NextAction, PurchaseRequest
from procurement_agent.models.questions import QuestionsDraft, QuestionStatus, RequesterQuestions
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.models.rfq import Case, CaseState, utc_now
from procurement_agent.rules.guards import check_rfq_message
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError, save_with_audit
from procurement_agent.workflow.approvals import named_person

SPANISH = {"MX", "ES", "PE", "CL"}
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def questions_needed(request: PurchaseRequest) -> tuple[list[str], list[str]]:
    """(what we need to quote, what would help if known). Deterministic."""
    needed = []
    for index, item in enumerate(request.items, start=1):
        label = f"item {index} ({item.description})" if len(request.items) > 1 else item.description
        if item.quantity is None:
            needed.append(f"Quantity of {label}")
        if item.unit is None:
            needed.append(f"Unit of measure of {label}")
    if request.required_by is None:
        needed.append("Required delivery date")
    needed += [f"Specification: {gap}" for gap in request.spec_gaps]
    return needed, list(request.spec_suggestions)


def _directory_path(store: CaseStore):
    return store.root / "requesters.json"


def _directory_key(request: PurchaseRequest) -> str | None:
    key = (request.requester or request.department or "").strip().casefold()
    return key or None


def requester_email(case: Case, store: CaseStore) -> str | None:
    """The request email's sender, else the address saved for this requester/department."""
    sender = (case.inbound.metadata.get("from") if case.inbound else None) or ""
    if "@" in sender:
        return sender.strip()
    key, path = _directory_key(case.purchase_request), _directory_path(store)
    if key and path.exists():
        return json.loads(path.read_text("utf-8")).get(key)
    return None


def _remember(case: Case, email: str, store: CaseStore) -> None:
    key, path = _directory_key(case.purchase_request), _directory_path(store)
    if not key:
        return
    directory = json.loads(path.read_text("utf-8")) if path.exists() else {}
    directory[key] = email
    path.write_text(json.dumps(directory, indent=2, ensure_ascii=False), "utf-8")


def draft_questions(case: Case, llm: LLM, store: CaseStore, config: BuyerConfig) -> Case:
    """For a CLARIFY case: a new DRAFT waiting for the buyer's approval."""
    if case.decision.action != NextAction.CLARIFY:
        raise RfqError(f"Case {case.case_id} is not missing information")
    request = case.purchase_request
    needed, optional = questions_needed(request)
    country = config.site_country(request.delivery_site)
    spanish = country in SPANISH or country is None
    language = "Spanish" if spanish else "English"
    item = request.items[0].description if request.items else "your request"
    brief = (
        f"Language: {language}\nRequest {case.case_id}: {item}\n"
        + "NEEDED:\n"
        + "\n".join(f"{n}. {q}" for n, q in enumerate(needed, 1))
        + "\nOPTIONAL:\n"
        + ("\n".join(f"{n}. {q}" for n, q in enumerate(optional, 1)) or "none")
    )
    with usage_scope(purpose="requester_questions", case_id=case.case_id):
        for _ in range(2):  # retry once if the LLM did not keep every item
            draft = llm.extract(load_prompt("requester_questions"), brief, QuestionsDraft)
            if len(draft.needed) == len(needed) and len(draft.optional) == len(optional):
                break
    for part in (draft.intro, draft.closing):
        problems = check_rfq_message(part)
        if problems:
            raise RfqError(f"Questions text rejected: {', '.join(problems)}")
    heading, maybe = (
        ("Necesitamos:", "Si los tienes, también nos ayudan:")
        if spanish
        else ("We need:", "If you have them, these also help:")
    )
    # The LLM's wording only if it kept every item (same count); never lose a question.
    asked = draft.needed if len(draft.needed) == len(needed) and all(draft.needed) else needed
    # Optional items only in the LLM's wording (untranslated or repeated ones are left out).
    extra = [o for o in draft.optional if o.strip()] if len(draft.optional) == len(optional) else []
    lines = [draft.intro.strip(), "", heading, *[f"- {q}" for q in asked]]
    if extra:
        lines += ["", maybe, *[f"- {o}" for o in extra]]
    lines += ["", draft.closing.strip()]
    subject = draft.subject.strip()
    if case.case_id not in subject:
        subject = f"{subject} ({case.case_id})"
    case.questions.append(
        RequesterQuestions(
            drafted_at=utc_now(),
            to=requester_email(case, store),
            subject=subject,
            body="\n".join(lines),
            needed=needed,
            optional=optional,
        )
    )
    save_with_audit(case, store, "agent", "questions_drafted", needed=needed)
    return case


def send_questions(
    case: Case,
    by: str,
    store: CaseStore,
    config: BuyerConfig,
    to: str | None = None,
    sender=None,
) -> Case:
    """The buyer's "Approve and send": approves the exact email, then sends it."""
    import re

    from procurement_agent.mail.senders import EmailBlocked, EmailSendError, OutgoingEmail, deliver

    questions = case.current_questions
    if questions is None or questions.status != QuestionStatus.DRAFT:
        raise RfqError("There are no questions in DRAFT waiting for approval")
    by = named_person(by)
    if to and to.strip():
        if not re.match(_EMAIL, to.strip()):
            raise RfqError(f"Invalid email address: {to}")
        questions.to = to.strip()
        _remember(case, questions.to, store)
    if not questions.to:
        raise RfqError("The requester's email is needed: type it to send the questions")

    questions.approved_by, questions.approved_hash = by, questions.content_hash()
    token = new_reply_token()
    settings = config.email
    email = OutgoingEmail(
        from_address=buyer_address(settings),
        from_name=settings.buyer_display_name,
        to=[questions.to],
        reply_to=reply_address(settings, token),
        subject=questions.subject,
        text=questions.body,
        kind="questions",
        case_id=case.case_id,
        supplier_id="requester",
    )
    if questions.content_hash() != questions.approved_hash:
        raise RfqError("The questions changed after approval: nothing is sent")
    try:
        deliver(email, settings, store, sender)
    except (EmailBlocked, EmailSendError) as error:
        questions.approved_by = questions.approved_hash = None
        save_with_audit(case, store, "system", "email_failed", error=str(error))
        raise RfqError(f"Sending failed, the questions stay in DRAFT: {error}") from error
    questions.status, questions.sent_at, questions.token = QuestionStatus.SENT, utc_now(), token
    save_with_audit(
        case, store, by, "questions_sent", to=questions.to, hash=questions.approved_hash
    )
    return case


def find_questions_case(store: CaseStore, token: str) -> Case | None:
    return next((c for c in store.list_cases() if any(q.token == token for q in c.questions)), None)


@dataclass
class AnswerResult:
    applied: bool
    detail: str
    case_id: str | None = None


def receive_requester_answer(
    payload: WebhookPayload,
    token: str,
    llm: LLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
) -> AnswerResult:
    """The requester's reply: applied as a correction of the case, only from the requester."""
    from procurement_agent.mail.inbound import document_from_payload
    from procurement_agent.workflow.corrections import correct_request_from_document

    case = find_questions_case(store, token)
    if case is None:
        return AnswerResult(False, "No questions match this reply address")
    questions = next(q for q in case.questions if q.token == token)
    if base_address(payload.from_email) != base_address(questions.to or ""):
        save_with_audit(case, store, "system", "answer_rejected", sender=payload.from_email)
        return AnswerResult(
            False, f"{payload.from_email} is not the requester ({questions.to})", case.case_id
        )
    if case.state not in (CaseState.INTAKE_DONE,) or questions.status != QuestionStatus.SENT:
        return AnswerResult(False, "The case is no longer waiting for this answer", case.case_id)
    questions.status, questions.answered_at = QuestionStatus.ANSWERED, utc_now()
    questions.answered_by = payload.from_email
    save_with_audit(case, store, payload.from_email, "questions_answered")
    record = correct_request_from_document(
        case,
        document_from_payload(payload),
        f"requester {payload.from_email}",
        llm,
        store,
        config,
        today,
    )
    return AnswerResult(True, f"{record.kind} → {record.status}. {record.summary}", case.case_id)
