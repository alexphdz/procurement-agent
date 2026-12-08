"""Quote reading eval: simulated supplier replies (facts known) → extract_quote → compare.

Each reply is written by the LLM from facts chosen by code, with a forced quirk, then read back
by the real extractor. Ground truth = the simulator's facts, so no manual labels are needed.

Usage: uv run python scripts/run_quote_eval.py [--per-rfq 2] [--workers 8]
Writes output/quote_eval_<timestamp>.json and prints a summary.
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import ClaudeLLM, model_name
from procurement_agent.models import Incoterm, LineItem
from procurement_agent.models.rfq import Rfq
from procurement_agent.rules.quote_flags import flag_quote
from procurement_agent.rules.units import normalize_unit
from procurement_agent.simulation.suppliers import Quirk, choose_facts, write_reply
from procurement_agent.tools.quotes import extract_quote
from procurement_agent.tools.suppliers import load_suppliers

EXAMPLES_DIR = Path("resources/examples")
OUTPUT_DIR = Path("output")
DEADLINE = date(2026, 12, 8)
QUIRKS = [q for q in Quirk if q != Quirk.NO_REPLY]  # every quirk that produces a reply

# A 2-item RFQ so MISSING_ITEM and per-pack pricing on a second line are exercised.
MULTI_ITEM = {
    "case_id": "PR-26-9001",
    "site": "Monterrey / Plant 02",
    "items": [
        {
            "description": "Nitrile gloves, size M, powder-free, box of 100",
            "quantity": 40,
            "unit": "BOX",
        },
        {"description": "Safety glasses, clear lens", "quantity": 10, "unit": "EA"},
    ],
}


def build_rfqs(config) -> list[Rfq]:
    truth = json.loads((EXAMPLES_DIR / "evaluation/ground_truth.json").read_text())
    specs = [
        {
            "case_id": c["request_id"],
            "site": c["expected"]["Delivery site"],
            "items": [
                {
                    "description": c["expected"]["Item / service"],
                    "quantity": c["expected"]["Quantity"],
                    "unit": normalize_unit(c["expected"]["UOM"]),
                }
            ],
        }
        for c in truth
        if c["recommended_next_action"] == "RFQ"
    ] + [MULTI_ITEM]
    rfqs = []
    for spec in specs:
        country = config.site_country(spec["site"])
        rfqs.append(
            Rfq(
                rfq_id=f"RFQ-{spec['case_id']}",
                case_id=spec["case_id"],
                supplier_ids=["placeholder"],
                items=[LineItem.model_validate(i) for i in spec["items"]],
                required_by=None,
                delivery_site=spec["site"],
                incoterm=Incoterm(rule="DAP", named_place=spec["site"]),
                currency=config.currency_by_country[country],
                response_deadline=DEADLINE,
                message_body="Please quote.",
                author="eval",
            )
        )
    return rfqs


def supplier_for(rfq: Rfq, config, suppliers):
    """Any active supplier serving the site's country (sets the email language)."""
    country = config.site_country(rfq.delivery_site)
    return next(s for s in suppliers if s.active and country in s.serves_countries)


def run_one(job, llm, config) -> dict:
    rfq, supplier, quirk = job
    facts = choose_facts(rfq, supplier, config, seed=1, quirk=quirk)
    payload = write_reply(facts, rfq, supplier, llm)
    quote = extract_quote(payload, rfq, supplier.id, llm, 1)
    quote.issues = flag_quote(quote, rfq)
    return score(rfq, facts, quote, quirk)


def score(rfq, facts, quote, quirk) -> dict:
    priced = {i.rfq_item: i for i in quote.items if i.unit_price is not None}
    expected_items = {f.rfq_item: f for f in facts.items if f.quoted}
    unit_price_ok = set(priced) == set(expected_items) and all(
        abs(priced[n].unit_price - f.price / f.price_per_quantity) < 0.01
        for n, f in expected_items.items()
    )
    freight = [c.amount for c in quote.cost_lines if c.kind == "FREIGHT"]
    checks = {
        "extracted": quote.status == "VALID",
        "items_ok": set(priced) == set(expected_items),
        "unit_price_ok": unit_price_ok,
        "currency_ok": quote.currency == facts.currency,
        "incoterm_ok": quote.incoterm is not None and quote.incoterm.rule == facts.incoterm_rule,
        "lead_time_ok": quote.lead_time_days == facts.lead_time_days,
        "valid_until_ok": str(quote.valid_until) == facts.valid_until,
        "freight_ok": (freight == [facts.freight]) if facts.freight else not freight,
        "flags_ok": sorted(i.flag for i in quote.issues) == sorted(facts.expected_flags),
    }
    return {
        "rfq_id": rfq.rfq_id,
        "quirk": quirk,
        "checks": checks,
        "all_ok": all(checks.values()),
        "facts": facts.model_dump(mode="json"),
        "quote": quote.model_dump(mode="json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-rfq", type=int, default=2, help="quirks per single-item RFQ")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    config, llm, suppliers = load_buyer_config(), ClaudeLLM(), load_suppliers()
    rfqs = build_rfqs(config)
    jobs = []
    for index, rfq in enumerate(rfqs):
        supplier = supplier_for(rfq, config, suppliers)
        if len(rfq.items) > 1:
            quirks = QUIRKS  # the multi-item RFQ gets every quirk
        else:
            single = [q for q in QUIRKS if q != Quirk.MISSING_ITEM]
            quirks = [single[(index * args.per_rfq + k) % len(single)] for k in range(args.per_rfq)]
        jobs += [(rfq, supplier, quirk) for quirk in quirks]

    print(f"Running {len(jobs)} simulated replies with {model_name()}...")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda job: run_one(job, llm, config), jobs))

    n = len(results)
    keys = list(results[0]["checks"])
    summary = {
        "model": model_name(),
        "replies": n,
        "all_ok": sum(r["all_ok"] for r in results) / n,
        "per_check": {k: sum(r["checks"][k] for r in results) / n for k in keys},
        "per_quirk": {
            q: sum(r["all_ok"] for r in results if r["quirk"] == q)
            / max(1, sum(r["quirk"] == q for r in results))
            for q in QUIRKS
        },
    }
    OUTPUT_DIR.mkdir(exist_ok=True)
    out = OUTPUT_DIR / f"quote_eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"summary": summary, "results": results}, indent=2, default=str))

    print(f"\nModel: {model_name()} | replies: {n} | fully correct: {summary['all_ok']:.0%}")
    for key, rate in summary["per_check"].items():
        print(f"  {key:16} {rate:.0%}")
    print("Fully correct per quirk:")
    for quirk, rate in summary["per_quirk"].items():
        print(f"  {quirk:16} {rate:.0%}")
    misses = [r for r in results if not r["all_ok"]]
    for r in misses[:12]:
        failed = [k for k, ok in r["checks"].items() if not ok]
        print(f"\n{r['rfq_id']} [{r['quirk']}] failed: {failed}")
    print(f"\nFull report: {out}")


def _main_with_cost() -> None:
    """Tag every LLM call of this run and print what the run cost."""
    from procurement_agent.llm.usage import default_usage_log, summarize, usage_scope

    run = "eval:quote:" + datetime.now().strftime("%Y%m%d_%H%M%S")
    with usage_scope(run=run):
        main()
    cost = summarize(default_usage_log().read(), run=run)
    print(f"AI cost of this run ({run}): ${cost['cost_usd']:.4f} in {cost['calls']} calls")


if __name__ == "__main__":
    _main_with_cost()
