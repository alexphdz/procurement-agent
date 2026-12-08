"""Two processes must never change the same case at the same time (lost updates)."""

import threading
import time
from datetime import UTC, datetime

from test_comparison_workflow import SUP_026, SUP_029, FakeLLM, sent_case, store  # noqa: F401

from procurement_agent.config import load_buyer_config
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.store import CaseStore
from procurement_agent.workflow.quotes import receive_quote_webhook


class SlowLLM(FakeLLM):
    """Extraction takes a while, so two replies overlap in time."""

    def extract(self, system_prompt, user_text, output_model):
        time.sleep(0.2)
        return super().extract(system_prompt, user_text, output_model)


def _payload(sender):
    return WebhookPayload(
        from_email=sender,
        to="x",
        subject="RE: RFQ-PR-26-9001",
        body="Our price: 250 per box.",
        received_at=datetime(2026, 12, 6, 10, tzinfo=UTC),
    )


def test_simultaneous_replies_to_the_same_case_are_both_kept(store, sent_case):  # noqa: F811
    config = load_buyer_config()
    threads = [
        threading.Thread(
            target=receive_quote_webhook, args=(_payload(sender), SlowLLM(), store, config)
        )
        for sender in (SUP_026, SUP_029)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    case = store.load("PR-26-9001")
    assert sorted(q.supplier_id for q in case.quotes) == ["SUP-026", "SUP-029"]


def test_lock_is_per_case(tmp_path):
    case_store = CaseStore(tmp_path)
    order = []

    def hold(case_id, label):
        with case_store.lock(case_id):
            order.append(f"{label}-in")
            time.sleep(0.1)
            order.append(f"{label}-out")

    same = [threading.Thread(target=hold, args=("A", n)) for n in ("a1", "a2")]
    other = threading.Thread(target=hold, args=("B", "b"))
    for thread in [*same, other]:
        thread.start()
    for thread in [*same, other]:
        thread.join()
    a_events = [e for e in order if e.startswith("a")]
    assert a_events in (
        ["a1-in", "a1-out", "a2-in", "a2-out"],
        ["a2-in", "a2-out", "a1-in", "a1-out"],
    )  # never interleaved
    assert order.index("b-in") < max(order.index("a1-out"), order.index("a2-out"))  # B not blocked
