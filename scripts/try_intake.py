"""Try the intake on any file: parse → extract (real LLM) → decide. Prints the result.

Usage: uv run python scripts/try_intake.py <file> [<file> ...]
Supported: .txt .eml .pdf .xlsx .json
"""

import sys
from pathlib import Path

from procurement_agent.llm.client import ClaudeLLM, model_name
from procurement_agent.rules.next_action import decide_next_action
from procurement_agent.tools.intake import extract_purchase_request, parse_inbound_message


def main(paths: list[str]) -> None:
    if not paths:
        sys.exit(__doc__)
    llm = ClaudeLLM()
    for path in paths:
        doc = parse_inbound_message(Path(path))
        request = extract_purchase_request(doc, llm)
        decision = decide_next_action(request)
        print(f"\n=== {path}  (model: {model_name()})")
        print(request.model_dump_json(indent=2, exclude_none=True))
        print(f"\nNEXT ACTION: {decision.action}")
        for reason in decision.reasons:
            print(f"  - {reason}")


if __name__ == "__main__":
    main(sys.argv[1:])
