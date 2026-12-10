"""What is running right now, so the buyer UI can show work in progress live.

Two sources: background jobs (a file per job in runtime/jobs/, removed when the job ends) and
case locks (a `.busy` marker while a case is being changed, see CaseStore.lock)."""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

from procurement_agent.models.rfq import AuditEvent
from procurement_agent.store import CaseStore

STALE_AFTER = timedelta(minutes=15)  # a job file left by a crashed server is ignored


@dataclass
class Job:
    label: str  # what is happening, in words ("Reading the request")
    case_id: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


class JobTracker:
    def __init__(self, store: CaseStore):
        self.store = store
        self.folder = store.root / "jobs"

    @contextmanager
    def track(self, label: str, case_id: str | None = None) -> Iterator[Job]:
        """Mark work in progress for the duration of the block. A failure is recorded in the
        audit (so the buyer sees it in the activity feed) and re-raised."""
        job = Job(label=label, case_id=case_id)
        self.write(job)
        try:
            yield job
        except Exception as error:
            self.store.append_audit(
                AuditEvent(
                    case_id=job.case_id or "system",
                    actor="system",
                    event="job_failed",
                    details={"job": job.label, "error": str(error).splitlines()[0][:300]},
                )
            )
            raise
        finally:
            (self.folder / f"{job.id}.json").unlink(missing_ok=True)

    def update(self, job: Job, label: str | None = None, case_id: str | None = None) -> None:
        job.label = label or job.label
        job.case_id = case_id or job.case_id
        self.write(job)

    def active(self, now: datetime | None = None) -> list[Job]:
        now = now or datetime.now(UTC)
        jobs = []
        for path in sorted(self.folder.glob("*.json")) if self.folder.exists() else []:
            try:
                job = Job(**json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                continue  # removed or half-written meanwhile
            if now - datetime.fromisoformat(job.started_at) < STALE_AFTER:
                jobs.append(job)
        return jobs

    def finish(self, job: Job, result: dict) -> None:
        """Keep what the job ended with, so the UI can tell the buyer (V1-03)."""
        folder = self.folder / "results"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{job.id}.json").write_text(json.dumps(result, default=str), encoding="utf-8")

    def status(self, job_id: str) -> dict | None:
        """{running, result} of a job, or None if unknown."""
        if not job_id.isalnum():
            return None
        running = (self.folder / f"{job_id}.json").exists()
        path = self.folder / "results" / f"{job_id}.json"
        result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        if not running and result is None:
            return None
        return {"running": running, "result": result}

    def write(self, job: Job) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{job.id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(job)), encoding="utf-8")
        tmp.replace(path)


def busy_cases(store: CaseStore, now: datetime | None = None) -> set[str]:
    """Cases whose lock is held right now (a quote, a follow-up or a deadline being processed)."""
    now = now or datetime.now(UTC)
    folder = store.root / "locks"
    if not folder.exists():
        return set()
    busy = set()
    for marker in folder.glob("*.busy"):
        try:
            since = datetime.fromtimestamp(marker.stat().st_mtime, UTC)
        except OSError:
            continue
        if now - since < STALE_AFTER:
            busy.add(marker.stem)
    return busy
