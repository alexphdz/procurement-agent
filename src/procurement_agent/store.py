"""File-based persistence for the pre-MVP: one JSON file per case + an append-only audit log."""

from pathlib import Path

from procurement_agent.models.rfq import AuditEvent, Case

DEFAULT_RUNTIME_DIR = Path(__file__).resolve().parents[2] / "runtime"


class CaseNotFoundError(LookupError):
    pass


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
        return Case.model_validate_json(path.read_text(encoding="utf-8"))

    def delete(self, case_id: str) -> None:
        self._case_path(case_id).unlink(missing_ok=True)

    def list_cases(self) -> list[Case]:
        if not self.cases_dir.exists():
            return []
        return sorted(
            (
                Case.model_validate_json(p.read_text(encoding="utf-8"))
                for p in self.cases_dir.glob("*.json")
            ),
            key=lambda case: case.created_at,
        )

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
