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

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.llm.client import LLM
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
from procurement_agent.store import DEFAULT_RUNTIME_DIR, CaseStore

INBOUND_PATH = "/webhooks/mailgun/inbound"


logger = logging.getLogger("uvicorn.error")


def create_app(
    store: CaseStore | None = None,
    config: BuyerConfig | None = None,
    llm_factory: Callable[[], LLM] | None = None,
    check_deadlines_periodically: bool = False,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    today: Callable[[], date] = date.today,
) -> FastAPI:
    def get_store() -> CaseStore:
        return store or CaseStore(os.environ.get("PROCURE_RUNTIME_DIR") or DEFAULT_RUNTIME_DIR)

    async def deadline_loop() -> None:
        from procurement_agent.workflow.deadlines import check_deadlines

        while True:
            cfg = config or load_buyer_config()
            try:
                result = await asyncio.to_thread(check_deadlines, get_store(), cfg, clock())
                if result.closed or result.errors:
                    logger.info("deadline check: closed=%s errors=%s", result.closed, result.errors)
            except Exception:  # the loop must survive a bad run
                logger.exception("deadline check failed")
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
            background.add_task(process_inbound, result, case_store, cfg, get_llm())
        return {"status": result.status, "detail": result.detail}

    from procurement_agent.web.api import install

    install(app, get_store, lambda: config or load_buyer_config(), get_llm, today)
    return app


app = create_app(check_deadlines_periodically=True)
