"""Phase 20: purchase memory — price history from quotes, POs and imports; similar purchases
found by meaning; statistics by code (same unit and currency only); 'vs history' in the
comparison; the chat tool. Fake embeddings (no AWS)."""

import pytest
from test_comparison_workflow import SUP_026, SUP_029, _receive, sent_case, store  # noqa: F401

from procurement_agent.config import load_buyer_config
from procurement_agent.memory.history import (
    apply_history_import,
    demo_history,
    find_similar,
    preview_history_import,
    record_case_prices,
)

HISTORY = (
    "Date,Description,Specifications,Quantity,Unit,Unit price,Currency,Supplier,Reference\n"
    "2026-03-10,Nitrile gloves size M box of 100,powder free,30,box,260,MXN,Seguridad Total,PO-77\n"
    "2026-09-02,Nitrile gloves size M box of 100,,50,caja,240,MXN,EPP Bajío,PO-91\n"
    "2026-10-15,Nitrile gloves size M box of 100,,20,box,15,USD,US Gloves,PO-95\n"
    "2026-05-01,Cold rolled steel sheet,1.2 mm,500,kg,24.5,MXN,Aceros del Norte,PO-60\n"
    "2026-05-01,Broken row,,x,box,10,MXN,Someone,PO-61\n"
).encode()


def _import(store):  # noqa: F811
    preview = preview_history_import(HISTORY, "history.csv")
    assert [r["action"] for r in preview["rows"]] == ["add"] * 4 + ["reject"]
    assert apply_history_import(preview, store) == 4
    return preview


def test_import_previews_and_saves_and_is_idempotent(store):  # noqa: F811
    _import(store)
    assert apply_history_import(preview_history_import(HISTORY, "history.csv"), store) == 0
    assert store.count_prices() == {"import": 4}


def test_similar_purchases_and_stats_only_in_the_same_unit_and_currency(store):  # noqa: F811
    _import(store)
    result = find_similar("Nitrile gloves", "box of 100", "BOX", "MXN", store)
    assert [m["supplier"] for m in result["matches"]][:3] == [
        "US Gloves",
        "EPP Bajío",
        "Seguridad Total",
    ]  # newest first
    stats = result["stats"]
    assert stats["n"] == 2 and stats["last"]["unit_price"] == 240 and stats["median"] == 250
    assert result["not_comparable"] == 1  # the USD purchase is shown, not mixed in
    assert all("steel" not in m["description"].lower() for m in result["matches"])


def test_closed_quotes_and_purchase_orders_feed_the_memory(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")  # comparison FINAL → both quotes recorded
    case = store.load("PR-26-9001")
    assert record_case_prices(case, store) == 0  # already recorded when it closed
    sources = {
        (r["source"], r["supplier"])
        for r in find_similar("Nitrile gloves", "", "BOX", "MXN", store, limit=10)["matches"]
    }
    assert {
        ("quote", "Ferretería Industrial Central"),
        ("quote", "Protección Industrial Regiomontana"),
    } <= sources


def test_the_comparison_shows_each_quote_against_history(store, sent_case):  # noqa: F811
    _import(store)
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    comparison = store.load("PR-26-9001").comparison
    baseline = comparison.history[0]
    assert baseline["n"] == 2 and baseline["median"] == 250 and baseline["last_price"] == 240
    by_supplier = {r.supplier_id: r.history[0] for r in comparison.rows}
    assert by_supplier["SUP-029"]["vs_median_pct"] == -4.0  # 240 vs 250
    assert by_supplier["SUP-026"]["vs_last_pct"] == pytest.approx(4.2, abs=0.05)  # 250 vs 240


def test_the_case_own_quotes_are_not_its_baseline(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    assert store.load("PR-26-9001").comparison.history[0]["n"] == 0


def test_chat_tool_answers_with_numbers_from_code(store):  # noqa: F811
    from datetime import date

    from procurement_agent.chat.tools import execute_chat_tool

    _import(store)
    out = execute_chat_tool(
        "find_similar_purchases",
        {
            "description": "guantes de nitrilo / nitrile gloves box of 100",
            "unit": "box",
            "currency": "MXN",
        },
        store,
        load_buyer_config(),
        date(2026, 12, 4),
        store.chat(),
    ).output
    assert out["stats"]["median"] == 250 and out["matches"]


def test_demo_history_is_labelled_and_realistic():
    rows = demo_history(seed=1)
    assert len(rows) >= 100 and {r.source for r in rows} == {"demo"}
    gloves = [r for r in rows if "nitri" in r.description.lower() and r.currency == "MXN"]
    assert gloves and all(150 <= r.unit_price <= 400 for r in gloves)
