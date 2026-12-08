"""AI cost tracking (first step of the model gateway): every LLM call appends one record to an
append-only JSONL log with model, purpose, case, tokens, latency and cost. Prices come from
config/llm_prices.json; a model without prices gets cost null (never guessed)."""

import json
import logging
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PRICES_PATH = ROOT / "config" / "llm_prices.json"
PER_TOKENS = 1_000_000


@dataclass
class Scope:
    purpose: str
    case_id: str | None = None
    run: str | None = None  # e.g. "eval:quote" — groups the calls of one eval run
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])


_current: ContextVar[Scope | None] = ContextVar("usage_scope", default=None)


@contextmanager
def usage_scope(
    purpose: str | None = None, case_id: str | None = None, run: str | None = None
) -> Iterator[Scope]:
    """Tag the LLM calls made inside the block with what they are for, which case and which
    run. Values not given are inherited from the enclosing scope."""
    parent = _current.get()
    scope = Scope(
        purpose=purpose or (parent.purpose if parent else "unattributed"),
        case_id=case_id or (parent.case_id if parent else None),
        run=run or (parent.run if parent else None),
    )
    token = _current.set(scope)
    try:
        yield scope
    finally:
        _current.reset(token)


def current_scope() -> Scope | None:
    return _current.get()


class UsageLog:
    def __init__(self, path: Path | None = None):
        runtime = Path(os.environ.get("PROCURE_RUNTIME_DIR", ROOT / "runtime"))
        self.path = Path(path) if path else runtime / "usage.jsonl"

    def append(self, record: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as log:
            log.write(json.dumps(record, ensure_ascii=False) + "\n")

    def read(self) -> list[dict[str, Any]]:
        """Call records, with case IDs resolved from later 'link' records."""
        if not self.path.exists():
            return []
        lines = [json.loads(line) for line in self.path.read_text("utf-8").splitlines() if line]
        links = {r["scope"]: r["case_id"] for r in lines if r["type"] == "link"}
        calls = [r for r in lines if r["type"] == "call"]
        for call in calls:
            call["case_id"] = call.get("case_id") or links.get(call.get("scope"))
        return calls


def default_usage_log():
    """Where LLM calls are recorded when no log is given: the app's store (PostgreSQL when
    DATABASE_URL is set, otherwise runtime/usage.jsonl)."""
    from procurement_agent.store import open_store

    return open_store().usage_log()


def link_scope_to_case(log: UsageLog, scope: Scope | None, case_id: str) -> None:
    """Attribute a scope's calls to a case created after them (e.g. the request extraction)."""
    if scope is not None:
        log.append({"type": "link", "at": _now(), "scope": scope.id, "case_id": case_id})


def load_prices(path: Path = DEFAULT_PRICES_PATH) -> dict[str, dict[str, float]]:
    return json.loads(path.read_text(encoding="utf-8"))["models"]


def cost_usd(model: str, usage: Any, prices: dict) -> tuple[float | None, bool]:
    """(cost, estimated). Unknown model → (None, False). Cache tokens without their own price
    are charged at the input price and marked estimated."""
    price = prices.get(model)
    if price is None:
        return None, False
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    estimated = bool(cache_read and "cache_read" not in price) or bool(
        cache_write and "cache_write" not in price
    )
    total = (
        (getattr(usage, "input_tokens", 0) or 0) * price["input"]
        + (getattr(usage, "output_tokens", 0) or 0) * price["output"]
        + cache_read * price.get("cache_read", price["input"])
        + cache_write * price.get("cache_write", price["input"])
    )
    return total / PER_TOKENS, estimated


def record_call(
    log: UsageLog, model: str, usage: Any, latency_ms: float, request_id: str | None
) -> None:
    scope = current_scope()
    cost, estimated = cost_usd(model, usage, load_prices())
    if cost is None:
        logger.warning("No price configured for model %s: cost not recorded", model)
    log.append(
        {
            "type": "call",
            "at": _now(),
            "model": model,
            "purpose": scope.purpose if scope else "unattributed",
            "case_id": scope.case_id if scope else None,
            "scope": scope.id if scope else None,
            "run": scope.run if scope else None,
            "input_tokens": getattr(usage, "input_tokens", 0) or 0,
            "output_tokens": getattr(usage, "output_tokens", 0) or 0,
            "cache_read_tokens": getattr(usage, "cache_read_input_tokens", 0) or 0,
            "cache_write_tokens": getattr(usage, "cache_creation_input_tokens", 0) or 0,
            "cost_usd": cost,
            "cost_estimated": estimated,
            "latency_ms": round(latency_ms, 1),
            "request_id": request_id,
        }
    )


def summarize(
    records: list[dict], case_id: str | None = None, run: str | None = None
) -> dict[str, Any]:
    """Totals (calls, tokens, USD) overall and by purpose and model; optionally for one case
    or one run."""
    rows = [
        r
        for r in records
        if (case_id is None or r.get("case_id") == case_id) and (run is None or r.get("run") == run)
    ]

    def totals(group: list[dict]) -> dict[str, Any]:
        return {
            "calls": len(group),
            "input_tokens": sum(r["input_tokens"] for r in group),
            "output_tokens": sum(r["output_tokens"] for r in group),
            "cost_usd": sum(r["cost_usd"] or 0 for r in group),
            "unpriced_calls": sum(r["cost_usd"] is None for r in group),
        }

    summary = totals(rows)
    for key in ("purpose", "model"):
        groups: dict[str, list[dict]] = {}
        for row in rows:
            groups.setdefault(row[key], []).append(row)
        summary[f"by_{key}"] = {name: totals(group) for name, group in sorted(groups.items())}
    return summary


def _now() -> str:
    return datetime.now(UTC).isoformat()
