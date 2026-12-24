"""Add your own tool: read a CSV from data/ and total it.

    python examples/02_custom_tool.py "total my expenses by category"

The point is the decorator: name, description and JSON schema. The model
decides when to call it, you decide what it does.
"""

import csv
import sys
from pathlib import Path

from agent_starter.agent import build_agent
from agent_starter.config import Settings
from agent_starter.tools import default_registry

DATA = Path(__file__).resolve().parent.parent / "data" / "expenses.csv"


def main() -> int:
    registry = default_registry()

    @registry.tool(
        "total_expenses",
        "Total the expenses CSV in data/expenses.csv, optionally by category.",
        {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Optional category, e.g. food. Leave empty for everything.",
                }
            },
            "required": [],
        },
    )
    def total_expenses(category: str = "") -> str:
        with DATA.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        wanted = category.strip().lower()
        picked = [r for r in rows if not wanted or r["category"].strip().lower() == wanted]
        if not picked:
            return f"No expenses in category {category!r}."
        total = sum(float(r["amount"]) for r in picked)
        by_cat: dict[str, float] = {}
        for row in picked:
            by_cat[row["category"]] = by_cat.get(row["category"], 0.0) + float(row["amount"])
        lines = [f"{name}: {value:.2f}" for name, value in sorted(by_cat.items(), key=lambda kv: -kv[1])]
        return f"{len(picked)} rows, total {total:.2f}\n" + "\n".join(lines)

    agent = build_agent(Settings.from_env(), tools=registry)
    question = " ".join(sys.argv[1:]) or "Total my expenses and tell me the biggest category."
    print(agent.run(question).text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
