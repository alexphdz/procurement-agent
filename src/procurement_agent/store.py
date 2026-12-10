"""Persistence. `CaseStore`: JSON files in runtime/ (tests, and the app without DATABASE_URL);
`db.store.PgCaseStore`: PostgreSQL with the same methods (Phase 18). Use `open_store()`."""

import fcntl
import hashlib
import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from procurement_agent.models.rfq import AuditEvent, Case

DEFAULT_RUNTIME_DIR = Path(__file__).resolve().parents[2] / "runtime"


_local = threading.local()


def _held_locks() -> set[str]:
    """Case locks held by the current thread (makes CaseStore.lock reentrant)."""
    if not hasattr(_local, "held"):
        _local.held = set()
    return _local.held


class CaseNotFoundError(LookupError):
    pass


class CaseFormatError(ValueError):
    """The stored case was written by an older version and no longer matches the model."""


class CaseStore:
    def __init__(self, root: Path = DEFAULT_RUNTIME_DIR):
        self.root = Path(root)
        self.cases_dir = self.root / "cases"
        self.audit_path = self.root / "audit.jsonl"
        self.outbox_dir = self.root / "outbox"

    def save(self, case: Case) -> None:
        self.cases_dir.mkdir(parents=True, exist_ok=True)
        self._case_path(case.case_id).write_text(case.model_dump_json(indent=2), encoding="utf-8")

    def load(self, case_id: str) -> Case:
        path = self._case_path(case_id)
        if not path.exists():
            raise CaseNotFoundError(f"Case not found: {case_id}")
        try:
            return Case.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as error:
            first = error.errors()[0]
            raise CaseFormatError(
                f"Case {case_id} was stored with an older format; re-run its request to "
                f"replace it, or delete it ({first['msg']} at "
                f"{'.'.join(map(str, first['loc']))})"
            ) from error

    @contextmanager
    def lock(self, case_id: str) -> Iterator[None]:
        """Exclusive per-case lock (also across processes): load → change → save inside it, so
        two events on the same case never overwrite each other. Other cases are not blocked.
        Reentrant: code already holding the case's lock in this thread does not wait again."""
        held = _held_locks()
        if case_id in held:
            yield
            return
        held.add(case_id)
        try:
            with self._lock(case_id):
                yield
        finally:
            held.discard(case_id)

    @contextmanager
    def _lock(self, case_id: str) -> Iterator[None]:
        path = self.root / "locks" / f"{case_id}.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        busy = path.with_suffix(".busy")  # "being processed" marker for the buyer UI
        with path.open("w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            busy.touch()
            try:
                yield
            finally:
                busy.unlink(missing_ok=True)
                fcntl.flock(handle, fcntl.LOCK_UN)

    def delete(self, case_id: str) -> None:
        self._case_path(case_id).unlink(missing_ok=True)

    def list_cases(self) -> list[Case]:
        if not self.cases_dir.exists():
            return []
        cases = []
        for path in self.cases_dir.glob("*.json"):
            try:
                cases.append(self.load(path.stem))
            except CaseFormatError:
                continue  # older format: skipped in listings; loading it by id explains why
        return sorted(cases, key=lambda case: case.created_at)

    def exists(self, case_id: str) -> bool:
        return self._case_path(case_id).exists()

    def append_audit(self, event: AuditEvent) -> None:
        """Append-only: events are never rewritten or deleted."""
        self.root.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a", encoding="utf-8") as audit:
            audit.write(event.model_dump_json() + "\n")
        self._after_audit(event)

    def _after_audit(self, event: AuditEvent) -> None:
        """The audit is the single hook for buyer notifications (V1-05); never raises."""
        from procurement_agent.notify import on_audit

        on_audit(event, self)

    def read_audit(self, case_id: str | None = None) -> list[AuditEvent]:
        if not self.audit_path.exists():
            return []
        events = [
            AuditEvent.model_validate_json(line)
            for line in self.audit_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        return [e for e in events if case_id is None or e.case_id == case_id]

    def _case_path(self, case_id: str) -> Path:
        return self.cases_dir / f"{case_id}.json"

    # --- Every email in and out (kept internally) ----------------------------------------------

    def _email_path(self, direction: str, message_key: str) -> Path:
        name = hashlib.sha1(message_key.encode()).hexdigest()[:20]
        return self.root / "emails" / direction / f"{name}.json"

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
        """Record an email once (same direction + key again is ignored)."""
        path = self._email_path(direction, message_key)
        if path.exists():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "direction": direction,
            "message_key": message_key,
            "at": at.isoformat(),
            "kind": kind,
            "case_id": case_id,
            "supplier_id": supplier_id,
            "from_address": from_address,
            "to_addresses": to_addresses,
            "subject": subject,
            "body": body,
            "headers": headers or {},
            "attachments": attachments or [],
            "status": status,
            "detail": detail,
        }
        path.write_text(json.dumps(record, ensure_ascii=False, indent=1), "utf-8")

    def update_email(self, direction: str, message_key: str, **changes: Any) -> None:
        """Status, kind, case or detail learned after processing."""
        path = self._email_path(direction, message_key)
        if not path.exists():
            return
        record = json.loads(path.read_text("utf-8"))
        record.update({k: v for k, v in changes.items() if v is not None})
        path.write_text(json.dumps(record, ensure_ascii=False, indent=1), "utf-8")

    def read_emails(self, case_id: str | None = None) -> list[dict]:
        folder = self.root / "emails"
        records = (
            [json.loads(p.read_text("utf-8")) for p in folder.glob("*/*.json")]
            if folder.exists()
            else []
        )
        records = [r for r in records if case_id is None or r.get("case_id") == case_id]
        return sorted(records, key=lambda r: (r["at"], r["direction"]))

    # --- Requester directory, chat, AI usage ---------------------------------------------------

    def _requesters_path(self) -> Path:
        return self.root / "requesters.json"

    def requester_email(self, key: str) -> str | None:
        path = self._requesters_path()
        return json.loads(path.read_text("utf-8")).get(key) if path.exists() else None

    def save_requester_email(self, key: str, email: str) -> None:
        path = self._requesters_path()
        directory = json.loads(path.read_text("utf-8")) if path.exists() else {}
        directory[key] = email
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(directory, indent=2, ensure_ascii=False), "utf-8")

    # --- Supplier directory (Phase 19) ----------------------------------------------------------

    def _suppliers_path(self) -> Path:
        return self.root / "suppliers_added.json"  # changes on top of data/suppliers.json

    def list_suppliers(self):
        from procurement_agent.tools.suppliers import DEFAULT_SUPPLIERS_PATH, read_supplier_file

        merged = {s.id: s for s in read_supplier_file(DEFAULT_SUPPLIERS_PATH)}
        path = self._suppliers_path()
        if path.exists():
            merged.update({s.id: s for s in read_supplier_file(path)})
        return list(merged.values())

    def save_supplier(self, supplier, source: str = "manual") -> None:
        path = self._suppliers_path()
        rows = json.loads(path.read_text("utf-8")) if path.exists() else []
        rows = [r for r in rows if r["id"] != supplier.id] + [supplier.model_dump(mode="json")]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), "utf-8")

    # --- Purchase memory (Phase 20): brute-force cosine over a small JSONL file -------------------

    def _prices_path(self) -> Path:
        return self.root / "price_history.jsonl"

    def _price_rows(self) -> list[dict]:
        path = self._prices_path()
        return (
            [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]
            if path.exists()
            else []
        )

    def add_prices(self, records: list, model: str) -> int:
        """(PriceRecord, vector) pairs; a source_ref already stored is skipped. Returns added."""
        known = {r["record"]["source_ref"] for r in self._price_rows()}
        added = 0
        self.root.mkdir(parents=True, exist_ok=True)
        with self._prices_path().open("a", encoding="utf-8") as file:
            for record, vector in records:
                if record.source_ref in known:
                    continue
                known.add(record.source_ref)
                file.write(
                    json.dumps(
                        {"record": record.model_dump(mode="json"), "vector": vector, "model": model}
                    )
                    + "\n"
                )
                added += 1
        return added

    def search_prices(
        self, vector: list[float], limit: int = 20, exclude_case: str | None = None
    ) -> list[tuple]:
        from procurement_agent.memory.embeddings import cosine
        from procurement_agent.models.memory import PriceRecord

        scored = [
            (PriceRecord.model_validate(r["record"]), cosine(vector, r["vector"]))
            for r in self._price_rows()
            if exclude_case is None or r["record"].get("case_id") != exclude_case
        ]
        return sorted(scored, key=lambda pair: -pair[1])[:limit]

    def count_prices(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in self._price_rows():
            counts[row["record"]["source"]] = counts.get(row["record"]["source"], 0) + 1
        return counts

    def chat(self):
        from procurement_agent.chat.store import ChatStore

        return ChatStore(self)

    def usage_log(self):
        from procurement_agent.llm.usage import UsageLog

        return UsageLog(self.root / "usage.jsonl")


def open_store(root: Path | str | None = None) -> CaseStore:
    """The store the app uses: PostgreSQL when DATABASE_URL is set, otherwise JSON files.
    Files (reports, outbox, uploads) live under `root` in both cases."""
    from procurement_agent.db.engine import organization_id

    return store_for(base_runtime_dir(root), organization_id())


def base_runtime_dir(root: Path | str | None = None) -> Path:
    return Path(root or os.environ.get("PROCURE_RUNTIME_DIR") or DEFAULT_RUNTIME_DIR)


def store_for(base: Path | str, organization: str) -> CaseStore:
    """The store of one company: its rows in PostgreSQL (or its JSON files) and its own folder
    for files (V1-04). `base` is the runtime folder of the installation."""
    from procurement_agent.db.engine import database_url
    from procurement_agent.tenancy import organization_root

    root = organization_root(Path(base), organization)
    url = database_url()
    if url:
        from procurement_agent.db.store import PgCaseStore

        return PgCaseStore(root, url, organization=organization)
    return CaseStore(root)
