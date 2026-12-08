"""Purchase memory eval (Phase 20): real Bedrock embeddings + pgvector on the demo history, in a
temporary organization of the local test database (never the real data).

Checks: similar items found across Spanish/English wording, unrelated items not found, prices
only compared in the same unit and currency, and the chat answering a price question with the
numbers of its tool. Prints the similarity distribution used to calibrate the threshold.
Usage: uv run python scripts/run_memory_eval.py
"""

import os
import tempfile
import uuid
from datetime import date, datetime
from pathlib import Path

TEST_DB = "postgresql+psycopg://procure:procure-local@127.0.0.1:5433/procure_test"

CASES = [  # query, specs, unit, currency, words every match must contain (any), expect matches
    ("guantes de nitrilo talla M", "caja de 100", "BOX", "MXN", ["guante", "glove"], True),
    ("nitrile gloves medium, box of 100", "", "BOX", "MXN", ["guante", "glove"], True),
    ("cold rolled steel sheet", "1.2 mm", "KG", "MXN", ["acero", "steel"], True),
    ("bomba centrífuga inoxidable", "20 m3/h", "EA", "MXN", ["bomba"], True),
    ("office chair with lumbar support", "", "EA", "MXN", ["silla"], True),
    ("stretch wrap film roll", "", "ROLL", "USD", ["film"], True),
    ("servicio de transporte de carga refrigerada", "", "TRIP", "MXN", [], False),
    ("licencias de software de diseño", "", "LICENSE", "USD", [], False),
]


def main() -> None:
    os.environ.setdefault("PROCURE_EMBEDDINGS", "bedrock")
    from procurement_agent.db.store import PgCaseStore
    from procurement_agent.memory import history
    from procurement_agent.memory.embeddings import default_embedder

    store = PgCaseStore(
        Path(tempfile.mkdtemp(prefix="memory_eval_")),
        TEST_DB,
        organization=f"eval-{uuid.uuid4().hex[:8]}",
    )
    print(
        f"Embeddings: {default_embedder().model} · threshold "
        f"{history.MIN_SIMILARITY.get(default_embedder().model, history.DEFAULT_MIN_SIMILARITY)}"
    )
    print(f"Demo history loaded: {history.load_demo_history(store)} records\n")
    passed = 0
    for query, specs, unit, currency, words, expect in CASES:
        [vector] = default_embedder().embed([f"{query}. {specs}"], kind="query")
        top = store.search_prices(vector, limit=3)
        result = history.find_similar(query, specs, unit, currency, store)
        matches = result["matches"]
        if expect:
            ok = (
                bool(matches)
                and all(any(w in m["description"].lower() for w in words) for m in matches)
                and result["stats"]["n"] > 0
            )
        else:
            ok = not matches
        passed += ok
        sims = ", ".join(f"{s:.2f} {r.description[:24]}" for r, s in top)
        print(
            f"{'ok  ' if ok else 'MISS'} {query!r}: {len(matches)} matches, "
            f"n={result['stats']['n']}, not comparable={result['not_comparable']}\n"
            f"     top: {sims}"
        )

    unit_case = history.find_similar("lentes de seguridad antiempaño", "", "EA", "MXN", store)
    ok = unit_case["matches"] and unit_case["stats"]["n"] == 0 and unit_case["not_comparable"] > 0
    passed += bool(ok)
    print(
        f"{'ok  ' if ok else 'MISS'} different unit (EA vs PAIR) is shown but not compared: "
        f"n={unit_case['stats']['n']}, not comparable={unit_case['not_comparable']}"
    )

    import re

    import procurement_agent.chat.agent as chat_agent
    from procurement_agent.config import load_buyer_config
    from procurement_agent.llm.client import ClaudeLLM

    seen: list[str] = []  # every tool output the chat agent received
    original = chat_agent.execute_chat_tool

    def spy(*args, **kwargs):
        outcome = original(*args, **kwargs)
        seen.append(str(outcome.output))
        return outcome

    chat_agent.execute_chat_tool = spy
    answer = chat_agent.run_chat_turn(
        "¿Cuánto pagamos la última vez por guantes de nitrilo talla M en caja?",
        None,
        ClaudeLLM(),
        store,
        load_buyer_config(),
        date.today(),
    )
    numbers = re.findall(r"\d[\d,]*\.\d{2}", answer)
    invented = [n for n in numbers if n.replace(",", "") not in " ".join(seen)]
    ok = bool(numbers) and not invented and any("find_similar" in s or "matches" in s for s in seen)
    passed += ok
    print(
        f"\n{'ok  ' if ok else 'MISS'} chat price question: numbers {numbers[:6]} "
        f"{'all from its tool' if not invented else f'NOT in tool output: {invented}'}"
    )
    print(f"     {answer[:300]}")
    print(f"\n{passed}/{len(CASES) + 2} correct")


def _main_with_cost() -> None:
    from procurement_agent.llm.usage import default_usage_log, summarize, usage_scope

    run = "eval:memory:" + datetime.now().strftime("%Y%m%d_%H%M%S")
    with usage_scope(run=run):
        main()
    cost = summarize(default_usage_log().read(), run=run)
    print(f"AI cost of this run ({run}): ${cost['cost_usd']:.4f} in {cost['calls']} calls")


if __name__ == "__main__":
    _main_with_cost()
