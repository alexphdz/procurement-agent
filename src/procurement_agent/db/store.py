"""PostgreSQL storage (Phase 18): the same methods as the JSON-file CaseStore. Case locks are
Postgres advisory locks (across processes and servers); files (reports, outbox, uploads) stay
under `root` until S3 (AWS phase)."""

import hashlib
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from procurement_agent.db.engine import get_engine
from procurement_agent.db.schema import (
    audit_events,
    cases,
    chat_messages,
    email_messages,
    organizations,
    price_history,
    requesters,
    suppliers,
    usage_records,
)
from procurement_agent.models.chat import ChatMessage, Proposal, ProposalStatus
from procurement_agent.models.rfq import AuditEvent, Case, utc_now
from procurement_agent.store import CaseFormatError, CaseNotFoundError, CaseStore


def _key(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, default=str, sort_keys=True).encode()).hexdigest()


class PgCaseStore(CaseStore):
    def __init__(self, root: Path | str, url: str, organization: str = "default"):
        super().__init__(Path(root))
        self.engine = get_engine(url)
        self.org = organization
        with self.engine.begin() as db:
            db.execute(
                pg_insert(organizations)
                .values(id=organization, name=organization)
                .on_conflict_do_nothing()
            )

    # --- Cases --------------------------------------------------------------------------------

    def save(self, case: Case) -> None:
        values = {
            "organization_id": self.org,
            "case_id": case.case_id,
            "state": str(case.state),
            "next_action": str(case.decision.action),
            "created_at": case.created_at,
            "data": case.model_dump(mode="json"),
            "updated_at": func.now(),
        }
        statement = pg_insert(cases).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=["organization_id", "case_id"],
            set_={k: statement.excluded[k] for k in ("state", "next_action", "data", "updated_at")},
        )
        with self.engine.begin() as db:
            db.execute(statement)

    def load(self, case_id: str) -> Case:
        with self.engine.connect() as db:
            data = db.execute(
                select(cases.c.data).where(
                    cases.c.organization_id == self.org, cases.c.case_id == case_id
                )
            ).scalar()
        if data is None:
            raise CaseNotFoundError(f"Case not found: {case_id}")
        try:
            return Case.model_validate(data)
        except ValidationError as error:
            raise CaseFormatError(f"Case {case_id} was stored with an older format") from error

    def exists(self, case_id: str) -> bool:
        with self.engine.connect() as db:
            return (
                db.execute(
                    select(cases.c.case_id).where(
                        cases.c.organization_id == self.org, cases.c.case_id == case_id
                    )
                ).first()
                is not None
            )

    def delete(self, case_id: str) -> None:
        with self.engine.begin() as db:
            db.execute(
                delete(cases).where(cases.c.organization_id == self.org, cases.c.case_id == case_id)
            )

    def list_cases(self) -> list[Case]:
        with self.engine.connect() as db:
            rows = (
                db.execute(
                    select(cases.c.data)
                    .where(cases.c.organization_id == self.org)
                    .order_by(cases.c.created_at, cases.c.case_id)
                )
                .scalars()
                .all()
            )
        result = []
        for data in rows:
            try:
                result.append(Case.model_validate(data))
            except ValidationError:
                continue  # older format: skipped in listings, as with files
        return result

    @contextmanager
    def _lock(self, case_id: str) -> Iterator[None]:
        """Postgres advisory lock on (organization, case): works across processes and servers.
        The `.busy` marker file still tells the buyer UI the case is being processed."""
        busy = self.root / "locks" / f"{case_id}.busy"
        busy.parent.mkdir(parents=True, exist_ok=True)
        with self.engine.connect() as db:
            db.execute(
                text("select pg_advisory_lock(hashtext(:k))"), {"k": f"{self.org}/{case_id}"}
            )
            busy.touch()
            try:
                yield
            finally:
                busy.unlink(missing_ok=True)
                db.execute(
                    text("select pg_advisory_unlock(hashtext(:k))"), {"k": f"{self.org}/{case_id}"}
                )
                db.commit()

    # --- Audit (append-only) ------------------------------------------------------------------

    def append_audit(self, event: AuditEvent) -> None:
        data = event.model_dump(mode="json")
        with self.engine.begin() as db:
            db.execute(
                pg_insert(audit_events)
                .values(
                    organization_id=self.org,
                    event_key=_key(data),
                    at=event.at,
                    case_id=event.case_id,
                    actor=event.actor,
                    event=event.event,
                    details=data["details"],
                )
                .on_conflict_do_nothing()
            )
        self._after_audit(event)

    def read_audit(self, case_id: str | None = None) -> list[AuditEvent]:
        query = select(audit_events).where(audit_events.c.organization_id == self.org)
        if case_id is not None:
            query = query.where(audit_events.c.case_id == case_id)
        with self.engine.connect() as db:
            rows = db.execute(query.order_by(audit_events.c.id)).mappings().all()
        return [
            AuditEvent(
                at=r["at"],
                case_id=r["case_id"],
                actor=r["actor"],
                event=r["event"],
                details=r["details"],
            )
            for r in rows
        ]

    # --- Emails -------------------------------------------------------------------------------

    def log_email(
        self,
        direction: str,
        message_key: str,
        *,
        at: datetime,
        from_address: str,
        to_addresses: list[str],
        subject: str = "",
        body: str = "",
        kind: str = "inbound",
        case_id: str | None = None,
        supplier_id: str | None = None,
        headers: dict | None = None,
        attachments: list[dict] | None = None,
        status: str = "stored",
        detail: str = "",
    ) -> None:
        with self.engine.begin() as db:
            db.execute(
                pg_insert(email_messages)
                .values(
                    organization_id=self.org,
                    message_key=message_key,
                    direction=direction,
                    kind=kind,
                    case_id=case_id,
                    supplier_id=supplier_id,
                    at=at,
                    from_address=from_address,
                    to_addresses=to_addresses,
                    subject=subject or "",
                    body=body or "",
                    headers=headers or {},
                    attachments=attachments or [],
                    status=status,
                    detail=detail or "",
                )
                .on_conflict_do_nothing()
            )

    def update_email(self, direction: str, message_key: str, **changes: Any) -> None:
        values = {k: v for k, v in changes.items() if v is not None}
        if not values:
            return
        with self.engine.begin() as db:
            db.execute(
                update(email_messages)
                .where(
                    email_messages.c.organization_id == self.org,
                    email_messages.c.direction == direction,
                    email_messages.c.message_key == message_key,
                )
                .values(**values)
            )

    def read_emails(self, case_id: str | None = None) -> list[dict]:
        query = select(email_messages).where(email_messages.c.organization_id == self.org)
        if case_id is not None:
            query = query.where(email_messages.c.case_id == case_id)
        with self.engine.connect() as db:
            rows = db.execute(query.order_by(email_messages.c.at, email_messages.c.direction))
            return [dict(r, at=r["at"].isoformat()) for r in rows.mappings().all()]

    # --- Requesters, chat, usage --------------------------------------------------------------

    def requester_email(self, key: str) -> str | None:
        with self.engine.connect() as db:
            return db.execute(
                select(requesters.c.email).where(
                    requesters.c.organization_id == self.org, requesters.c.requester_key == key
                )
            ).scalar()

    def save_requester_email(self, key: str, email: str) -> None:
        statement = pg_insert(requesters).values(
            organization_id=self.org, requester_key=key, email=email
        )
        with self.engine.begin() as db:
            db.execute(
                statement.on_conflict_do_update(
                    index_elements=["organization_id", "requester_key"],
                    set_={"email": email, "updated_at": func.now()},
                )
            )

    # --- Supplier directory (Phase 19) ----------------------------------------------------------

    def list_suppliers(self):
        from procurement_agent.models import Supplier

        with self.engine.connect() as db:
            rows = (
                db.execute(
                    select(suppliers)
                    .where(suppliers.c.organization_id == self.org)
                    .order_by(suppliers.c.supplier_id)
                )
                .mappings()
                .all()
            )
        return [
            Supplier(
                id=r["supplier_id"],
                name=r["name"],
                email=r["email"],
                country=r["country"],
                city=r["city"],
                categories=r["categories"],
                serves_countries=r["serves_countries"],
                lead_time_days=r["lead_time_days"],
                currency=r["currency"],
                default_incoterm=r["default_incoterm"],
                active=r["active"],
            )
            for r in rows
        ]

    def save_supplier(self, supplier, source: str = "manual") -> None:
        data = supplier.model_dump(mode="json")
        values = {
            k: data[k]
            for k in (
                "name",
                "email",
                "country",
                "city",
                "categories",
                "serves_countries",
                "lead_time_days",
                "currency",
                "default_incoterm",
                "active",
            )
        }
        statement = pg_insert(suppliers).values(
            organization_id=self.org, supplier_id=supplier.id, source=source, **values
        )
        with self.engine.begin() as db:
            db.execute(
                statement.on_conflict_do_update(
                    index_elements=["organization_id", "supplier_id"],
                    set_={**values, "source": source, "updated_at": func.now()},
                )
            )

    def has_suppliers(self) -> bool:
        with self.engine.connect() as db:
            return (
                db.execute(
                    select(suppliers.c.supplier_id)
                    .where(suppliers.c.organization_id == self.org)
                    .limit(1)
                ).first()
                is not None
            )

    # --- Purchase memory (Phase 20): pgvector cosine search -------------------------------------

    def add_prices(self, records: list, model: str) -> int:
        added = 0
        with self.engine.begin() as db:
            for record, vector in records:
                result = db.execute(
                    pg_insert(price_history)
                    .values(
                        organization_id=self.org,
                        embedding=vector,
                        embedding_model=model,
                        **record.model_dump(),
                    )
                    .on_conflict_do_nothing()
                    .returning(price_history.c.id)
                )
                added += len(result.fetchall())  # 0 when the source_ref already existed
        return added

    def search_prices(
        self, vector: list[float], limit: int = 20, exclude_case: str | None = None
    ) -> list[tuple]:
        from procurement_agent.models.memory import PriceRecord

        distance = price_history.c.embedding.cosine_distance(vector)
        query = select(price_history, (1 - distance).label("similarity")).where(
            price_history.c.organization_id == self.org
        )
        if exclude_case is not None:
            query = query.where(
                (price_history.c.case_id.is_(None)) | (price_history.c.case_id != exclude_case)
            )
        with self.engine.connect() as db:
            rows = db.execute(query.order_by(distance).limit(limit)).mappings().all()
        fields = PriceRecord.model_fields
        return [(PriceRecord(**{k: r[k] for k in fields}), float(r["similarity"])) for r in rows]

    def count_prices(self) -> dict[str, int]:
        with self.engine.connect() as db:
            rows = db.execute(
                select(price_history.c.source, func.count())
                .where(price_history.c.organization_id == self.org)
                .group_by(price_history.c.source)
            )
            return {source: count for source, count in rows}

    def chat(self) -> "PgChatStore":
        return PgChatStore(self)

    def usage_log(self) -> "PgUsageLog":
        return PgUsageLog(self.engine, self.org)


_thinking: set[str] = set()  # organizations whose chat agent is answering (one server process)
_thinking_lock = threading.Lock()


class PgChatStore:
    """Same methods as chat.store.ChatStore, on the chat_messages table."""

    def __init__(self, store: PgCaseStore):
        self.engine, self.org = store.engine, store.org

    def _rows(self, limit: int | None = None) -> list[ChatMessage]:
        query = (
            select(chat_messages)
            .where(chat_messages.c.organization_id == self.org)
            .order_by(chat_messages.c.at.desc(), chat_messages.c.id.desc())
        )
        if limit:
            query = query.limit(limit)
        with self.engine.connect() as db:
            rows = db.execute(query).mappings().all()
        return [
            ChatMessage(
                id=r["id"],
                at=r["at"],
                role=r["role"],
                text=r["text"],
                focus=r["focus"],
                proposal=Proposal.model_validate(r["proposal"]) if r["proposal"] else None,
            )
            for r in reversed(rows)
        ]

    def messages(self, limit: int | None = None) -> list[ChatMessage]:
        return self._rows(limit)

    def add(
        self, role: str, text: str = "", focus: str | None = None, proposal: Proposal | None = None
    ) -> ChatMessage:
        import uuid

        message = ChatMessage(
            id=uuid.uuid4().hex[:10],
            at=utc_now(),
            role=role,
            text=text,
            focus=focus,
            proposal=proposal,
        )
        with self.engine.begin() as db:
            db.execute(
                insert(chat_messages).values(
                    id=message.id,
                    organization_id=self.org,
                    at=message.at,
                    role=role,
                    text=text,
                    focus=focus,
                    proposal=proposal.model_dump(mode="json") if proposal else None,
                )
            )
        return message

    def _proposal_row(self, db, proposal_id: str):
        return db.execute(
            select(chat_messages.c.id, chat_messages.c.proposal)
            .where(
                chat_messages.c.organization_id == self.org,
                chat_messages.c.proposal["id"].as_string() == proposal_id,
            )
            .with_for_update()
        ).first()

    def proposal(self, proposal_id: str) -> Proposal | None:
        with self.engine.connect() as db:
            row = self._proposal_row(db, proposal_id)
        return Proposal.model_validate(row.proposal) if row else None

    def _change(self, proposal_id: str, **changes: Any) -> None:
        with self.engine.begin() as db:
            row = self._proposal_row(db, proposal_id)
            if row is None:
                return
            data = {**row.proposal, **changes}
            db.execute(
                update(chat_messages).where(chat_messages.c.id == row.id).values(proposal=data)
            )

    def set_status(self, proposal_id: str, status: ProposalStatus, result: str = "") -> None:
        changes: dict[str, Any] = {"status": str(status)}
        if result:
            changes["result"] = result
        self._change(proposal_id, **changes)

    def set_decided(self, proposal_id: str, decided: dict) -> None:
        self._change(proposal_id, decided=decided)

    def set_thinking(self, on: bool) -> None:
        with _thinking_lock:
            (_thinking.add if on else _thinking.discard)(self.org)

    def thinking(self) -> bool:
        return self.org in _thinking


class PgUsageLog:
    """Same methods as llm.usage.UsageLog, on the usage_records table."""

    def __init__(self, engine, org: str):
        self.engine, self.org = engine, org

    def append(self, record: dict[str, Any]) -> None:
        values = {
            k: record.get(k)
            for k in (
                "type",
                "model",
                "purpose",
                "case_id",
                "scope",
                "run",
                "input_tokens",
                "output_tokens",
                "cache_read_tokens",
                "cache_write_tokens",
                "cost_usd",
                "cost_estimated",
                "latency_ms",
                "request_id",
            )
        }
        with self.engine.begin() as db:
            db.execute(
                pg_insert(usage_records)
                .values(
                    organization_id=self.org,
                    record_key=_key(record),
                    at=datetime.fromisoformat(record["at"]),
                    **values,
                )
                .on_conflict_do_nothing()
            )

    def read(self) -> list[dict[str, Any]]:
        with self.engine.connect() as db:
            rows = (
                db.execute(
                    select(usage_records)
                    .where(usage_records.c.organization_id == self.org)
                    .order_by(usage_records.c.id)
                )
                .mappings()
                .all()
            )
        links = {r["scope"]: r["case_id"] for r in rows if r["type"] == "link"}
        calls = []
        for r in rows:
            if r["type"] != "call":
                continue
            call = {
                k: r[k]
                for k in (
                    "model",
                    "purpose",
                    "case_id",
                    "scope",
                    "run",
                    "input_tokens",
                    "output_tokens",
                    "cache_read_tokens",
                    "cache_write_tokens",
                    "cost_usd",
                    "cost_estimated",
                    "latency_ms",
                    "request_id",
                )
            }
            call.update(type="call", at=r["at"].isoformat())
            call["case_id"] = call["case_id"] or links.get(call["scope"])
            calls.append(call)
        return calls
