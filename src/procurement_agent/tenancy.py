"""Which company the current work belongs to (V1-04). Set per web request (from the session),
per inbound email (from its mailbox) and per background job; read by `open_store()` and
`load_buyer_config()`, so the rest of the code does not pass the company around."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

DEFAULT_ORGANIZATION = "default"

_organization: ContextVar[str | None] = ContextVar("organization", default=None)
_member: ContextVar[Any] = ContextVar("member", default=None)


def current_organization() -> str:
    return _organization.get() or os.environ.get("PROCURE_ORGANIZATION") or DEFAULT_ORGANIZATION


def current_member() -> Any:
    """The signed-in member (accounts.Member) of this request, or None (CLI, webhook, no auth)."""
    return _member.get()


@contextmanager
def use_organization(organization: str, member: Any = None) -> Iterator[None]:
    org_token = _organization.set(organization)
    member_token = _member.set(member)
    try:
        yield
    finally:
        _organization.reset(org_token)
        _member.reset(member_token)


def organization_root(base: Path, organization: str) -> Path:
    """Files of a company (reports, outbox, uploads, jobs). The first company keeps the base
    folder, so data from before V1-04 stays where it was."""
    if organization == DEFAULT_ORGANIZATION:
        return Path(base)
    return Path(base) / "orgs" / organization


def bound(work: Callable[..., Any]) -> Callable[..., Any]:
    """`work` run later (background task, thread) in the company and member of *now*."""
    organization, member = current_organization(), current_member()

    def run(*args: Any, **kwargs: Any) -> Any:
        with use_organization(organization, member):
            return work(*args, **kwargs)

    return run
