"""Structured output: get a validated object back, not prose.

    python examples/04_structured.py "3 days in Alexandria, 400 dollars"
"""

import sys

from agent_starter.agent import build_agent
from agent_starter.config import Settings
from agent_starter.schemas import TravelPlan


def main() -> int:
    settings = Settings.from_env()
    agent = build_agent(settings)
    request = " ".join(sys.argv[1:]) or "Plan a 3 day trip to Alexandria for 400 dollars."
    plan = agent.run_structured(request, TravelPlan)
    print(plan.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
