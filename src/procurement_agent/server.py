"""Webhook server (FastAPI). Mailgun forwards every inbound email of our domain here.

Run locally: `procure serve`, expose with `cloudflared tunnel --url http://localhost:8000`.
Responds fast: routing, dedup and storage happen in the request; the LLM work runs after the
response (BackgroundTasks). While running, it also checks RFQ response deadlines periodically.
"""

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request

from procurement_agent.accounts import Accounts, open_accounts
from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.llm.client import LLM
from procurement_agent.mail.addresses import parse_recipient
from procurement_agent.mail.attachments import (
    MailgunFetcher,
    RawAttachment,
    from_multipart,
    from_store_notification,
)
from procurement_agent.mail.inbound import (
    InvalidSignature,
    accept_inbound,
    process_inbound,
    seen_tokens_path,
    verify_mailgun_signature,
)
from procurement_agent.store import CaseStore, base_runtime_dir, open_store, store_for
from procurement_agent.tenancy import (
    DEFAULT_ORGANIZATION,
    bound,
    current_organization,
    use_organization,
)

INBOUND_PATH = "/webhooks/mailgun/inbound"


logger = logging.getLogger("uvicorn.error")


def create_app(
    store: CaseStore | None = None,
    config: BuyerConfig | None = None,
    llm_factory: Callable[[], LLM] | None = None,
    check_deadlines_periodically: bool = False,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    today: Callable[[], date] = date.today,
    auth: bool | None = None,
    accounts: Accounts | None = None,
) -> FastAPI:
    """`auth`: sign-in required (V1-04). Default: on for the real app, off when a test injects
    its own store (one company, no session); PROCURE_AUTH=off turns it off for a local demo."""
    if auth is None:
        auth = store is None and os.environ.get("PROCURE_AUTH", "on").strip().lower() != "off"

    def get_store() -> CaseStore:
        """The store of the current company (request, email or job)."""
        if store is None:
            return open_store()
        organization = current_organization()
        return (
            store if organization == DEFAULT_ORGANIZATION else store_for(store.root, organization)
        )

    def get_accounts() -> Accounts:
        return accounts or open_accounts(store.root if store is not None else None)

    def companies() -> list[str]:
        ids = [o.id for o in get_accounts().organizations() if o.active]
        return ids if DEFAULT_ORGANIZATION in ids else [DEFAULT_ORGANIZATION, *ids]

    def company_for_mailbox(mailbox: str) -> str:
        org = get_accounts().organization_by_mailbox(mailbox)
        return org.id if org is not None else DEFAULT_ORGANIZATION

    async def deadline_loop() -> None:
        from procurement_agent.workflow.deadlines import check_deadlines

        def check_company(organization: str) -> None:
            from procurement_agent.notify import retry_failed

            with use_organization(organization):
                result = check_deadlines(get_store(), config or load_buyer_config(), clock())
                retry_failed(get_store())  # buyer emails that failed earlier (V1-05)
            if result.closed or result.errors:
                logger.info(
                    "deadline check %s: closed=%s errors=%s",
                    organization,
                    result.closed,
                    result.errors,
                )

        while True:
            try:
                for organization in await asyncio.to_thread(companies):
                    await asyncio.to_thread(check_company, organization)
            except Exception:  # the loop must survive a bad run
                logger.exception("deadline check failed")
            cfg = config or load_buyer_config()
            await asyncio.sleep(cfg.deadline_check_minutes * 60)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(deadline_loop()) if check_deadlines_periodically else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="procurement-agent webhooks", lifespan=lifespan)

    def get_llm() -> LLM:
        if llm_factory:
            return llm_factory()
        from procurement_agent.llm.client import ClaudeLLM

        return ClaudeLLM()

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post(INBOUND_PATH)
    async def mailgun_inbound(request: Request, background: BackgroundTasks) -> dict:
        load_dotenv()
        form = await request.form()
        fields = {key: value for key, value in form.items() if isinstance(value, str)}
        now = datetime.now(UTC)
        base_cfg = config or load_buyer_config()
        parsed = parse_recipient(fields.get("recipient", ""), base_cfg.email)
        organization = company_for_mailbox(parsed[0]) if parsed else DEFAULT_ORGANIZATION
        with use_organization(organization):  # each company has its own mailbox (V1-04)
            return await _inbound(request, form, fields, now, background)

    async def _inbound(request, form, fields, now, background) -> dict:
        case_store, cfg = get_store(), config or load_buyer_config()
        try:
            verify_mailgun_signature(
                fields.get("timestamp", ""),
                fields.get("token", ""),
                fields.get("signature", ""),
                os.environ.get("MAILGUN_WEBHOOK_SIGNING_KEY", ""),
                now,
                seen_tokens_path(case_store),
            )
        except InvalidSignature as error:
            raise HTTPException(status_code=403, detail=str(error)) from error

        files = [
            (value.filename or "attachment", value.content_type or "", await value.read())
            for _, value in form.multi_items()
            if hasattr(value, "read")  # forward(): attachment-1..N as files
        ]
        listing = fields.get("attachments", "")  # Store message: JSON list of URLs
        logger.info(
            "inbound fields=%s files=%d attachments_listing=%s",
            sorted(fields),
            len(files),
            bool(listing),
        )

        def collect() -> list[RawAttachment]:
            raws = from_multipart(files)
            if listing:
                raws += from_store_notification(listing, MailgunFetcher.from_env())
            return raws

        result = accept_inbound(fields, case_store, cfg, now, collect)
        if result.status == "stored":
            background.add_task(bound(process_inbound), result, case_store, cfg, get_llm())
        return {"status": result.status, "detail": result.detail}

    from procurement_agent.web.api import install
    from procurement_agent.web.auth_api import install_auth

    get_config = lambda: config or load_buyer_config()  # noqa: E731
    install_auth(
        app,
        get_accounts,
        get_config,
        lambda: (store.root if store is not None else base_runtime_dir()) / "accounts" / "outbox",
        auth,
    )
    install(app, get_store, get_config, get_llm, today)
    return app


app = create_app(check_deadlines_periodically=True)
