"""Multi-agent, the simple way: a specialist is just a tool.

An orchestrator agent gets a tool called `ask_specialist`. When it needs
local knowledge it calls the specialist; the specialist is another Agent
with its own prompt and its own tools. Two agents, one loop you already know.

    python examples/03_multi_agent.py "plan 3 days in Alexandria for 400 dollars"
"""

import sys

from agent_starter.agent import Agent, build_agent
from agent_starter.config import Settings
from agent_starter.tools import default_registry


def main() -> int:
    settings = Settings.from_env()
    client = build_agent(settings).client  # reuse one client for both agents

    local_guide = Agent(
        client=client,
        model=settings.model,
        tools=default_registry(),
        system_prompt=(
            "You are a local guide for Egypt. Answer in 3 short bullet points. "
            "Give real neighbourhoods and price ranges in EGP."
        ),
        max_steps=4,
    )

    registry = default_registry()

    @registry.tool(
        "ask_local_guide",
        "Ask the local guide a question about places, food or prices in Egypt.",
        {
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
        },
    )
    def ask_local_guide(question: str) -> str:
        return local_guide.run(question).text

    @registry.tool(
        "calculate",
        "Evaluate a math expression.",
        {
            "type": "object",
            "properties": {"expression": {"type": "string"}},
            "required": ["expression"],
        },
    )
    def calculate(expression: str) -> str:
        from agent_starter.tools import safe_eval

        return str(safe_eval(expression))

    orchestrator = Agent(
        client=client,
        model=settings.model,
        tools=registry,
        system_prompt=(
            "You are a trip planner. Use ask_local_guide for local facts and calculate "
            "for money maths. Then give a day-by-day plan with a budget table."
        ),
        max_steps=8,
    )

    question = " ".join(sys.argv[1:]) or "Plan 3 days in Alexandria for 400 dollars."
    print(orchestrator.run(question).text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
