"""File-based persistence for the pre-MVP: one JSON file per case + an append-only audit log."""

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import ValidationError

from procurement_agent.models.rfq import AuditEvent, Case

DEFAULT_RUNTIME_DIR = Path(__file__).resolve().parents[2] / "runtime"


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
        two events on the same case never overwrite each other. Other cases are not blocked."""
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
